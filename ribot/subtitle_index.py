"""Incrementally index bounded caption files already stored next to enrolled videos."""

import json
import re
import sqlite3
from contextlib import closing
from pathlib import PurePosixPath

from .catalog_search import words
from .classification import saved_categories
from .relevance import contains_phrase, educational_terms, entertainment, friendly_drive, normalize
from .knowledge_catalog import ensure_local_path
from .private_paths import private_path
from .tool_registry import TEXT, ValidatedTool, array, integer, object_schema

MAX_FILE_BYTES = 1_048_576
MAX_CUES = 12_000
TIMING = re.compile(r"(?m)^[ \t]*(\d{1,2}:\d{2}(?::\d{2})?[.,]\d{2,3})\s*-->\s*"
                    r"(\d{1,2}:\d{2}(?::\d{2})?[.,]\d{2,3})[^\r\n]*\n")


def milliseconds(value):
    stamp, fraction = re.split(r"[.,]",value)
    pieces = [int(i) for i in stamp.split(":")]
    if any(i>=60 for i in pieces[-2:]) or len(pieces) not in (2,3):
        raise ValueError("Invalid cue timestamp.")
    seconds = 0
    for piece in pieces:
        seconds=seconds*60+piece
    return seconds*1000+int(fraction.ljust(3,"0"))


def clean(value):
    value=re.sub(r"<[^>\n]{0,100}>|\{[^}\n]{0,220}\}","",value).replace(r"\N"," ")
    return " ".join(value.split())[:1200]


def parse_captions(raw, extension):
    if len(raw)>MAX_FILE_BYTES:
        raise ValueError("Caption source exceeds the size cap.")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16")
    else:
        if b"\0" in raw:
            raise ValueError("Caption source appears to be binary or lacks a Unicode marker.")
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            if raw.startswith(b"\xef\xbb\xbf"):
                raise
            text = raw.decode("cp1252")
    text=text.replace("\r\n","\n").replace("\r","\n")
    cues=[]
    if extension in (".srt",".vtt"):
        for block in re.split(r"\n\s*\n",text):
            match=TIMING.search(block)
            if match is None:
                continue
            body=clean(block[match.end():])
            if body:
                cues.append((milliseconds(match[1]),milliseconds(match[2]),body))
    elif extension in (".ass",".ssa"):
        header=None
        for line in text.splitlines():
            if line.startswith("Format:") and all(w in line.casefold() for w in ("start","end","text")):
                header=[p.strip().casefold() for p in line.split(":",1)[1].split(",")]
            elif line.startswith("Dialogue:") and header and header[-1]=="text":
                values=line.split(":",1)[1].strip().split(",",len(header)-1)
                if len(values)!=len(header):
                    continue
                field=dict(zip(header,values))
                body=clean(field["text"])
                if body:
                    cues.append((milliseconds(field["start"].strip()),milliseconds(field["end"].strip()),body))
    else:
        raise ValueError("Unsupported timestamped subtitle format.")
    if len(cues)>MAX_CUES:
        raise ValueError("Caption source exceeds the cue cap.")
    return [(a,b,text) for a,b,text in cues if 0<=a<b<=86_400_000]


