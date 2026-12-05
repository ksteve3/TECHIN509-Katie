"""Fetch bounded, captioned raster images from the supporting local ZIM article."""

import io
import posixpath
import re
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.parse import quote, unquote, urlsplit

from PIL import Image, ImageOps, UnidentifiedImageError

from .zim_search import article_path, local_get

MAX_IMAGE_BYTES = 2_000_000
MAX_PIXELS = 4_000_000
RASTER = ("JPEG", "PNG", "WEBP", "GIF")


def contained_asset(article, reference):
    if not isinstance(reference, str) or not reference or len(reference) > 768 or re.search(r"[\x00-\x1f\x7f]",reference):
        raise ValueError("Invalid asset reference.")
    link = urlsplit(reference)
    if link.scheme or link.netloc or link.query or link.fragment:
        raise ValueError("Only same-archive asset references are allowed.")
    decoded = unquote(link.path, errors="strict")
    if not decoded or decoded.startswith("/") or re.search(r"[:\\%?#\x00-\x1f\x7f]", decoded):
        raise ValueError("Unsafe asset path.")
    return article_path(posixpath.normpath(posixpath.join(posixpath.dirname(article_path(article)), decoded)))


def srcset(value):
    variants = []
    for item in (value or "")[:4096].split(",")[:16]:
        fields = item.split()
        if len(fields) == 2 and re.fullmatch(r"(?:\d{1,5}w|\d(?:\.\d{1,2})?x)", fields[1]):
            variants.append((float(fields[1][:-1]), fields[0]))
    return variants


def same_image_name(primary, candidate):
    def name(ref):
        return re.sub(r"^\d{1,5}px-", "", unquote(ref.rsplit("/", 1)[-1])).casefold()
    return name(primary) == name(candidate) and bool(re.search(r"\.(?:png|jpe?g|gif|webp)$", name(candidate)))


def declared_dimensions(attrs):
    values = [attrs.get(key) or "" for key in ("data-file-width", "data-file-height")]
    return values if all(re.fullmatch(r"[1-9]\d{0,5}", value) for value in values) else None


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
        self.section = "Overview"
        self.heading_tag = None
        self.heading = []
        self.picture = None
        self.anchor = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("h2", "h3", "h4"):
            self.heading_tag = tag
            self.heading = []
        elif tag == "figure":
            self.figure = {"images": [], "caption": [], "label": attrs.get("id") or ""}
        elif tag == "figcaption" and self.figure is not None:
            self.in_caption = True
            self.caption_tag = tag
        elif tag == "div" and "thumbcaption" in (attrs.get("class") or "").split() and self.images:
            self.in_caption = True
            self.caption_tag = tag
            self.figure = {"images": [self.images.pop()], "caption": []}
        elif tag == "picture":
            self.picture = []
        elif tag == "source" and self.picture is not None and not attrs.get("media"):
            self.picture.extend(srcset(attrs.get("srcset")))
        elif tag == "a":
            self.anchor = attrs.get("href") or ""
        elif tag == "img":
            primary = attrs.get("src")
            variants = srcset(attrs.get("srcset")) + srcset(attrs.get("data-srcset")) + (self.picture or [])
            for candidate in (attrs.get("data-original"), attrs.get("data-src")):
                if candidate:
                    variants.append((100_000, candidate))
            if self.anchor and primary and same_image_name(primary, self.anchor):
                variants.append((100_000, self.anchor))
            candidates = list(dict.fromkeys(ref for _, ref in sorted(variants, reverse=True)))[:3]
            row = {"reference": primary or (candidates[0] if candidates else None), "caption": attrs.get("alt") or "",
                   "credit": attrs.get("data-credit") or "",
                   "license": attrs.get("data-license") or "", "section": self.section,
                   "label": attrs.get("id") or (self.figure or {}).get("label", ""),
                   "alt": attrs.get("alt") or "", "variants": candidates,
                   "source_dimensions": declared_dimensions(attrs)}
            if self.figure is None:
                self.images.append(row)
            else:
                self.figure["images"].append(row)

    def handle_data(self, data):
        if self.heading_tag:
            self.heading.append(data)
        if self.in_caption and self.figure is not None:
            self.figure["caption"].append(data)

    def handle_endtag(self, tag):
        if tag == "picture":
            self.picture = None
        if tag == "a":
            self.anchor = ""
        if tag == self.heading_tag:
            self.section = " ".join("".join(self.heading).split())[:120] or "Overview"
            self.heading_tag = None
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


def best_archived_image(port, base, article, item, deadline, *, fetch):
    """Rank bounded, same-archive variants by decoded size."""
    best = None
    aspect = None
    checked = set()
    for reference in [item.get("reference"), *item.get("variants", [])]:
        try:
            path = contained_asset(article, reference)
            if path in checked:
                continue
            checked.add(path)
            raw = fetch(port, base + quote(path, safe="/"), MAX_IMAGE_BYTES + 1, deadline)
            if not 0 < len(raw) <= MAX_IMAGE_BYTES:
                continue
            with Image.open(io.BytesIO(raw), formats=RASTER) as image:
                width, height = image.size
                area = width * height
                if not 1 <= area <= MAX_PIXELS or (aspect is not None and abs((width/height)/aspect-1) > .08):
                    continue
                if best is None or area > best[0]:
                    png, image_format = raster(raw, full_resolution=True)
                    best = area, dict(png=png, raw=raw, format=image_format, dimensions=[width, height],
                                      asset=path, animated=getattr(image, "n_frames", 1) > 1)
                    if aspect is None:
                        aspect = width/height
        except (OSError, ValueError, KeyError, HTTPException, Image.DecompressionBombError):
            continue
    if best is None:
        raise ValueError("No supported archived image variant.")
    return best[1] | {"source_dimensions": item.get("source_dimensions")}


def raster(raw, *, full_resolution=False):
    if not 0 < len(raw) <= MAX_IMAGE_BYTES:
        raise ValueError("Image exceeds the size limit.")
    try:
        with Image.open(io.BytesIO(raw), formats=RASTER) as source:
            if not 1 <= source.width * source.height <= MAX_PIXELS:
                raise ValueError("Image exceeds the decoded pixel limit.")
            fmt = source.format
            oriented = ImageOps.exif_transpose(source)
            if full_resolution:
                result = io.BytesIO()
                oriented.convert("RGBA").save(result, "PNG")
                if result.tell() <= MAX_IMAGE_BYTES:
                    return result.getvalue(), fmt
            oriented.thumbnail((900, 650))
            result = io.BytesIO()
            oriented.convert("RGBA").save(result, "PNG")
    except (Image.DecompressionBombError, OSError, UnidentifiedImageError) as error:
        raise ValueError("Unsupported raster image.") from error
    if result.tell() > MAX_IMAGE_BYTES:
        raise ValueError("Preview exceeds the size limit.")
    return result.getvalue(), fmt


def supporting_visual(port, book, hit, deadline, *, caption_filter=None):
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
        if caption_filter is not None and not caption_filter(item["caption"]):
            continue
        try:
            result = best_archived_image(port, base, article, item, deadline, fetch=local_get)
        except (ValueError, OSError):
            continue
        return result | {"caption": item["caption"][:500],
                "credit": item["credit"][:300], "license": item["license"][:200],
                "archive": hit["archive"], "article": hit["article"], "path": article}
    return None
