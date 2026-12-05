"""Keep lengths bounded at sentence boundaries instead of clipping words."""

import re

BOUNDARY = re.compile(r"[.!?]+[\"'’”)]*(?=\s|$)")
ABBREVIATIONS = re.compile(r"(?:\b(?:Dr|Mr|Mrs|Ms|Prof|Sr|Jr|Fig|Figs|vs|etc)|\b[A-Z]|\b(?:e\.g|i\.e))\.$")


def sentences(text):
    start = 0
    for match in BOUNDARY.finditer(text):
        section = text[start:match.end()].strip()
        if ABBREVIATIONS.search(section):
            continue
        if section:
            yield section
        start = match.end()


def excerpt(text, limit):
    text = text.strip()
    if len(text) <= limit:
        return text
    selected = []
    for sentence in sentences(text):
        candidate = " ".join([*selected, sentence])
        if len(candidate) + 2 > limit:
            break
        selected.append(sentence)
    return " ".join(selected) + " …" if selected else ""


def sentence_windows(text, limit=1050):
    """Yield bounded contiguous windows; retain the last complete sentence as context."""
    if len(text) <= limit:
        if text.strip():
            yield text.strip()
        return
    window = []
    length = 0
    for sentence in sentences(text):
        if len(sentence) > limit:
            if window:
                yield " ".join(window)
            window, length = [], 0
            continue
        if window and length + len(sentence) + 1 > limit:
            yield " ".join(window)
            previous = window[-1]
            window = [previous] if len(previous) + len(sentence) + 1 <= limit else []
            length = len(previous) if window else 0
        length += len(sentence) + bool(window)
        window.append(sentence)
    if window:
        yield " ".join(window)
