"""Local FTS5 search of video names, descriptions, and source metadata."""

import json
import re
import sqlite3
import unicodedata
from .relevance import friendly_drive
from pathlib import PurePosixPath

from .catalog_semantics import search_titles, title_digest, title_text
from .local_vectors import fuse_rankings
from .tool_registry import TEXT, ValidatedTool, array, integer, object_schema

PROFILES = (
    ("micro hydro", ("micro hydro", "microhydro", "hydroelectric", "hydropower")),
    ("solar cells", ("solar cells", "solar panels", "photovoltaic", "pv panels")),
    ("hydraulic ram", ("hydraulic ram pump", "hydraulic ram", "hydram", "water ram pump")),
    ("filtration", ("water filtration", "water filter", "water purification", "slow sand filter")),
    ("permaculture", ("permaculture", "gardening", "organic gardening", "garden soil", "market garden")),
    ("alternative building", ("alternative building", "natural building", "earthship", "cob house",
                              "earthen building", "straw bale", "rammed earth", "earthbag", "superadobe", "tiny house build", "built this tiny house")),
    ("food preservation", ("food preservation", "pressure canning", "canning", "root cellar",
                           "food dehydrator", "freeze drying", "food fermentation")),
    ("off grid solar", ("off grid solar", "off grid photovoltaic", "solar battery bank",
                        "solar power system", "solar generator", "off grid power")),
    ("alternative energy", ("alternative energy", "renewable energy", "solar power", "solar panels",
                            "photovoltaic", "wind turbine", "micro hydro", "off grid energy",
                            "hydroelectric", "geothermal energy")),
    ("renewable energy", ("renewable energy", "alternative energy", "solar power", "solar panels",
                          "photovoltaic", "wind turbine", "micro hydro", "off grid energy",
                          "hydroelectric", "geothermal energy")),
)
STOP = {"where","are","my","youtube","videos","video","about","find","me","show","for",
        "of","the","a","an","please","is","that","i","some","with","how","to","all","which","drive",
        "contains","most","resources"}
QUERY_FILLERS = STOP | {"can", "could", "does", "do", "what", "would", "work", "works",
                       "have", "any", "explain", "explains", "explaining", "system", "systems"}


def words(value):
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return re.findall(r"[^\W_]+", normalized, re.UNICODE)


def phrases(query):
    normalized = " ".join(words(query))
    for marker, equivalents in PROFILES:
        if marker in normalized:
            return equivalents
    topic = " ".join(word for word in words(query) if word not in STOP)[:120]
    return (topic,) if topic else ()


