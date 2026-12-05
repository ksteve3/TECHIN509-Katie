"""Search inventory metadata independently of permission to open an archive."""

import sqlite3
from contextlib import closing

from .query_interpretation import terms, words


class ArchiveDirectory:
    def __init__(self,catalog,enabled):
        self.rows=catalog.rows
        self.catalog=catalog
        self.approved={row["uuid"] for row in enabled}

    def vocabulary(self):
        return {w for row in self.rows for key in ("title","category","description")
                for w in words(str(row.get(key) or "")) if 4<=len(w)<=25 and w.isalpha()}

    def ranking(self,query,limit=8,*,approved_only=False):
        eligible=[row for row in self.rows if not approved_only or row.get("uuid") in self.approved]
        by_id=dict(enumerate(eligible,1))
        keys=sorted(terms(query))[:12]
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE VIRTUAL TABLE inventory USING fts5(title,category,description,tokenize='porter unicode61')")
            db.executemany("INSERT INTO inventory(rowid,title,category,description) VALUES (?,?,?,?)",
                           ((ident, str(r.get("title") or r.get("filename") or ""), str(r.get("category") or ""),
                             str(r.get("description") or "")[:1000]) for ident,r in by_id.items()))
            matches=db.execute("SELECT rowid FROM inventory WHERE inventory MATCH ? ORDER BY bm25(inventory,7,4,1),rowid LIMIT ?",
                               (" OR ".join('"'+key+'"' for key in keys),limit)).fetchall() if keys else []
        ranked=[by_id[hit[0]] for hit in matches]
        return (ranked+[r for r in eligible if r not in ranked])[:limit] if approved_only else ranked

    def state(self,row):
        approved,connected,indexed=row.get("uuid") in self.approved,self.catalog.drive(row) is not None,self.catalog.eligible(row)
        return dict(approved=approved,connected=connected,indexed=indexed,search_candidate=approved and connected and indexed)