class SubtitleIndex:
    def __init__(self,path=None):
        self.path=private_path("catalog","transcripts.sqlite3") if path is None else path
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with closing(self.connect()) as db,db:
            db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS sources(id INTEGER PRIMARY KEY, video INTEGER NOT NULL,
              caption TEXT NOT NULL, mtime INTEGER NOT NULL, size INTEGER NOT NULL, UNIQUE(video,caption));
            CREATE TABLE IF NOT EXISTS cues(id INTEGER PRIMARY KEY, source INTEGER NOT NULL REFERENCES
              sources(id) ON DELETE CASCADE, begin_ms INTEGER NOT NULL, end_ms INTEGER NOT NULL,text TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS cues_source ON cues(source);
            CREATE VIRTUAL TABLE IF NOT EXISTS cue_search USING fts5(text, tokenize='unicode61');
            CREATE TRIGGER IF NOT EXISTS add_cue AFTER INSERT ON cues
              BEGIN INSERT INTO cue_search(rowid,text) VALUES(new.id,new.text); END;
            CREATE TRIGGER IF NOT EXISTS remove_cue AFTER DELETE ON cues
              BEGIN DELETE FROM cue_search WHERE rowid=old.id; END;
            """)

    def connect(self):
        db=sqlite3.connect(self.path,timeout=12)
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def index_source(self, video, caption, path):
        info=path.stat()
        with closing(self.connect()) as db:
            row=db.execute("SELECT * FROM sources WHERE video=? AND caption=?",(video,caption)).fetchone()
            if row and (row["mtime"],row["size"])==(info.st_mtime_ns,info.st_size):
                return None
        with path.open("rb") as stream:
            raw=stream.read(MAX_FILE_BYTES+1)
        cues=parse_captions(raw,path.suffix.lower())
        verify=path.stat()
        if (verify.st_size,verify.st_mtime_ns)!=(info.st_size,info.st_mtime_ns):
            raise ValueError("Caption source changed while reading.")
        with closing(self.connect()) as db,db:
            uid=db.execute("""INSERT INTO sources(video,caption,mtime,size) VALUES(?,?,?,?)
                              ON CONFLICT(video,caption) DO UPDATE SET mtime=excluded.mtime,size=excluded.size
                              RETURNING id""",(video,caption,info.st_mtime_ns,info.st_size)).fetchone()[0]
            db.execute("DELETE FROM cues WHERE source=?",(uid,))
            db.executemany("INSERT INTO cues(source,begin_ms,end_ms,text) VALUES(?,?,?,?)",
                           ((uid,a,b,text) for a,b,text in cues))
        return len(cues)

    def index_connected(self,catalog,limit=200,stop=None):
        if type(limit) is not int or not 1<=limit<=200:
            raise ValueError("Use a bounded caption scan.")
        volumes={v["id"]:v for v in catalog.volume_status() if v["connected"]}
        if not volumes:
            return {"sources":0,"cues":0,"unchanged":0,"errors":0}
        total={"sources":0,"cues":0,"unchanged":0,"errors":0}
        with catalog.connect() as db:
            placeholders=",".join("?" for _ in volumes)
            rows=db.execute(f"""SELECT id,relative,metadata FROM files
                 WHERE volume IN ({placeholders}) AND kind='video' AND missing=0
                 AND COALESCE(json_extract(metadata,'$.fragment_candidate'),0)=0
                 AND json_type(metadata,'$.sidecars.subtitle')='array' ORDER BY id""",tuple(volumes))
            for row in rows:
                if stop and stop():
                    break
                meta=json.loads(row["metadata"])
                try:
                    video=catalog.playback_path(row["id"])
                except (ValueError,OSError):
                    total["errors"]+=1
                    continue
                for name in meta["sidecars"]["subtitle"]:
                    if total["sources"]+total["errors"]>=limit or (stop and stop()):
                        return total
                    if not isinstance(name,str) or PurePosixPath(name).name!=name:
                        total["errors"]+=1
                        continue
                    try:
                        caption=ensure_local_path(video.parent,name)
                        count=self.index_source(row["id"],name,caption)
                    except (OSError,ValueError):
                        total["errors"]+=1
                    else:
                        if count is None:
                            total["unchanged"]+=1
                        else:
                            total["sources"]+=1
                            total["cues"]+=count
        return total

    def search(self,catalog,query,limit=6, educational=False):
        scope, separator, scoped_query = query.partition(":")
        entire = separator and scope.casefold().strip() in {"entire library", "all library", "find subtitles for entire library"}
        if entire:
            query, educational = scoped_query.strip(), False
        terms=[w for w in words(query) if w not in {
            "find","search","transcripts","transcript","subtitles","subtitle","video","footage","where","the",
            "is","of","a","an","in","it","mentions","about","for","what","does","say","part","explains","presenter","and","please"}]
        if not terms:
            return []
        if entertainment(query):
            return self._find_show(catalog, query, limit)
        phrases = () if entire else educational_terms(" ".join(terms))
        if educational and not phrases:
            phrases = (" ".join(terms),) if len(terms) >= 2 else ()
            if not phrases:
                return []
        pattern=" OR ".join('"'+w+'"' for w in (phrases or terms[:10]))
        with closing(self.connect()) as db:
            matches=db.execute("""SELECT s.video,s.caption,c.begin_ms,c.end_ms,c.text FROM cue_search
              JOIN cues c ON c.id=cue_search.rowid JOIN sources s ON s.id=c.source
              WHERE cue_search MATCH ? ORDER BY bm25(cue_search),c.id LIMIT ?""",(pattern,limit*8)).fetchall()
        first, additional, seen = [], [], set()
        for item in matches:
            (additional if item["video"] in seen else first).append(item)
            seen.add(item["video"])
        return self._enrich(catalog, first + additional, limit, phrases)

    def _find_show(self, catalog, query, limit):
        title = next((name for name in ("game of thrones", "breaking bad", "dexter")
                      if contains_phrase(query,(name,))), normalize(query))
        with catalog.connect() as db:
            records = [r[0] for r in db.execute("""SELECT id FROM files WHERE kind='video' AND missing=0
                AND instr(lower(json_extract(metadata,'$.title')),?)>0 ORDER BY id LIMIT 20""",(title,))]
        matches = []
        with closing(self.connect()) as db:
            for record in records:
                cue = db.execute("""SELECT s.video,s.caption,c.begin_ms,c.end_ms,c.text FROM sources s
                    JOIN cues c ON c.source=s.id WHERE s.video=? ORDER BY c.begin_ms LIMIT 1""",(record,)).fetchone()
                if cue:
                    matches.append(cue)
        return self._enrich(catalog,matches,limit)

    def _enrich(self,catalog,matches,limit,phrases=()):
        result=[]
        with catalog.connect() as db:
            for item in matches:
                video=db.execute("""SELECT f.relative,f.metadata,v.name,v.label,v.id FROM files f JOIN volumes v ON v.id=f.volume
                     WHERE f.id=? AND f.kind='video' AND f.missing=0""",(item["video"],)).fetchone()
                if video:
                    meta=json.loads(video["metadata"])
                    if phrases and (entertainment(meta["title"]+" "+video["relative"]) or
                                    "Entertainment" in (saved_categories(item["video"]) or ([],))[0] or
                                    not contains_phrase(meta["title"],phrases) or
                                    not contains_phrase(item["text"],phrases)):
                        continue
                    result.append(dict(item)|{"title":meta["title"],"drive":friendly_drive(dict(video)),"path":video["relative"]})
                    if len(result) == limit:
                        break
        return result

    def tool(self,catalog,educational=False):
        def run(query,limit=6):
            return {"hits":self.search(catalog,query,limit,educational=educational)}
        return ValidatedTool("search_video_subtitles","Find timestamped evidence in locally indexed subtitle text.",
            object_schema({"query":{"type":"string","minLength":1,"maxLength":240},
                           "limit":integer(15)},["query"]),run,object_schema({"hits":array(object_schema({
                "video":integer(2**63-1),"caption":TEXT,"begin_ms":{"type":"integer","minimum":0,"maximum":86_400_000},
                "end_ms":integer(86_400_000),"text":TEXT,"title":TEXT,"drive":TEXT,"path":TEXT}),15)}))
