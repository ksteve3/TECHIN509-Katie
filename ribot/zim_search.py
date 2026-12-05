"""Bounded on-demand Kiwix search. Only plain text crosses the archive boundary."""

import os
import re
import socket
import subprocess
import time
import xml.etree.ElementTree as ET
from collections import OrderedDict
from contextlib import contextmanager
from html.parser import HTMLParser
from http.client import HTTPConnection, HTTPException
from threading import Lock
from urllib.parse import quote, unquote, urlencode, urlsplit

from .excerpts import excerpt, sentences
from .kiwix_job import bounded_job
from .query_interpretation import terms
from .tool_registry import TEXT, ValidatedTool, array, object_schema

HIT = object_schema({key: TEXT for key in (
    "uuid", "archive", "article", "path", "passage", "date")})
FAILURES = (ValueError, KeyError, OSError, HTTPException, ET.ParseError)
QUERY = {"type": "string", "minLength": 1, "maxLength": 140}
_SECTION_CACHE = OrderedDict()
_SECTION_LOCK = Lock()


def seconds_left(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    return remaining


def local_get(port, path, limit, deadline):
    connection = HTTPConnection("127.0.0.1", port, timeout=min(5, seconds_left(deadline)))
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Local article unavailable.")
        body = bytearray()
        while len(body) <= limit:
            seconds_left(deadline)
            chunk = response.read1(min(16384, limit + 1 - len(body)))
            if not chunk:
                break
            body.extend(chunk)
        return bytes(body[:limit])
    finally:
        connection.close()


@contextmanager
def server(program, paths, deadline):
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    child = subprocess.Popen([str(program), "--address=127.0.0.1", f"--port={port}",
                              "--blockexternal", "--threads=2", "--searchLimit=2",
                              f"--attachToProcess={os.getpid()}", *map(str, paths)],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        with bounded_job(child):
            startup = min(deadline, time.monotonic() + 8)
            while child.poll() is None:
                seconds_left(startup)
                try:
                    body = local_get(port, "/search/searchdescription.xml", 8192, startup)
                    if b"OpenSearchDescription" in body and child.poll() is None:
                        yield_port = port
                        break
                except FAILURES:
                    pass
                time.sleep(.08)
            else:
                raise ValueError("Kiwix did not start.")
            yield yield_port
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=2)


class Paragraphs(HTMLParser):
    paragraph_limit = 2200
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = []
        self.current = None
        self.paragraphs = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "nav", "aside", "table", "form", "svg", "noscript"):
            self.skip.append(tag)
        if tag == "p" and not self.skip:
            self.current = []

    def handle_endtag(self, tag):
        if self.skip:
            if self.skip[-1] == tag:
                self.skip.pop()
            return
        if tag == "p" and self.current is not None:
            content = " ".join("".join(self.current).split())
            if len(content) >= 40:
                if bounded := excerpt(content, self.paragraph_limit):
                    self.paragraphs.append(bounded)
            self.current = None

    def handle_data(self, data):
        if self.current is not None and not self.skip:
            self.current.append(data)


class SectionParagraphs(Paragraphs):
    paragraph_limit = 12000
    def __init__(self):
        super().__init__()
        self.section = "Overview"
        self.heading = None
        self.sections = []

    def handle_starttag(self,tag,attrs):
        super().handle_starttag(tag,attrs)
        if tag in ("h2","h3","h4") and not self.skip:
            self.heading=[]

    def handle_data(self,data):
        super().handle_data(data)
        if self.heading is not None and not self.skip:
            self.heading.append(data)

    def handle_endtag(self,tag):
        before=len(self.paragraphs)
        super().handle_endtag(tag)
        if tag in ("h2","h3","h4") and self.heading is not None:
            self.section=" ".join("".join(self.heading).split())[:120] or "Overview"
            self.heading=None
        if len(self.paragraphs)>before and len(self.sections)<120:
            self.sections.append((self.section,self.paragraphs[-1]))


