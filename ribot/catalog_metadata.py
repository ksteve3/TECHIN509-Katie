"""Bounded reading of known video sidecars; media bytes stay untouched."""

import json
import re
from pathlib import PurePosixPath
from urllib.parse import urlsplit

VIDEO = frozenset(".mp4 .mkv .webm .mov .avi .m4v .mpg .mpeg .wmv".split())
DOCUMENT = frozenset(".pdf .epub .md .txt .doc .docx .ppt .pptx .xls .xlsx .html .rtf .odt".split())
CAPTIONS = frozenset((".srt", ".vtt", ".ass", ".ssa", ".ttml"))
IMAGES = frozenset((".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".avif", ".heic"))
AUDIO = frozenset((".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus"))
SIDECAR_LIMIT = 512 * 1024


def file_kind(name):
    low = name.casefold()
    suffix = PurePosixPath(low).suffix
    if low.endswith((".info.json", ".description")):
        return "sidecar"
    if suffix in VIDEO:
        return "video"
    if suffix in CAPTIONS:
        return "subtitle"
    if suffix == ".zim":
        return "zim"
    if suffix in DOCUMENT:
        return "document"
    if suffix in IMAGES:
        return "image"
    if suffix in AUDIO:
        return "audio"
    return "other"


def read_text(path, limit=SIDECAR_LIMIT):
    try:
        with path.open("rb") as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            return ""
        for encoding in ("utf-8-sig", "utf-16"):
            try:
                return raw.decode(encoding)
            except UnicodeError:
                continue
    except OSError:
        pass
    return ""


def safe_text(value, limit):
    if not isinstance(value, str):
        return ""
    return " ".join(value.replace("\0", "").split())[:limit]


YOUTUBE_FILENAME = re.compile(
    r"^(?P<title>.+?)\s+\[(?P<id>[A-Za-z0-9_-]{11})\](?P<suffix>(?:\.[^.]*)*)$")
FRAGMENT = re.compile(r"(?:^|\.)(?:f\d+(?:-\d+)?|temp|part)(?:\.|$)", re.I)


def filename_provenance(stem):
    match = YOUTUBE_FILENAME.fullmatch(stem)
    if not match:
        return {"filename_youtube_id": "", "fragment_candidate": False, "filename_title": stem}
    return {"filename_youtube_id": match["id"], "fragment_candidate": bool(FRAGMENT.search(match["suffix"])),
            "filename_title": match["title"].strip()}


def video_metadata(path, related):
    data, description = {}, ""
    if "info" in related:
        try:
            parsed = json.loads(read_text(path.parent / related["info"][0]))
            data = parsed if isinstance(parsed, dict) else {}
        except (ValueError, RecursionError):
            pass
    if "description" in related:
        description = read_text(path.parent / related["description"][0])
    url = safe_text(data.get("webpage_url") or data.get("original_url"), 512)
    try:
        link = urlsplit(url)
        youtube = link.scheme in ("https", "http") and link.hostname in (
            "youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be")
    except ValueError:
        youtube = False
    video_id = safe_text(data.get("id"), 20)
    if not youtube and str(data.get("extractor_key", "")).casefold() != "youtube":
        video_id = ""
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        video_id = ""
    duration = data.get("duration")
    provenance = filename_provenance(path.stem)
    return {
        "title": safe_text(data.get("title"), 400) or provenance["filename_title"][:400],
        "filename_youtube_id": provenance["filename_youtube_id"],
        "fragment_candidate": provenance["fragment_candidate"],
        "title_source": "metadata" if safe_text(data.get("title"), 400) else "filename",
        "channel": safe_text(data.get("channel") or data.get("uploader"), 200),
        "description": safe_text(data.get("description") or description, 5000),
        "duration": duration if type(duration) in (int, float) and 0 < duration <= 604800 else None,
        "youtube_id": video_id, "original_url": url if youtube else "",
        "tags": [safe_text(tag, 100) for tag in data.get("tags", [])[:35] if isinstance(tag, str)]
                if isinstance(data.get("tags"), list) else [],
        "sidecars": related,
    }


def associations(name, names):
    stem = name.removesuffix(PurePosixPath(name).suffix)
    key = stem.casefold()
    output = {}
    for related in names:
        low = related.casefold()
        suffix = PurePosixPath(low).suffix
        tail = low[len(key):] if low.startswith(key) else ""
        group = None
        if tail in (".info.json", ".description"):
            group = "info" if tail == ".info.json" else "description"
        elif tail.startswith(".") and suffix in CAPTIONS and tail.count(".") <= 3:
            group = "subtitle"
        elif tail in (".transcript.txt", ".transcript", ".captions.txt"):
            group = "transcript"
        elif tail in IMAGES:
            group = "thumbnail"
        if group and len(output.setdefault(group, [])) < 16:
            output[group].append(related)
    return output
