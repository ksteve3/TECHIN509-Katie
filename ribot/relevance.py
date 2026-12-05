"""Conservative routing for educational discovery and source presentation."""

import re

ENTERTAINMENT = re.compile(r"\b(?:game of thrones|breaking bad|dexter)\b|\bs\d{1,2}e\d{1,3}\b", re.I)
TOPICS = {
    "solar cells": ("solar cells", "solar cell", "solar panels", "photovoltaic", "off grid solar"),
    "solar energy": ("solar energy", "solar panels", "solar power", "photovoltaic", "off grid solar"),
    "micro hydro power": ("micro hydro", "microhydro", "hydroelectric", "hydropower"),
}
CLAIM = re.compile(r"\b(?:free energy|perpetual motion|overunity|over unity|zero point energy)\b", re.I)


def normalize(value):
    return " ".join(re.findall(r"[^\W_]+", value.casefold()))


def contains_phrase(text, phrases):
    space = f" {normalize(text)} "
    return any(f" {phrase} " in space for phrase in phrases)


def entertainment(value):
    return bool(ENTERTAINMENT.search(normalize(value)))


def educational_terms(query):
    return TOPICS.get(normalize(query), ())


def educational_video(hit, topic):
    phrases = educational_terms(topic) or (normalize(topic),)
    title = hit["title"]
    normalized = normalize(title)
    if not phrases[0] or entertainment(title) or CLAIM.search(normalized) or not contains_phrase(title, phrases):
        return False
    if normalize(topic) == "solar cells":
        explicit = contains_phrase(title,("solar cells","solar cell","photovoltaic"))
        explanatory = contains_phrase(title,("how solar panels work","inverter","power conversion","electricity"))
        return explicit or explanatory
    return True


def friendly_drive(volume):
    name = volume["name"]
    if name != "External knowledge drive":
        return name
    if volume.get("label") and volume["label"] != name:
        return volume["label"]
    # The suffix derives from the enrolled volume identity, never its mount letter.
    import hashlib
    return "Knowledge drive " + hashlib.sha256(volume["id"].encode()).hexdigest()[:6].upper()


PUBLISHERS = {"cdc":"CDC", "doe":"U.S. Department of Energy", "fema":"FEMA",
              "foodsafety":"FoodSafety.gov", "gatech":"Georgia Tech"}


def friendly_citation(hit):
    filename = hit["source_filename"]
    prefix = filename.split("_",1)[0]
    section = hit.get("text", "").split("\n\n",1)[0].strip().lstrip("# ")
    if not section or len(section)>95:
        section = filename.removesuffix(".md").replace("_", " ")
    return f'{PUBLISHERS.get(prefix,"Curated reference")} · {section}'


def friendly_answer(text, details):
    for hit in details.get("evidence", []):
        if "source_filename" not in hit or "chunk_id" not in hit:
            continue
        label = friendly_citation(hit)
        text = text.replace(f'[source: {hit["source_filename"]} | {hit["chunk_id"]}]',f'[{label}]')
        text = text.replace(f'[U.S. Department of Energy · {hit["chunk_id"]}]',f'[{label}]')
    return text
