"""Fetch bounded, captioned raster images from the supporting local ZIM article."""

import io
import posixpath
import re
from html.parser import HTMLParser
from urllib.parse import quote, unquote, urlsplit

from PIL import Image, UnidentifiedImageError

from .zim_search import article_path, local_get

MAX_IMAGE_BYTES = 2_000_000
MAX_PIXELS = 4_000_000
RASTER = ("JPEG", "PNG", "WEBP", "GIF")


def image_path(article, reference):
    if not reference or len(reference) > 768 or re.search(r"[\s\x00-\x1f\\]", reference):
        raise ValueError("Invalid image reference.")
    link = urlsplit(reference)
    if link.scheme or link.netloc or link.query or link.fragment or link.path.startswith("/"):
        raise ValueError("Only relative archive resources are permitted.")
    path = unquote(link.path, errors="strict")
    if any(part == ".." for part in path.split("/")):
        raise ValueError("Parent-relative archive resources are unsupported.")
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(article_path(article)), path))
    return article_path(resolved)


class Figures(HTMLParser):
    """Read figure captions and image metadata without rendering article HTML."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.images = []
        self.figure = None
        self.in_caption = False
        self.caption_tag = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "figure":
            self.figure = {"images": [], "caption": []}
        elif tag == "figcaption" and self.figure is not None:
            self.in_caption = True
            self.caption_tag = tag
        elif tag == "div" and "thumbcaption" in (attrs.get("class") or "").split() and self.images:
            self.in_caption = True
            self.caption_tag = tag
            self.figure = {"images": [self.images.pop()], "caption": []}
        elif tag == "img":
            row = {"reference": attrs.get("src"), "caption": attrs.get("alt") or "",
                   "credit": attrs.get("data-credit") or "",
                   "license": attrs.get("data-license") or ""}
            if self.figure is None:
                self.images.append(row)
            else:
                self.figure["images"].append(row)

    def handle_data(self, data):
        if self.in_caption and self.figure is not None:
            self.figure["caption"].append(data)

    def handle_endtag(self, tag):
        if tag == self.caption_tag:
            self.in_caption = False
            self.caption_tag = None
            if tag == "figcaption":
                return
        elif tag != "figure":
            return
        if self.figure is not None:
            caption = " ".join("".join(self.figure["caption"]).split())[:500]
            for row in self.figure["images"]:
                self.images.append(row | {"caption": caption or row["caption"]})
            self.figure = None
            self.in_caption = False


def raster(raw):
    if not 0 < len(raw) <= MAX_IMAGE_BYTES:
        raise ValueError("Image exceeds the size limit.")
    try:
        with Image.open(io.BytesIO(raw), formats=RASTER) as source:
            if not 1 <= source.width * source.height <= MAX_PIXELS:
                raise ValueError("Image exceeds the decoded pixel limit.")
            fmt = source.format
            source.thumbnail((900, 650))
            result = io.BytesIO()
            source.convert("RGBA").save(result, "PNG")
    except (Image.DecompressionBombError, OSError, UnidentifiedImageError) as error:
        raise ValueError("Unsupported raster image.") from error
    if result.tell() > MAX_IMAGE_BYTES:
        raise ValueError("Preview exceeds the size limit.")
    return result.getvalue(), fmt


def supporting_visual(port, book, hit, deadline):
    article = hit["path"]
    base = "/raw/" + quote(book, safe="") + "/content/"
    parser = Figures()
    parser.feed(local_get(port, base + quote(article_path(article), safe="/"),
                          320_000, deadline).decode("utf-8", "replace"))
    # Require a content word shared between the caption and article title.
    title_words = set(re.findall(r"[a-z]{3,}", hit["article"].casefold()))
    title_words -= {"the", "and", "with", "from", "for"}
    candidates = []
    for item in parser.images:
        words = set(re.findall(r"[a-z]{3,}", item["caption"].casefold()))
        if title_words and all(
                a in words or any(min(len(a), len(b)) >= 6 and (a.startswith(b) or b.startswith(a))
                                  for b in words)
                for a in title_words):
            candidates.append(item)
    for item in candidates[:4]:
        try:
            path = image_path(article, item["reference"])
            raw = local_get(port, base + quote(path, safe="/"), MAX_IMAGE_BYTES + 1, deadline)
            png, original = raster(raw)
        except (ValueError, OSError):
            continue
        return {"png": png, "format": original, "caption": item["caption"][:500],
                "credit": item["credit"][:300], "license": item["license"][:200],
                "archive": hit["archive"], "article": hit["article"], "path": article}
    return None

