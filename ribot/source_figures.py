"""Resolve numbered references to bounded resources in the same approved ZIM article."""

import re
from html.parser import HTMLParser
from urllib.parse import quote

from .visuals import Figures, best_archived_image, contained_asset
from .zim_search import FAILURES, article_path, local_get

KINDS = r"figures?|figs?\.?|diagrams?|photographs?|photos?|illustrations?|charts?|tables?|images?|plates?"
LABEL = re.compile(rf"\b(?P<kind>{KINDS})[\s:_-]*(?P<number>\d{{1,3}}(?:[.-]\d{{1,3}})?)(?P<part>[a-z]|\s*\([a-z]\))?(?![\w])", re.I)
MAX_REFERENCES = 8
MAX_RESOURCES = 8


def references(text, *, starts=False):
    if starts:
        text=text.lstrip()
    for match in LABEL.finditer(text):
        if starts and match.start():
            break
        kind = match["kind"].lower().rstrip(".s")
        kind = {"fig":"figure","photo":"photograph"}.get(kind,kind)
        part = (match["part"] or "").strip(" ()").upper()
        yield (kind,match["number"],part), " ".join(match[0].split())


class CaptionedTables(HTMLParser):
    """Recover small rectangular HTML tables without rendering untrusted markup."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth=0
        self.tables=[]
        self.caption=[]
        self.rows=[]
        self.row=None
        self.cell=None
        self.in_caption=False
        self.unsupported=False
        self.ignored=0

    def handle_starttag(self,tag,attrs):
        if tag in ("style","script") and self.depth:
            self.ignored+=1
        if self.ignored:
            return
        if tag=="table":
            self.depth+=1
            if self.depth==1:
                self.caption=[]
                self.rows=[]
                self.unsupported=False
            else:
                self.unsupported=True
        elif self.depth==1 and tag=="caption":
            self.in_caption=True
        elif self.depth==1 and tag=="tr":
            self.row=[]
        elif self.depth==1 and tag in ("th","td") and self.row is not None:
            self.cell=[]
            if any(k in ("rowspan","colspan") and v!="1" for k,v in attrs):
                self.unsupported=True

    def handle_data(self,data):
        if self.depth==1 and not self.ignored and self.in_caption:
            self.caption.append(data)
        elif self.depth==1 and not self.ignored and self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self,tag):
        if tag in ("style","script") and self.ignored:
            self.ignored-=1
            return
        if self.ignored:
            return
        if self.depth==1:
            if tag in ("td","th") and self.cell is not None and self.row is not None:
                text=" ".join("".join(self.cell).split())
                self.unsupported |= len(text)>100
                self.row.append(text)
                self.cell=None
            elif tag=="tr" and self.row is not None:
                self.rows.append(self.row)
                self.row=None
            elif tag=="caption":
                self.in_caption=False
            elif tag=="table":
                caption=" ".join("".join(self.caption).split())
                if (not self.unsupported and caption and 1<=len(self.rows)<=10 and
                        1<=len(self.rows[0])<=8 and all(len(r)==len(self.rows[0]) for r in self.rows)):
                    self.tables.append(dict(caption=caption,rows=self.rows,section="",type="table"))
        if tag=="table" and self.depth:
            self.depth-=1


def select_originals(html, requested):
    figures=Figures()
    figures.feed(html)
    tables=CaptionedTables()
    tables.feed(html)
    entries=[]
    for item in [*figures.images,*tables.tables]:
        labels={}
        for value in (item["caption"],item.get("alt",""),item.get("label","")):
            for key,label in references(value,starts=True):
                labels.setdefault(key,label)
        for key,label in labels.items():
            if item.get("reference") or item.get("rows"):
                entries.append((key,item|{"label":label}))
    for key,label,section in requested[:MAX_REFERENCES]:
        exact=[item for identity,item in entries if identity==key]
        scoped=[item for item in exact if section and item["section"].casefold()==section.casefold()]
        # A section may label a figure only through its individual panels.
        panels=[item for identity,item in entries if identity[:2]==key[:2] and identity[2] and
                section and item["section"].casefold()==section.casefold()] if not key[2] else []
        choices=scoped or exact or panels
        identities={item.get("reference") or item["caption"] for item in choices}
        if choices is not panels and len(identities)>1:
            choices=[]  # Same number maps to multiple unscoped originals.
        yield key,label,choices[:MAX_RESOURCES]


def resolve_article(port,book,article,requested,deadline):
    root="/raw/"+quote(book,safe="")+"/content/"
    html=local_get(port,root+quote(article_path(article),safe="/"),320_000,deadline).decode("utf-8","replace")
    fetched={}
    completed={}
    for key,label,choices in select_originals(html,requested):
        completed[key]=[]
        for item in choices:
            raw_ref=item.get("reference")
            identity=raw_ref or ("table",item["caption"])
            if identity not in fetched and len(fetched)>=MAX_RESOURCES:
                continue
            if identity not in fetched:
                try:
                    if raw_ref:
                        fetched[identity]=item | best_archived_image(port,root,article,item,deadline,fetch=local_get)
                    else:
                        fetched[identity]=item
                except FAILURES:
                    fetched[identity]=None
            if fetched[identity] is not None and fetched[identity] not in completed[key]:
                completed[key].append(fetched[identity])
    return completed