class CatalogSearch:
    def __init__(self, catalog, *, semantic=False, expanded_keywords=False):
        self.catalog = catalog
        self.semantic = semantic
        self.expanded_keywords = expanded_keywords

    def search(self, query, limit=10, drive=None, connected=None, transcript=None, volumes=None):
        terms = phrases(query)
        if not terms:
            return []
        expression = " OR ".join('"' + " ".join(words(term)) + '"' for term in terms)
        return self._search(expression, terms, limit, drive, connected, transcript, volumes)

    def _search(self, expression, terms, limit, drive=None, connected=None, transcript=None, volumes=None):
        status = {row["id"]:row for row in self.catalog.volume_status(volumes)}
        conditions = ["video_search MATCH ?", "f.kind='video'", "f.missing=0",
                      "COALESCE(json_extract(f.metadata,'$.fragment_candidate'),0)=0"]
        args = [expression]
        allowed = [key for key,row in status.items()
                   if (drive is None or drive.casefold() in (row["name"].casefold(),
                       row["letter"].casefold(), (row["current_letter"] or "").casefold()))
                   and (connected is None or row["connected"] == connected)]
        if not allowed:
            return []
        conditions.append("f.volume IN (" + ",".join("?" for _ in allowed) + ")")
        args.extend(allowed)
        has_sidecar = """(json_type(f.metadata,'$.sidecars.subtitle')='array'
                         OR json_type(f.metadata,'$.sidecars.transcript')='array')"""
        if transcript is not None:
            conditions.append(f"(COALESCE({has_sidecar},0) = ?)")
            args.append(int(transcript))
        args.append(limit)
        statement = """SELECT f.*,
                  bm25(video_search,12,8,0.5,2,2,0.4) AS score
                  FROM video_search JOIN files f ON f.id=video_search.rowid WHERE """
        with self.catalog.connect() as db:
            rows = list(db.execute(statement + " AND ".join(conditions) + " ORDER BY score,f.id LIMIT ?",args))
        return [self.result(row,status[row["volume"]],terms) for row in rows]

    def token_candidates(self, query, limit, volumes=None):
        """Use BM25 on distinctive terms with a minimum query-coverage constraint."""
        terms = tuple(dict.fromkeys(token for token in words(query)
                                    if token not in QUERY_FILLERS and len(token) > 1))[:10]
        if len(terms) < 2:
            return []
        quoted = tuple(f'"{word}"' for word in terms)
        if len(quoted) <= 3:
            expression = " AND ".join(quoted)
        else:
            expression = " OR ".join("(" + " AND ".join(quoted[i:i+3]) + ")"
                                     for i in range(len(quoted)-2))
        return self._search(expression, terms, limit, volumes=volumes)

    def search_with_suggestions(self, query, limit):
        lexical = self.search(query, limit)
        if not (self.semantic or self.expanded_keywords):
            return lexical
        keyword = self.token_candidates(query, limit)
        if keyword:
            by_id = {hit["record"]: hit for hit in keyword + lexical}
            order = fuse_rankings([hit["record"] for hit in lexical], [hit["record"] for hit in keyword])
            exact = [i for i in order if words(by_id[i]["title"]) == words(query)]
            lexical = [by_id[i] for i in (exact + [i for i in order if i not in exact])[:limit]]
        if not self.semantic:
            return lexical
        try:
            candidates = search_titles(query, limit)
        except (ImportError, OSError, RuntimeError, sqlite3.Error, ValueError, KeyError):
            return lexical
        if not candidates:
            return lexical
        status = {row["id"]: row for row in self.catalog.volume_status()}
        hits = {item["record"]: item for item in lexical}
        ranked = []
        with self.catalog.connect() as db:
            for record, digest in candidates:
                row = db.execute("""SELECT * FROM files WHERE id=? AND kind='video' AND missing=0
                                 AND COALESCE(json_extract(metadata,'$.fragment_candidate'),0)=0""",
                                 (record,)).fetchone()
                if row is None or row["volume"] not in status:
                    continue
                if title_digest(title_text(json.loads(row["metadata"]))) != digest:
                    continue
                ranked.append(record)
                if record not in hits:
                    hits[record] = self.result(row, status[row["volume"]], ())
                    hits[record]["matches"] = ["title similarity (suggestion)"]
        if not ranked:
            return lexical
        exact = [record for record, item in hits.items() if words(item["title"]) == words(query)]
        combined = fuse_rankings([item["record"] for item in lexical], ranked)
        grouped = {}
        for record in exact + [i for i in combined if i not in exact]:
            title_key = tuple(words(hits[record]["title"])) or (record,)
            grouped.setdefault(title_key, hits[record])
        return list(grouped.values())[:limit]

    @staticmethod
    def result(row, volume, terms):
        meta = json.loads(row["metadata"])
        folder = str(PurePosixPath(row["relative"]).parent)
        evidence = []
        for name,value in (("title",meta.get("title","")),("filename",PurePosixPath(row["relative"]).name),
                           ("description",meta.get("description","")),("tags"," ".join(meta.get("tags",[]))),
                           ("folder",folder),("channel",meta.get("channel",""))):
            content = " "+" ".join(words(value))+" "
            if any(f" {term} " in content for term in terms):
                evidence.append(name)
        return {"record":row["id"],"title":meta["title"],"title_source":meta["title_source"],
                "drive":friendly_drive(volume),"path":row["relative"],"metadata":meta,
                "availability":"Connected" if volume["connected"] else "Disconnected",
                "matches":evidence}

    def energy_counts(self):
        """Count catalog video matches plus renewable-energy document, ZIM and audio filenames."""
        terms = phrases("renewable energy")
        expression = " OR ".join('"' + term + '"' for term in terms)
        with self.catalog.connect() as db:
            counts = {r["id"]:dict(drive=r["name"],videos=0,other=0)
                      for r in db.execute("SELECT id,name FROM volumes")}
            for row in db.execute("""SELECT f.volume,count(*) AS n FROM video_search
                        JOIN files f ON f.id=video_search.rowid WHERE video_search MATCH ?
                        AND f.missing=0 AND COALESCE(json_extract(f.metadata,'$.fragment_candidate'),0)=0
                        GROUP BY f.volume""",(expression,)):
                counts[row["volume"]]["videos"]=row["n"]
            for row in db.execute("""SELECT volume,relative FROM files WHERE
                       kind IN ('document','audio','zim') AND missing=0"""):
                filename = " "+" ".join(words(PurePosixPath(row["relative"]).stem))+" "
                if any(f" {term} " in filename for term in terms):
                    counts[row["volume"]]["other"]+=1
        return sorted(counts.values(),key=lambda item:-(item["videos"]+item["other"]))

    def tool(self):
        def run(query, limit=8, result_format="summary"):
            if len(query) > 240:
                raise ValueError("Catalog queries are limited to 240 characters.")
            if " most " in f" {' '.join(words(query))} ":
                rows = self.energy_counts() if any(s in query.casefold() for s in
                                                   ("renewable energy","alternative energy")) else []
                return {"results":[f'{r["drive"]} · {r["videos"]} video matches · {r["other"]} other resources'
                                   for r in rows]}
            hits = self.search_with_suggestions(query, limit)
            summaries = [
                f'{r["record"]} · {r["title"][:280]} · {r["drive"][:120]} · '
                f'{r["availability"]} · {r["path"][:1100]} · ' + ", ".join(r["matches"])
                for r in hits
            ]
            if result_format == "summary":
                return {"results": summaries}
            if result_format != "records":
                raise ValueError("Unsupported result format.")
            records = [{k: r[k] for k in ("record", "title", "drive", "path", "availability", "matches")}
                       for r in hits]
            return {"results": summaries, "records": records}

        return ValidatedTool("search_knowledge_catalog","Find local videos and source drives.",
              object_schema({"query":{"type":"string","minLength":1,"maxLength":240},
                             "limit":integer(30), "result_format":TEXT}, ["query"]),
              run,object_schema({
                  "results":array(TEXT,30),
                  "records":array(object_schema({
                      "record":integer(2**63-1),"title":TEXT,"drive":TEXT,"path":TEXT,
                      "availability":TEXT,"matches":array(TEXT,6)
                  }),30)
              },["results"]))
