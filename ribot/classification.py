"""Local multi-label rules with reversible overrides and batched persistence."""

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from pathlib import PurePosixPath

from .private_paths import private_path
from .relevance import entertainment, normalize

RULES = {
    "Emergency preparedness": r"emergency|power outage|preparedness|disaster",
    "Renewable energy": r"solar|photovoltaic|wind turbine|hydroelectric|renewable energy",
    "Sustainable living": r"permaculture|compost|sustainable|greywater|off grid",
    "Engineering and fabrication": r"machining|soldering|fabrication|engineering|welding",
    "Science and education": r"lesson|science|course|tutorial|education",
    "Nature and ethnobotany": r"botany|ethnobotany|native plant|wildlife|ecology",
    "Food and preservation": r"food preservation|canning|fermentation|dehydrator",
    "Health and first aid": r"first aid|public health|medicine",
    "History and general reference": r"history|encyclopedia|documentary|reference",
}
CATEGORIES = (*RULES, "Entertainment", "Unclassified")


def classify(title, folder="", metadata=None):
    if entertainment(title + " " + folder):
        return ["Entertainment"], .95
    meta = metadata or {}
    text = normalize(" ".join((title, folder, " ".join(meta.get("tags", [])), meta.get("description", "")[:500])))
    labels = [name for name, rule in RULES.items() if re.search(rf"\b(?:{rule})\b", text)]
    return (labels, .65) if labels else (["Unclassified"], 0.0)


class ClassificationStore:
    def __init__(self, path=None):
        self.path = path or private_path("catalog", "classifications.sqlite3")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""CREATE TABLE IF NOT EXISTS inferred(record INTEGER PRIMARY KEY,digest TEXT NOT NULL,
                labels TEXT NOT NULL,confidence REAL NOT NULL,method TEXT NOT NULL,version TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS overrides(record INTEGER PRIMARY KEY,labels TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS progress(job INTEGER PRIMARY KEY CHECK(job=1), cursor INTEGER NOT NULL);""")

    def override(self, record, labels):
        if type(record) is not int or record < 1 or not set(labels) <= set(CATEGORIES):
            raise ValueError("Choose a valid resource and supported categories.")
        with closing(sqlite3.connect(self.path)) as db, db:
            if labels:
                db.execute("INSERT OR REPLACE INTO overrides VALUES (?,?)", (record,json.dumps(sorted(set(labels)))))
            else:
                db.execute("DELETE FROM overrides WHERE record=?", (record,))

    def get(self, record):
        return read_classification(self.path, record)

    def update(self, catalog, after=None, limit=250):
        if after is None:
            with closing(sqlite3.connect(self.path)) as db:
                row = db.execute("SELECT cursor FROM progress WHERE job=1").fetchone()
            after = row[0] if row else 0
        if not 1 <= limit <= 1000 or after < 0:
            raise ValueError("Use a valid bounded batch.")
        with catalog.connect() as source:
            rows = source.execute("""SELECT id,relative,metadata FROM files WHERE id>? AND missing=0
                AND kind IN ('video','document') ORDER BY id LIMIT ?""", (after,limit)).fetchall()
        with closing(sqlite3.connect(self.path)) as db, db:
            for row in rows:
                digest = hashlib.sha256((row['relative']+'\0'+row['metadata']).encode()).hexdigest()
                existing = db.execute("SELECT digest,version FROM inferred WHERE record=?", (row['id'],)).fetchone()
                if existing == (digest,'rules-v1'):
                    continue
                metadata = json.loads(row['metadata'])
                path = PurePosixPath(row['relative'])
                labels,confidence = classify(metadata.get('title') or path.stem,str(path.parent),metadata)
                db.execute("INSERT OR REPLACE INTO inferred VALUES (?,?,?,?,?,?)",
                           (row['id'],digest,json.dumps(labels),confidence,'metadata rules','rules-v1'))
            if rows:
                db.execute("INSERT OR REPLACE INTO progress VALUES(1,?)", (rows[-1]['id'],))
        return rows[-1]['id'] if rows else None


def read_classification(path, record):
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        row = db.execute("SELECT labels,1.0,'manual','manual' FROM overrides WHERE record=?", (record,)).fetchone()
        if row is None:
            row = db.execute("SELECT labels,confidence,method,version FROM inferred WHERE record=?", (record,)).fetchone()
    return (json.loads(row[0]), *row[1:]) if row else None


def saved_categories(record):
    path = private_path("catalog", "classifications.sqlite3")
    if not path.is_file():
        return None
    try:
        return read_classification(path, record)
    except sqlite3.Error:
        return None
