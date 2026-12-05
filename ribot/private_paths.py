"""Keep runtime state under an authorized local directory, including after link resolution."""

import os
from pathlib import Path

SYNC_NAMES = ("onedrive", "dropbox", "google drive", "icloud drive", "icloudrive",
              "icloud drive (archive)", "box sync", "nextcloud", "syncthing")


def _is_sync_path(path):
    if any(part.casefold().startswith(SYNC_NAMES) for part in path.parts):
        return True
    for key in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial", "Dropbox"):
        root = os.environ.get(key)
        if root and path.is_relative_to(Path(root).resolve()):
            return True
    return False


def private_path(*parts):
    base = Path(os.environ["LOCALAPPDATA"]).resolve()
    intended = base / "RIBOT"
    normalized = intended.joinpath(*parts).resolve()
    if not normalized.is_relative_to(intended) or _is_sync_path(normalized):
        raise ValueError("Private RIBOT data requires a non-synchronized Local AppData folder.")
    return normalized
