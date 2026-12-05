"""Private SQLite storage for conversations, source evidence and archive preferences."""

import json
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4


class LibraryStore:
    def __init__(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / "library.sqlite3"
        with self.database() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS chats(
                    id TEXT PRIMARY KEY, title TEXT NOT NULL, updated REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS turns(
                    id INTEGER PRIMARY KEY, chat TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
                    question TEXT NOT NULL, answer TEXT NOT NULL, details TEXT NOT NULL, created REAL);
                CREATE INDEX IF NOT EXISTS turns_by_chat ON turns(chat, id);
                CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)
            db.execute("BEGIN IMMEDIATE")
            columns = {row[1] for row in db.execute("PRAGMA table_info(turns)")}
            if "created" not in columns:
                db.execute("ALTER TABLE turns ADD COLUMN created REAL")

    @contextmanager
    def database(self):
        with closing(sqlite3.connect(self.path, timeout=4)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            with db:
                yield db

    def recent(self, query=""):
        with self.database() as db:
            return [dict(row) for row in db.execute("""
                SELECT * FROM chats WHERE instr(lower(title),lower(?)) OR EXISTS (
                    SELECT 1 FROM turns WHERE turns.chat=chats.id AND
                    (instr(lower(question),lower(?)) OR instr(lower(answer),lower(?))))
                ORDER BY updated DESC LIMIT 100
            """, (query, query, query))]

    def append(self, chat_id, question, answer, details):
        if not isinstance(question, str) or not question.strip() or len(question) > 600:
            raise ValueError("Enter a question of up to 600 characters.")
        if not isinstance(answer, str) or not answer or len(answer) > 32000:
            raise ValueError("Response exceeds the local storage limit.")
        encoded = json.dumps(details, ensure_ascii=False, allow_nan=False)
        if len(encoded) > 64000:
            raise ValueError("Evidence exceeds the local storage limit.")
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            if chat_id is None:
                chat_id = uuid4().hex
                db.execute("INSERT INTO chats VALUES (?,?,?)",
                           (chat_id, " ".join(question.split())[:64], time.time()))
            elif not db.execute("SELECT 1 FROM chats WHERE id=?", (chat_id,)).fetchone():
                raise ValueError("This conversation has been deleted.")
            if db.execute("SELECT count(*) FROM turns WHERE chat=?", (chat_id,)).fetchone()[0] >= 100:
                raise ValueError("Start a new chat to continue.")
            db.execute("INSERT INTO turns(chat, question, answer, details, created) VALUES(?,?,?,?,?)",
                       (chat_id, question, answer, encoded, time.time()))
            db.execute("UPDATE chats SET updated=? WHERE id=?", (time.time(), chat_id))
        return chat_id

    def turns(self, chat_id):
        with self.database() as db:
            return [dict(row) | {"details": json.loads(row["details"])} for row in
                    db.execute("SELECT * FROM turns WHERE chat=? ORDER BY id", (chat_id,))]

    def rename(self, chat_id, title):
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 80:
            raise ValueError("Use a title between 1 and 80 characters.")
        with self.database() as db:
            db.execute("UPDATE chats SET title=? WHERE id=?", (title.strip(), chat_id))

    def delete(self, chat_id):
        with self.database() as db:
            db.execute("DELETE FROM chats WHERE id=?", (chat_id,))

    def clear(self, *, confirmed=False):
        if confirmed is not True:
            raise ValueError("Confirm before clearing saved conversations.")
        with self.database() as db:
            db.execute("DELETE FROM chats")

    def get(self, key, default=None):
        with self.database() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return json.loads(row[0]) if row else default

    def set(self, key, value):
        with self.database() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, json.dumps(value)))
