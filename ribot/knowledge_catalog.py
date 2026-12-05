"""Persistent, resumable file catalog. Read-only traversal of explicitly enrolled volumes."""

import hashlib
import json
import os
import re
import sqlite3
import stat
from contextlib import closing, contextmanager
from pathlib import Path, PurePosixPath
from time import time
from uuid import uuid4

from .catalog_metadata import VIDEO, associations, file_kind, filename_provenance, video_metadata
from .catalog_volumes import discover, volume_id
from .private_paths import private_path

SKIP = {"system volume information", "$recycle.bin", "$recycler", "windows",
        "windowsapps", "appdata", "program files", "program files (x86)",
        "programdata", "recovery", ".git", ".snapshot", ".spotlight-v100", ".trashes"}
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)


def local_directory():
    return private_path("catalog")


def relative_path(value):
    path = PurePosixPath(value)
    if path.is_absolute() or "\\" in value or ":" in value or ".." in path.parts:
        raise ValueError("Invalid catalog path.")
    return path


def ensure_local_path(root, relative):
    path = root
    for part in relative_path(relative).parts:
        path = path / part
        details = path.lstat()
        if getattr(details, "st_file_attributes", 0) & REPARSE or path.is_symlink():
            raise ValueError("Catalog path crosses a reparse point.")
    return path


