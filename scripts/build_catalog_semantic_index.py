"""Build and control the local catalog metadata index after its promotion test passes."""

import argparse
import hashlib
import json
import msvcrt
import shutil
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ribot.knowledge_catalog import KnowledgeCatalog
from ribot.local_vectors import BATCH, OllamaEmbeddings, VectorCache
from ribot.private_paths import private_path
from scripts.evaluate_intelligence import guard


def state_database():
    path=private_path("indexes","catalog-semantic-members.sqlite3")
    path.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path,timeout=10)
    db.row_factory=sqlite3.Row
    db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS job(
            provider TEXT PRIMARY KEY, dimension INTEGER NOT NULL, generation TEXT NOT NULL,
            state TEXT NOT NULL, cursor INTEGER NOT NULL, total INTEGER NOT NULL,
            processed INTEGER NOT NULL, updated REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS members(
            provider TEXT NOT NULL, record INTEGER NOT NULL, digest TEXT NOT NULL,
            generation TEXT NOT NULL, fragment INTEGER NOT NULL,
            PRIMARY KEY(provider,record)
        );
        CREATE INDEX IF NOT EXISTS members_digest ON members(provider,digest);
    """)
    return db


def display(db):
    for row in db.execute("SELECT * FROM job ORDER BY updated DESC"):
        member=db.execute("""SELECT count(*) AS n,count(DISTINCT digest) AS unique_n,
                           sum(fragment) AS fragments FROM members WHERE provider=?""",
                         (row["provider"],)).fetchone()
        folder=private_path("indexes")
        sizes=sum(file.stat().st_size for file in folder.glob("*.sqlite3*"))
        print({**dict(row),"mapped":member["n"],"unique_texts":member["unique_n"],
               "fragment_records":member["fragments"],"index_directory_bytes":sizes},flush=True)


def text_of(metadata):
    return metadata.get("title", "").strip()[:1000]


def build(db,delay):
    gate=json.loads(private_path("benchmarks","expanded-catalog-semantics.json").read_text())
    if not gate["summary"]["eligible_for_full_index"]:
        raise SystemExit("Held-out evaluation gate did not pass. Full indexing was not started.")
    if shutil.disk_usage(private_path("indexes")).free<300_000_000:
        raise SystemExit("Reserve at least 300 MB for the local index.")
    lock_path=private_path("indexes","catalog-semantic.lock")
    with lock_path.open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            raise SystemExit("A semantic indexing worker is already active.")
        index_batches(db,delay)


def index_batches(db,delay):
    provider=OllamaEmbeddings()
    cache=VectorCache()
    catalog=KnowledgeCatalog()
    with catalog.connect() as source:
        total=source.execute("SELECT count(*) FROM files WHERE kind='video' AND missing=0").fetchone()[0]
        namespace=provider.identity
        previous=db.execute("SELECT * FROM job WHERE provider=?",(namespace,)).fetchone()
        if previous is None or previous["state"] in ("completed","cancelled"):
            generation=uuid4().hex
            cursor=processed=0
        else:
            generation,cursor,processed=previous["generation"],previous["cursor"],previous["processed"]
        with db:
            db.execute("INSERT OR REPLACE INTO job VALUES(?,?,?,'running',?,?,?,?)",
                       (namespace,provider.dimension,generation,cursor,total,processed,time.time()))
        last=time.monotonic()
        while True:
            mode=db.execute("SELECT state FROM job WHERE provider=?",(namespace,)).fetchone()[0]
            if mode!="running":
                display(db)
                return
            rows=source.execute("""SELECT id,metadata FROM files WHERE kind='video' AND missing=0
                                AND id>? ORDER BY id LIMIT ?""",(cursor,BATCH)).fetchall()
            if not rows:
                with db:
                    db.execute("DELETE FROM members WHERE provider=? AND generation<>?",
                               (namespace,generation))
                    db.execute("UPDATE job SET state='completed',updated=? WHERE provider=? AND state='running'",
                               (time.time(),namespace))
                display(db)
                return
            meta=[json.loads(row["metadata"]) for row in rows]
            texts=[text_of(m) for m in meta]
            if any(not text for text in texts):
                raise ValueError("A video record has no indexable metadata.")
            cache.embed(provider,texts)
            cursor=rows[-1]["id"]
            processed+=len(rows)
            with db:
                db.executemany("INSERT OR REPLACE INTO members VALUES(?,?,?,?,?)",
                    [(namespace,row["id"],hashlib.sha256(("document:"+text).encode()).hexdigest(),
                      generation,int(m.get("fragment_candidate",False)))
                     for row,text,m in zip(rows,texts,meta)])
                db.execute("UPDATE job SET cursor=?,processed=?,updated=? WHERE provider=?",
                           (cursor,processed,time.time(),namespace))
            if time.monotonic()-last>=12:
                print(f"Semantic metadata: {processed:,}/{total:,}",flush=True)
                last=time.monotonic()
            time.sleep(delay)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("start","resume","pause","cancel","status"))
    parser.add_argument("--delay",type=float,default=.04)
    args=parser.parse_args()
    if not 0<=args.delay<=.5:
        parser.error("Delay must be between zero and .5 seconds.")
    sys.addaudithook(guard)
    with closing(state_database()) as db:
        if args.action in ("start","resume"):
            build(db,args.delay)
        elif args.action=="status":
            display(db)
        else:
            value="paused" if args.action=="pause" else "cancelled"
            with db:
                db.execute("UPDATE job SET state=?,updated=? WHERE state IN ('running','paused')",
                           (value,time.time()))
            display(db)