def article_path(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 512:
        raise ValueError("Invalid article path.")
    if (any(p in ("", ".", "..") for p in value.split("/")) or
            re.search(r"[%\\?#\x00-\x1f\x7f]", value) or value.startswith("//")):
        raise ValueError("Invalid article path.")
    return value


def paragraphs(port, book, path, deadline):
    endpoint = "/raw/" + quote(book, safe="") + "/content/" + quote(article_path(path), safe="/")
    parser = Paragraphs()
    parser.feed(local_get(port, endpoint, 320_000, deadline).decode("utf-8", "replace"))
    return parser.paragraphs


def archive_excerpt(passage, archive, title, limit=650):
    damaged = "Solar energy's uses are limited by human ingenuity, and the finite resourced to build the sys."
    if archive == "Appropedia" and title == "Solar energy" and damaged in passage:
        # The source archive itself ends this sentence mid-word.
        passage = " ".join(s for s in sentences(passage) if s != damaged) + " …"
    return excerpt(passage, limit)


def search_book(port, book, row, query, deadline, additional=False, flexible=False, allow_passage_match=False,
                passage_filter=None):
    params = urlencode({"books.name": book, "pattern": query, "pageLength": 3, "format": "xml"})
    raw = local_get(port, "/search?" + params, 64000, deadline)
    if re.search(br"<!\s*(?:DOCTYPE|ENTITY)", raw, re.I):
        raise ValueError("Unexpected search response.")
    root = ET.fromstring(raw)
    if root.tag.lower().split("}")[-1] != "rss":
        raise ValueError("Invalid Kiwix search response.")
    phrase = " ".join(re.findall(r"\w+", query.casefold()))
    target = terms(query)
    items = root.findall(".//item")[:3]
    items.sort(key=lambda item: item.findtext("title", "").casefold() != query.casefold())
    earlier = None
    for item in items:
        link = urlsplit(item.findtext("link", ""))
        prefix = "/content/" + book + "/"
        decoded = unquote(link.path)
        if link.scheme or link.netloc or not decoded.startswith(prefix):
            continue
        try:
            path = article_path(decoded[len(prefix):])
        except ValueError:
            continue
        title = item.findtext("title", "")[:200].strip()
        if not title:
            continue
        try:
            passages = paragraphs(port, book, path, deadline)
        except (ValueError, HTTPException):
            continue
        excerpts = []
        title_phrase = " ".join(re.findall(r"\w+", title.casefold()))
        matching_title = f" {phrase} " in f" {title_phrase} " or (flexible and len(target)>1 and target<=terms(title))
        for passage in passages:
            letters = [letter for letter in passage if letter.isalpha()]
            if row.get("language") in ("eng", "en") and letters and sum(
                    letter.isascii() for letter in letters) < .8 * len(letters):
                continue
            clipped = archive_excerpt(passage, row.get("title"), title)
            normalized = " ".join(re.findall(r"\w+", clipped.casefold()))
            first_sentence = re.split(r"[.!?](?=\s|$)", clipped, maxsplit=1)[0]
            lead = " ".join(re.findall(r"\w+", first_sentence.casefold()))
            body_match = f" {phrase} " in f" {normalized} " or (flexible and len(target)>1 and target<=terms(clipped))
            lead_match = f" {phrase} " in f" {lead} " or (flexible and len(target)>1 and target<=terms(first_sentence))
            if len(clipped) >= 45 and body_match and (matching_title or lead_match or allow_passage_match):
                excerpts.append(clipped)
                if len(excerpts) == (4 if additional and earlier is None else 2):
                    break
        if excerpts:
            hit = {"uuid": row["uuid"], "archive": (row.get("title") or book)[:200],
                   "article": title, "path": path, "passage": "\n\n".join(excerpts[:2]),
                   "date": str(row.get("publication_date") or "Unknown")}
            if passage_filter is not None and not passage_filter(hit["passage"]):
                continue
            if not additional or earlier is not None:
                return hit
            if len(excerpts)>2:
                return hit | {"passage":"\n\n".join(excerpts[2:])}
            earlier = hit
    return earlier


class ArchiveSearch:
    def __init__(self, catalog, enabled, topic_routing=False):
        self.catalog = catalog
        self.enabled = enabled
        self.topic_routing = topic_routing

    def select(self, query):
        if not self.topic_routing:
            return self.enabled
        topics = (
            (r"hydraulic|pump|mechanical", (r"engineer", r"appropedia")),
            (r"solar|renewable|photovoltaic|thermal|stove", (r"energy", r"appropedia")),
            (r"permaculture|aquaponic", (r"wikibooks|agricultur", r"appropedia|garden")),
            (r"soil|garden|compost|mulch", (r"garden|agricultur", r"appropedia")),
        )
        profiles = next((profiles for words, profiles in topics if re.search(words, query, re.I)), ())
        if not profiles:
            return self.enabled

        def rank(row):
            metadata = " ".join(str(row.get(key) or "") for key in ("title", "category", "filename"))
            return next((rank for rank, pattern in enumerate(profiles)
                         if re.search(pattern, metadata, re.I)), len(profiles))

        return sorted(self.enabled, key=rank)

    def available(self, rows=None):
        paths = {}
        warnings = []
        for row in self.enabled if rows is None else rows:
            try:
                paths[row["uuid"]] = self.catalog.archive(row)
            except FAILURES:
                warnings.append((row.get("title") or row["filename"]) + " unavailable or changed")
        return paths, warnings

    def search(self, query, additional=False, *, budget=18, flexible=False, allow_passage_match=False,
               passage_filter=None):
        selected = self.select(query)
        paths, warnings = self.available(selected)
        paths = dict(list(paths.items())[:2])
        warnings = warnings[:3]
        result = {"hits": [], "verified": [], "warnings": warnings}
        exe = self.catalog.executable() if paths else None
        if not exe:
            warnings.append("No available approved archive or trusted Kiwix service.")
            return result
        deadline = time.monotonic() + min(budget,18)
        try:
            with server(exe, paths.values(), deadline) as port:
                for row in selected:
                    uid = row["uuid"]
                    if uid not in paths:
                        continue
                    try:
                        mode = {"allow_passage_match":True} if allow_passage_match else {}
                        if passage_filter is not None:
                            mode["passage_filter"] = passage_filter
                        hit = (search_book(port,paths[uid].stem,row,query,deadline,additional=additional,flexible=flexible,**mode)
                               if additional or flexible or mode else
                               search_book(port,paths[uid].stem,row,query,deadline))
                        if hit:
                            result["hits"].append(hit)
                            result["verified"].append(uid)
                    except FAILURES:
                        warnings.append((row.get("title") or "Archive") + " search unavailable")
        except FAILURES:
            warnings.append("The local archive service could not complete.")
        return result

    def read_article(self, uid, path):
        row = next((r for r in self.enabled if r["uuid"] == uid), None)
        if row is None:
            raise ValueError("Archive is disabled.")
        path = article_path(path)
        archive = self.catalog.archive(row)
        exe = self.catalog.executable()
        if not exe:
            raise ValueError("Kiwix unavailable.")
        deadline = time.monotonic() + 12
        with server(exe, [archive], deadline) as port:
            return excerpt("\n\n".join(paragraphs(port, archive.stem, path, deadline)), 12000)

    def read_sections(self,uid,path,*,budget=10):
        row=next((r for r in self.enabled if r["uuid"]==uid),None)
        if row is None:
            raise ValueError("Archive is disabled.")
        path=article_path(path)
        archive=self.catalog.archive(row)
        stat = archive.stat()
        key = (uid, archive, stat.st_size, stat.st_mtime_ns, path)
        with _SECTION_LOCK:
            if key in _SECTION_CACHE:
                _SECTION_CACHE.move_to_end(key)
                return list(_SECTION_CACHE[key])
        exe=self.catalog.executable()
        if not exe:
            raise ValueError("Kiwix unavailable.")
        deadline=time.monotonic()+min(budget,10)
        with server(exe,[archive],deadline) as port:
            where="/raw/"+quote(archive.stem,safe="")+"/content/"+quote(path,safe="/")
            parser=SectionParagraphs()
            parser.feed(local_get(port,where,320_000,deadline).decode("utf-8","replace"))
        with _SECTION_LOCK:
            _SECTION_CACHE[key] = tuple(parser.sections)
            _SECTION_CACHE.move_to_end(key)
            while len(_SECTION_CACHE) > 24:
                _SECTION_CACHE.popitem(last=False)
        return parser.sections

    def visual(self, hit, *, caption_filter=None):
        from .visuals import supporting_visual

        row = next((r for r in self.enabled if r["uuid"] == hit["uuid"]), None)
        if row is None:
            return None
        try:
            path = self.catalog.archive(row)
            program = self.catalog.executable()
            if program is None:
                return None
            deadline = time.monotonic() + 12
            with server(program, [path], deadline) as port:
                if caption_filter is None:
                    return supporting_visual(port,path.stem,hit,deadline)
                return supporting_visual(port,path.stem,hit,deadline,caption_filter=caption_filter)
        except FAILURES:
            return None

    def referenced_figures(self,hit,requested,deadline):
        from .source_figures import resolve_article

        row=next((item for item in self.enabled if item["uuid"]==hit.get("uuid")),None)
        if row is None or deadline<=time.monotonic():
            return {}
        try:
            path=self.catalog.archive(row)
            program=self.catalog.executable()
            if program is None:
                return {}
            with server(program,[path],deadline) as port:
                return resolve_article(port,path.stem,hit["path"],requested,deadline)
        except FAILURES:
            return {}

    def tool(self):
        return ValidatedTool("search_zim", "Find passages in enabled offline archives.",
                             object_schema({"query": QUERY,"additional":{"type":"boolean"}},["query"]), self.search,
                             object_schema({"hits": array(HIT, 2), "verified": array(TEXT, 2),
                                            "warnings": array(TEXT, 5)}))
