"""Render reviewed conversational statements from model-selected supporting facts."""

import re

from .relevance import normalize

# A statement is available only when one intact passage contains its reviewed anchor.
FACTS = (
    ("sunlight", "solar energy means energy from sunlight", "Solar energy is energy we get from sunlight."),
    ("uses", "solar applications includes space heating and cooling through solar architecture",
     "One practical use is using sunlight to help heat buildings."),
    ("cell", "photovoltaic materials convert sunlight into electricity", "A photovoltaic cell turns sunlight into electricity."),
    ("panel", "connected cells form a module or panel", "Connect several cells and you have a solar panel."),
    ("inverter", "turn dc into alternating current ac used by household appliances",
     "Solar modules produce DC electricity. Power conversion equipment turns it into the AC your household appliances use."),
)
CONTRADICTION = re.compile(r"\b(?:cannot|does not|do not|never|is not|false|disputed)\b.{0,55}"
                           r"\b(?:sunlight|electricity|photovoltaic|solar)\b|"
                           r"\b(?:sunlight|electricity|photovoltaic|solar)\b.{0,55}"
                           r"\b(?:cannot|does not|do not|never|is not|false|disputed)\b", re.I)


def compose_grounded(question, evidence, model):
    topic = normalize(question)
    if topic not in {"what is solar energy", "what are solar cells", "what is a solar cell"}:
        return None
    facts = {}
    citations = {}
    for hit in evidence[:4]:
        if hit.get("chunk_id") == "doe_solar_pv.md:0" or hit.get("chunk_id") == "doe_solar_pv.md:1":
            source = f'[U.S. Department of Energy · {hit["chunk_id"]}]'
            text = hit.get("text", "")
        elif hit.get("archive") == "Appropedia" and hit.get("article") == "Solar energy":
            source = "[Appropedia · Solar energy]"
            text = hit.get("passage", "")
        else:
            text = hit.get("text") or hit.get("passage", "")
            if CONTRADICTION.search(text):
                return None
            continue
        if CONTRADICTION.search(text):
            return None
        for key, anchor, statement in FACTS:
            if anchor in normalize(text):
                if key == "inverter" and "solar modules produce direct current dc electricity" not in normalize(text):
                    continue
                facts[key], citations[key] = statement, source
    required = "sunlight" if topic == "what is solar energy" else "cell"
    if required not in facts:
        return None
    if required == "cell":
        facts.pop("sunlight",None)
    try:
        plan = model.select_facts(question, facts)
    except RuntimeError:
        return None
    if (type(plan) is not list or not plan or any(type(key) is not str or key not in facts for key in plan)
            or plan[0] != required or len(plan) != len(set(plan))):
        return None
    return " ".join(f"{facts[key]} {citations[key]}" for key in plan)
