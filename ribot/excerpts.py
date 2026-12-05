"""Keep lengths bounded at sentence boundaries instead of clipping words."""

import re

BOUNDARY = re.compile(r"[.!?]+[\"'’”)]*(?=\s|$)")
ABBREVIATIONS = re.compile(r"(?:\b(?:Dr|Mr|Mrs|Ms|Prof|Sr|Jr|vs|etc)|\b[A-Z]|\b(?:e\.g|i\.e))\.$")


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