class KnowledgeCatalog:
    def __init__(self, directory=None):
        directory = Path(directory) if directory else local_directory()
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "knowledge.sqlite3"
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS volumes(
                  id TEXT PRIMARY KEY, serial TEXT NOT NULL, size INTEGER NOT NULL, name TEXT NOT NULL,
                  label TEXT NOT NULL, filesystem TEXT NOT NULL, letter TEXT NOT NULL, previous_letter TEXT,
                  bytes_free INTEGER, created REAL, last_connected REAL, last_scan REAL);
                CREATE TABLE IF NOT EXISTS jobs(
                  id TEXT PRIMARY KEY, volume TEXT NOT NULL REFERENCES volumes(id), started REAL,
                  finished REAL, seconds REAL NOT NULL DEFAULT 0, state TEXT NOT NULL,
                  dirs INTEGER NOT NULL DEFAULT 0, files INTEGER NOT NULL DEFAULT 0,
                  errors INTEGER NOT NULL DEFAULT 0, skipped INTEGER NOT NULL DEFAULT 0);
                CREATE UNIQUE INDEX IF NOT EXISTS one_pending_job ON jobs(volume) WHERE finished IS NULL;
                CREATE TABLE IF NOT EXISTS queue(job TEXT, path TEXT, PRIMARY KEY(job,path));
                CREATE TABLE IF NOT EXISTS files(
                  id INTEGER PRIMARY KEY, volume TEXT NOT NULL REFERENCES volumes(id),
                  relative TEXT NOT NULL, kind TEXT NOT NULL, size INTEGER, modified INTEGER,
                  metadata TEXT NOT NULL DEFAULT '{}', seen TEXT, missing INTEGER NOT NULL DEFAULT 0,
                  UNIQUE(volume,relative));
                CREATE INDEX IF NOT EXISTS files_type ON files(kind,volume,missing);
                CREATE VIRTUAL TABLE IF NOT EXISTS video_search USING fts5(
                  title, filename, folder, description, tags, channel, tokenize='unicode61');
                CREATE TABLE IF NOT EXISTS scan_issues(
                  job TEXT, relative TEXT, message TEXT, PRIMARY KEY(job,relative,message));
                CREATE TABLE IF NOT EXISTS legacy_zim(
                  uuid TEXT, volume_serial TEXT, volume_label TEXT, relative TEXT, title TEXT,
                  language TEXT, published TEXT, bytes INTEGER, index_note TEXT, status TEXT,
                  PRIMARY KEY(volume_serial,relative));
            """)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=25)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db

    def enroll(self, v, name=None):
        with self.connect() as db:
            registered = db.execute("SELECT * FROM volumes WHERE id=?", (v.id,)).fetchone()
            if registered:
                if (registered["serial"], registered["size"]) != (v.serial, v.size):
                    raise ValueError("Volume identity is ambiguous.")
                previous = registered["previous_letter"] if registered["letter"] == v.letter else registered["letter"]
                db.execute("""UPDATE volumes SET letter=?,previous_letter=?,label=?,filesystem=?,
                              bytes_free=?,last_connected=? WHERE id=?""",
                           (v.letter, previous, v.label, v.filesystem, v.free, time(), v.id))
            else:
                db.execute("""INSERT INTO volumes(id,serial,size,name,label,filesystem,letter,
                              bytes_free,created,last_connected) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                           (v.id, v.serial, v.size, name or v.label or "External knowledge drive",
                            v.label, v.filesystem, v.letter, v.free, time(), time()))

    def import_legacy(self, source):
        with source.open("rb") as stream:
            raw = stream.read(16_000_001)
        if len(raw) > 16_000_000:
            raise ValueError("Inventory exceeds the local import limit.")
        rows = json.loads(raw.decode("utf-8-sig"))["archives"]
        with self.connect() as db:
            for r in rows:
                db.execute("""INSERT OR REPLACE INTO legacy_zim VALUES(?,?,?,?,?,?,?,?,?,?)""",
                           tuple(r.get(k) for k in ("uuid","volume_serial","volume_label","relative_path",
                                 "title","language","publication_date","bytes","fulltext_index","availability")))
        return len(rows)

    def volume_status(self, connected=None):
        current = discover() if connected is None else connected
        matches = {v.id: v for v in current if sum(x.id == v.id for x in current)==1}
        with self.connect() as db:
            rows = [dict(row) for row in db.execute("SELECT * FROM volumes ORDER BY name")]
        for row in rows:
            v = matches.get(row["id"])
            row["connected"] = bool(v and (v.serial,v.size)==(row["serial"],row["size"]))
            row["current_letter"] = v.letter if row["connected"] else None
        return rows

    def rename_drive(self, identity, label):
        label = label.strip()
        if not 1 <= len(label) <= 100 or any(ord(c) < 32 for c in label):
            raise ValueError("Enter a drive name of 1 to 100 characters.")
        with self.connect() as db:
            changed = db.execute("UPDATE volumes SET name=? WHERE id=?", (label,identity))
            if changed.rowcount != 1:
                raise ValueError("This catalog drive is unavailable.")

    def scan(self, v, progress=None, stop=None, incremental=False):
        """Commit each directory together with its children and resume at the next pending directory."""
        start = time()
        if not any(row["id"] == v.id and row["connected"] for row in self.volume_status([v])):
            raise ValueError("Enroll the connected drive before scanning.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT id FROM jobs WHERE volume=? AND finished IS NULL", (v.id,)).fetchone()
            job = row["id"] if row else uuid4().hex
            if row is None:
                db.execute("INSERT INTO jobs(id,volume,started,state) VALUES(?,?,?,'running')",(job,v.id,start))
                db.execute("INSERT INTO queue VALUES(?,?)",(job,"."))
            else:
                db.execute("UPDATE jobs SET state='running' WHERE id=?",(job,))
        complete = False
        try:
            while not (stop and stop()):
                with self.connect() as db:
                    queued = db.execute("SELECT path FROM queue WHERE job=? ORDER BY path LIMIT 1",(job,)).fetchone()
                if queued is None:
                    complete = True
                    break
                if os.name == "nt" and volume_id(v.letter) != v.id:
                    break
                folder = queued["path"]
                try:
                    entries, children, skipped = read_directory(v.root, folder)
                except FileNotFoundError:
                    if not v.root.is_dir():
                        break
                    entries, children, skipped = [], [], 0
                    self.issue(job,folder,"Directory was no longer present.")
                except (OSError,ValueError):
                    if not v.root.is_dir():
                        break
                    entries, children, skipped = [], [], 0
                    self.issue(job,folder,"Directory was inaccessible or outside the scan policy.")
                self.record(v, job, folder, entries, children, skipped, incremental)
                if progress:
                    progress(self.job(job))
        finally:
            with self.connect() as db:
                errors = db.execute("SELECT errors FROM jobs WHERE id=?",(job,)).fetchone()[0]
                state = "completed with omissions" if complete and errors else "completed" if complete else "paused"
                mark = time() if complete else None
                db.execute("UPDATE jobs SET state=?,finished=?,seconds=seconds+? WHERE id=?",(state,mark,time()-start,job))
                if complete:
                    db.execute("UPDATE volumes SET last_scan=? WHERE id=?",(mark,v.id))
                    if not errors:
                        db.execute("UPDATE files SET missing=1 WHERE volume=? AND seen<>?",(v.id,job))
        return self.job(job)

    def issue(self, job, path, message):
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO scan_issues VALUES(?,?,?)",(job,path,message))
            db.execute("UPDATE jobs SET errors=errors+1 WHERE id=?",(job,))

    def job(self, token):
        with self.connect() as db:
            return dict(db.execute("SELECT * FROM jobs WHERE id=?",(token,)).fetchone())

    def recent_jobs(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM jobs ORDER BY started DESC LIMIT 20")]

    def record(self, v, job, folder, entries, children, skipped, incremental):
        with self.connect() as db:
            index = {}
            details = {entry.name:info for entry,info in entries}
            for entry, info in entries:
                parts = entry.name.casefold().split(".")
                for count in range(1,min(4,len(parts))):
                    index.setdefault(".".join(parts[:-count]),[]).append(entry.name)
            for entry, info in entries:
                rel = (PurePosixPath(folder)/entry.name).as_posix()
                kind = file_kind(entry.name)
                previous = db.execute("SELECT * FROM files WHERE volume=? AND relative=?",(v.id,rel)).fetchone()
                if (incremental and previous and kind!="video" and
                        (info.st_size,info.st_mtime_ns)==(previous["size"],previous["modified"])):
                    db.execute("UPDATE files SET seen=?,missing=0 WHERE id=?",(job,previous["id"]))
                    continue
                meta = {}
                if kind == "video":
                    path = Path(entry.path)
                    related = associations(path.name,index.get(path.stem.casefold(),()))
                    stamps = sorted((name,details[name].st_size,details[name].st_mtime_ns)
                                    for paths in related.values() for name in paths)
                    fingerprint = hashlib.sha256(json.dumps(stamps).encode()).hexdigest()
                    unchanged = (incremental and previous and previous["kind"]=="video" and
                                 (info.st_size,info.st_mtime_ns)==(previous["size"],previous["modified"]))
                    if unchanged and json.loads(previous["metadata"]).get("sidecar_signature")==fingerprint:
                        db.execute("UPDATE files SET seen=?,missing=0 WHERE id=?", (job,previous["id"]))
                        continue
                    meta = video_metadata(path,related)
                    meta["sidecar_signature"] = fingerprint
                encoded = json.dumps(meta,ensure_ascii=False,allow_nan=False)
                rowid = db.execute("""INSERT INTO files(volume,relative,kind,size,modified,metadata,seen)
                           VALUES(?,?,?,?,?,?,?) ON CONFLICT(volume,relative) DO UPDATE SET
                           kind=excluded.kind,size=excluded.size,modified=excluded.modified,
                           metadata=excluded.metadata,seen=excluded.seen,missing=0 RETURNING id""",
                           (v.id,rel,kind,info.st_size,info.st_mtime_ns,encoded,job)).fetchone()[0]
                if kind == "video":
                    db.execute("DELETE FROM video_search WHERE rowid=?",(rowid,))
                    db.execute("""INSERT INTO video_search(rowid,title,filename,folder,description,tags,channel)
                                  VALUES(?,?,?,?,?,?,?)""",
                               (rowid,meta["title"],entry.name,folder,meta["description"],
                                " ".join(meta["tags"]),meta["channel"]))
                elif previous and previous["kind"] == "video":
                    db.execute("DELETE FROM video_search WHERE rowid=?",(rowid,))
            db.executemany("INSERT OR IGNORE INTO queue VALUES(?,?)",((job,c) for c in children))
            db.execute("DELETE FROM queue WHERE job=? AND path=?",(job,folder))
            db.execute("UPDATE jobs SET dirs=dirs+1,files=files+?,skipped=skipped+? WHERE id=?",
                       (len(entries),skipped,job))

    def refresh_filename_provenance(self):
        """Refine downloader filename metadata in SQLite without revisiting a drive."""
        with self.connect() as db:
            rows = db.execute("SELECT id,relative,metadata FROM files WHERE kind='video'")
            for row in rows:
                path = PurePosixPath(row["relative"])
                meta = json.loads(row["metadata"])
                parsed = filename_provenance(path.stem)
                meta.update(filename_youtube_id=parsed["filename_youtube_id"],
                            fragment_candidate=parsed["fragment_candidate"])
                if meta.get("title_source") == "filename":
                    meta["title"] = parsed["filename_title"][:400]
                db.execute("UPDATE files SET metadata=? WHERE id=?",
                           (json.dumps(meta,ensure_ascii=False),row["id"]))
                db.execute("UPDATE video_search SET title=? WHERE rowid=?",(meta["title"],row["id"]))

    def available_video_ids(self, records):
        ids = [record for record in records if type(record) is int and record > 0]
        if not ids:
            return set()
        mounted = {row["id"] for row in self.volume_status() if row["connected"]}
        if not mounted:
            return set()
        placeholders = ",".join("?" for _ in ids)
        with self.connect() as db:
            rows = db.execute(
                f"""SELECT id,volume FROM files WHERE id IN ({placeholders})
                     AND kind='video' AND missing=0
                     AND COALESCE(json_extract(metadata,'$.fragment_candidate'),0)=0""", ids)
            return {row["id"] for row in rows if row["volume"] in mounted}

    def playback_path(self, record, connected=None):
        if type(record) is not int or record < 1:
            raise ValueError("Select a valid catalog record.")
        with self.connect() as db:
            hit = db.execute("""SELECT * FROM files WHERE id=? AND kind='video'
                                AND missing=0 AND COALESCE(json_extract(metadata,'$.fragment_candidate'),0)=0""",(record,)).fetchone()
        if not hit:
            raise ValueError("Video is unavailable.")
        v = next((r for r in self.volume_status(connected) if r["id"]==hit["volume"]),None)
        if not v or not v["connected"]:
            raise ValueError("Reconnect the source drive to play the video.")
        path = ensure_local_path(Path(v["current_letter"]+":/"),hit["relative"])
        if not path.is_file() or path.suffix.casefold() not in VIDEO:
            raise ValueError("The catalog record no longer resolves to a video.")
        info = path.stat()
        if (info.st_size,info.st_mtime_ns)!=(hit["size"],hit["modified"]):
            raise ValueError("The video changed since scanning. Refresh the catalog.")
        return path


def read_directory(root, folder):
    local = ensure_local_path(root,folder)
    entries, children, skipped = [], [], 0
    with os.scandir(local) as directory:
        for item in directory:
            if (item.name.casefold() in SKIP or item.name.startswith(".") or
                    ":" in item.name or "\\" in item.name):
                skipped += 1
                continue
            info = item.stat(follow_symlinks=False)
            if item.is_symlink() or getattr(info,"st_file_attributes",0) & REPARSE:
                skipped += 1
            elif stat.S_ISDIR(info.st_mode):
                children.append((PurePosixPath(folder)/item.name).as_posix())
            elif stat.S_ISREG(info.st_mode):
                entries.append((item,info))
    return entries,children,skipped
