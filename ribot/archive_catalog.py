"""Read an existing private inventory and resolve archives by mounted volume identity."""

import ctypes
import hashlib
import json
import os
from ctypes import wintypes
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path, PureWindowsPath
from uuid import UUID

KIWIX_SHA256 = "7e546522a4320217453bbf8aa9f7b6e317f7330a76bc9a366107fe98d388f780"


def mounted_volumes():
    volumes = {}
    if os.name == "nt":
        api = ctypes.windll.kernel32
        mask = api.GetLogicalDrives()
        for index in range(26):
            if not mask & (1 << index):
                continue
            root = Path(chr(65 + index) + ":/")
            if api.GetDriveTypeW(str(root)) not in (2, 3):
                continue
            serial, label = wintypes.DWORD(), ctypes.create_unicode_buffer(261)
            if api.GetVolumeInformationW(str(root), label, len(label), ctypes.byref(serial),
                                         None, None, None, 0):
                volumes[root] = (f"{serial.value:08X}", label.value)
    return volumes


def safe_child(root, relative):
    part = PureWindowsPath(relative)
    if (not part.parts or part.anchor or ".." in part.parts or
            any(":" in piece or piece.endswith((".", " ")) for piece in part.parts)):
        raise ValueError("Invalid relative path.")
    path = root.joinpath(*part.parts).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("Path is outside the archive volume.")
    return path


@lru_cache(maxsize=4)
def trusted_executable(path, size, modified):
    if size > 128_000_000:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == KIWIX_SHA256


@dataclass
class Catalog:
    rows: list
    volumes: dict
    tools: list
    roots: dict
    warning: str = ""
    approved_ids: tuple = ()

    @classmethod
    def read(cls, folder, volumes=None):
        volumes = mounted_volumes() if volumes is None else volumes
        try:
            path = next(iter(sorted(folder.glob("zim-library-*.json"), reverse=True)))
            with path.open("rb") as stream:
                raw = stream.read(8_000_001)
            if len(raw) > 8_000_000:
                raise ValueError
            data = json.loads(raw.decode("utf-8-sig"))
            rows = data["archives"]
            if not isinstance(rows, list) or len(rows) > 10000:
                raise ValueError
            fields = ("title", "relative_path", "uuid", "language", "category", "volume_serial",
                      "volume_label", "last_seen_drive", "publication_date", "fulltext_index")
            if any(not isinstance(r, dict) or not isinstance(r.get("filename"), str)
                   or type(r.get("bytes")) is not int or r["bytes"] < 0
                   or any(r.get(k) is not None and not isinstance(r[k], str) for k in fields)
                   for r in rows):
                raise ValueError
            tools, roots = data.get("portable_tools", []), data["volumes"]
            if (not isinstance(tools, list) or not isinstance(roots, dict)
                    or any(not isinstance(d, dict) for d in roots.values())):
                raise ValueError
            approved = data.get("approved_archive_ids", [])
            if not isinstance(approved, list) or not all(isinstance(uid, str) for uid in approved):
                raise ValueError
            return cls(rows, volumes, tools, roots, approved_ids=tuple(approved))
        except (OSError, KeyError, TypeError, ValueError, StopIteration):
            return cls([], volumes, [], {}, "Local archive inventory unavailable or invalid.")

    def drive(self, row):
        matches = [root for root, identity in self.volumes.items()
                   if identity == (row.get("volume_serial"), row.get("volume_label"))]
        return matches[0] if len(matches) == 1 else None

    def enabled(self, store):
        ids = store.get("approved_archives", list(self.approved_ids))
        if not isinstance(ids, list) or len(ids) > 6 or not all(isinstance(i, str) for i in ids):
            return []
        return [r for r in self.rows if r.get("uuid") in ids and self.eligible(r)
                and sum(other.get("uuid") == r["uuid"] for other in self.rows) == 1]

    @staticmethod
    def eligible(row):
        return (not row.get("split") and row.get("availability") == "header and directory readable"
                and str(row.get("fulltext_index")).startswith("embedded marker")
                and bool(row.get("uuid")) and bool(row.get("relative_path")))

    def archive(self, row):
        root = self.drive(row)
        if root is None or not self.eligible(row):
            raise ValueError("Drive disconnected or archive unsupported.")
        path = safe_child(root, row["relative_path"])
        if path.suffix.lower() != ".zim" or path.stat().st_size != row["bytes"]:
            raise ValueError("Archive size or file type differs from inventory.")
        with path.open("rb") as stream:
            header = stream.read(24)
        if header[:4] != b"ZIM\x04" or UUID(bytes=header[8:24]) != UUID(row["uuid"]):
            raise ValueError("Archive identity differs from inventory.")
        return path

    def executable(self):
        for value in self.tools:
            if not isinstance(value, str):
                continue
            original = PureWindowsPath(value)
            if original.name.lower() != "kiwix-serve.exe":
                continue
            disk = self.roots.get(original.drive.rstrip(":"), {})
            root = self.drive({"volume_serial": disk.get("serial"), "volume_label": disk.get("label")})
            if root is None:
                continue
            try:
                path = safe_child(root, str(PureWindowsPath(*original.parts[1:])))
                info = path.stat()
                if trusted_executable(path, info.st_size, info.st_mtime_ns):
                    return path
            except (ValueError, OSError):
                continue
        return None

