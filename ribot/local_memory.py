"""User-approved notes plus bounded, read-only episodic lookup."""

import json
import re
import time
from datetime import datetime, time as midnight, timedelta

from .tool_registry import TEXT, ValidatedTool, array, integer, object_schema

KINDS=("preference","vocabulary","procedure","summary")
MAX_NOTES=250


class ApprovedMemory:
    def __init__(self, library):
        self.library=library
        with library.database() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS approved_memory(id INTEGER PRIMARY KEY,
                        kind TEXT NOT NULL,note TEXT NOT NULL,origin TEXT NOT NULL,modified REAL NOT NULL)""")

    def list(self):
        with self.library.database() as db:
            return [dict(r) for r in db.execute(
                "SELECT * FROM approved_memory ORDER BY modified DESC LIMIT ?",(MAX_NOTES,))]

    def save(self, kind, note, *, approved, record=None, origin="User-approved note"):
        if approved is not True:
            raise ValueError("Explicit approval is required to save memory.")
        if (kind not in KINDS or not isinstance(note,str) or not 1<=len(note.strip())<=800
                or origin not in ("User-approved note","Extractive summary, derived from original turns")):
            raise ValueError("Invalid memory note.")
        with self.library.database() as db:
            db.execute("BEGIN IMMEDIATE")
            if record is None:
                existing = db.execute("SELECT id FROM approved_memory WHERE kind=? AND note=? AND origin=?",
                                      (kind,note.strip(),origin)).fetchone()
                if existing:
                    return existing["id"]
                if db.execute("SELECT count(*) FROM approved_memory").fetchone()[0]>=MAX_NOTES:
                    raise ValueError("The saved-note limit has been reached.")
                return db.execute("""INSERT INTO approved_memory(kind,note,origin,modified) VALUES(?,?,?,?)""",
                                  (kind,note.strip(),origin,time.time())).lastrowid
            if type(record) is not int or record<1:
                raise ValueError("Invalid memory ID.")
            result=db.execute("UPDATE approved_memory SET kind=?,note=?,origin=?,modified=? WHERE id=?",
                              (kind,note.strip(),origin,time.time(),record))
            if not result.rowcount:
                raise ValueError("That saved note is unavailable.")
            return record

    def delete(self, record, *, approved):
        if approved is not True:
            raise ValueError("Confirm before removing a saved note.")
        with self.library.database() as db:
            db.execute("DELETE FROM approved_memory WHERE id=?",(record,))

    def summary(self, chat_id):
        recent=self.library.turns(chat_id)[-3:]
        return "\n".join("User asked: "+r["question"][:180] for r in recent)

    def search(self, query, limit=6):
        if not self.library.get("memory_enabled",True):
            return []
        lowered = query.casefold()
        day = datetime.now().date()
        bounds = None
        if "yesterday" in lowered:
            bounds = (day - timedelta(days=1),day)
        elif "last week" in lowered:
            week = day - timedelta(days=day.weekday())
            bounds = (week - timedelta(days=7),week)
        stop = {"find","search","memory","memories","chat","chats","conversation","conversations","about",
                "previous","saved","notes","private","please","which","discuss","discussed","discussion",
                "continue","yesterday","last","week","video","videos","did","the","looked","that",
                "those","contained","drive","what","learn","our","previously"}
        terms = list(dict.fromkeys(word for word in re.findall(r"[\w-]{3,}",lowered)
                      if word not in stop))[:5]
        if not terms and bounds is None:
            return []
        values = tuple(terms)
        note_match = " AND ".join("instr(lower(note),?)>0" for _ in terms) or "1"
        turn_match = " AND ".join("instr(lower(question || ' ' || answer || ' ' || "
                                  "COALESCE(json_extract(details,'$.catalog_records'),'') || ' ' || "
                                  "COALESCE(json_extract(details,'$.subtitle_hits'),'')),?)>0"
                                  for _ in terms) or "1"
        query_args = values
        if bounds:
            turn_match += " AND t.created>=? AND t.created<?"
            query_args += tuple(datetime.combine(d,midnight.min).timestamp() for d in bounds)
        if not terms and re.search(r"\bvideos?\b", lowered):
            turn_match += """ AND (json_array_length(details,'$.catalog_records')>0
                              OR json_array_length(details,'$.subtitle_hits')>0)"""
        with self.library.database() as db:
            notes = [] if bounds else db.execute(
                f"SELECT kind,note,origin FROM approved_memory WHERE {note_match} ORDER BY modified DESC LIMIT ?",
                (*values,limit)).fetchall()
            remaining = limit-len(notes)
            turns = db.execute(f"""SELECT c.title,t.question,t.answer,t.details FROM turns t JOIN chats c ON c.id=t.chat
                              WHERE {turn_match} ORDER BY t.id DESC LIMIT ?""",
                              (*query_args,remaining)).fetchall()
        found = [{"type":r["kind"],"label":r["origin"],"text":r["note"][:500]} for r in notes]
        for row in turns:
            text = "Question: " + row["question"][:180] + "\nAnswer: " + row["answer"][:200]
            details = json.loads(row["details"])
            media = details.get("catalog_records", []) + details.get("subtitle_hits", [])
            for item in media[:3]:
                if item.get("title") and item.get("drive"):
                    text += f'\nPrior video result: {item["title"][:100]} · {item["drive"][:80]}'
            found.append({"type":"episodic", "label":"Original saved conversation · " + row["title"],
                          "text": text})
        return found

    def tool(self):
        def run(query,limit=6):
            return {"matches":self.search(query,limit)}
        return ValidatedTool("search_conversation_memory",
            "Find user-approved notes and original past chat excerpts on explicit request.",
            object_schema({"query":{"type":"string","minLength":1,"maxLength":240},"limit":integer(12)},["query"]),
            run,object_schema({"matches":array(object_schema({"type":TEXT,"label":TEXT,"text":TEXT}),12)}))
