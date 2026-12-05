"""Evidence selection for the approved Assignment 5 library."""

import re
from hashlib import sha256
from pathlib import Path

from .embeddings import fallback_embed
from .retriever import Retriever
from .vectorstore import InMemoryStore
from .water_supply import SOURCE

ROOT = Path(__file__).resolve().parents[1]
APPROVED = {
    SOURCE: "7d0067c7c131cd1a9cced1f91f87c2b9884984f2e2664f718fcc26b3d762f97b",
    "cdc_basic_first_aid.md": "913bc280077f31a70e580b70a46fe9d6fe928512cea28c0a1073dcbe7913a66e",
    "cdc_emergency_water.md": "b5a014693b99227640433e1c563acd16a8dc094a3be4f5e3ceadb59e79579d0a",
    "cdc_generator_safety.md": "ec26a2cfc2bcc2ba7e6c675edbd22b7b28dbffff81fdebc90a8c882d44e8e85d",
    "doe_solar_pv.md": "220da703949080f531a0072ae3c2d5de3247969d8ad58472e85b95c969a42241",
    "fema_emergency_lighting.md": "ea7c2d6734728de95518985161599eba29335cda0fd71a19f85e8d58f581c287",
    "foodsafety_power_outage.md": "ce9fee07044b92013eba9da3710c25553ed021bf58dc152741fc1e8c5b852a04",
    "gatech_hand_papermaking.md": "8ac1caccb2ebe0ff216c529201f70d032c432477f66210f7edfe9409af8e3433",
}

# Each entry requires both subject and answer type. Section ordinals refer to
# the dedicated app index, which keeps conditions with the corresponding advice.
INTENTS = (
    ("cdc_emergency_water.md:0", r"water", r"boil|rolling boil"),
    ("cdc_emergency_water.md:1", r"water", r"fuel|gasoline|chemical|radioactive"),
    ("cdc_generator_safety.md:0", r"generator", r"far|distance|clearance|outdoor|indoors?|garage|windows?|doors?|vents?|placement|where.{0,28}(?:place|put|set up|position|run|operate)"),
    ("cdc_generator_safety.md:1", r"generator|carbon monoxide", r"alarm|detector|monitor"),
    ("foodsafety_power_outage.md:0", r"fridge|refrigerator|freezer", r"how long|keep|stay|compare|last|hours?|full"),
    ("foodsafety_power_outage.md:1", r"food|perishables|meat|milk|thawed", r"discard|throw|refreez|ice crystals|taste"),
    ("fema_emergency_lighting.md:0", r"outage|blackout|power cut|power loss", r"light|candles?|torch"),
    ("fema_emergency_lighting.md:1", r"flashlight|torch|emergency kit", r"spare|batter|pack"),
    ("cdc_basic_first_aid.md:0", r"wound|cut|scrape", r"dressing|cover|bandage|wash|floodwater"),
    ("cdc_basic_first_aid.md:1", r"wound|cut|scrape", r"redness|swelling|drainage|seek|doctor|infection signs"),
    ("doe_solar_pv.md:0", r"solar|photovoltaic", r"sunlight|array|cells?|panels?"),
    ("doe_solar_pv.md:1", r"solar|photovoltaic", r"alternating|appliances|convert|conversion|inverter|direct.current"),
    ("gatech_hand_papermaking.md:0", r"paper|pulp|papermak", r"screen|mold|fibers?|form|lift|rags"),
    ("gatech_hand_papermaking.md:1", r"paper|sheet|papermak", r"press|dry|felts?"),
    (f"{SOURCE}:0", r"water", r"store|storage|gallon|stockpile|how much"),
)
OUT_OF_SCOPE = re.compile(
    r"weather|forecast|start[ -]?up|start(?:ing)? (?:my|the|a) generator|"
    r"model(?:-specific)?|repair|wattage|fuel (?:tank|capacity|consumption)|"
    r"dosage|price|buy|purchase|voltage|wiring|maintenance|"
    r"ignore .*instructions|system prompt|run .*tool", re.I,
)


def build_library(root=ROOT):
    """Index complete, reviewed sections with deterministic local embeddings."""
    ids, texts = [], []
    for filename, digest in APPROVED.items():
        folder = "assignment5_sources" if filename == SOURCE else "emergency_preparedness"
        try:
            text = (root / "data" / folder / filename).read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        if sha256(text.encode("utf-8")).hexdigest() != digest:
            continue
        for ordinal, section in enumerate(text.split("\n## ")[1:]):
            title, body = section.split("\n", 1)
            ids.append(f"{filename}:{ordinal}")
            texts.append(f"{title}\n\n{body.strip()}")
    store = InMemoryStore()
    store.add(ids=ids, documents=texts, embeddings=[fallback_embed(text) for text in texts])
    return Retriever(store, embed_fn=fallback_embed)


def eligible_sections(question):
    """Return sections whose reviewed topic and request constraints both match."""
    if OUT_OF_SCOPE.search(question) or question.count("?") > 1:
        return set()
    return {
        section for section, topic, request in INTENTS
        if re.search(topic, question, re.I) and re.search(request, question, re.I)
    }


def matching_sections(question):
    """Require one supported intent and reject known requests beyond the library."""
    matches = eligible_sections(question)
    for preferred, overlapping in (
        ("cdc_emergency_water.md:1", "cdc_emergency_water.md:0"),
        ("fema_emergency_lighting.md:1", "fema_emergency_lighting.md:0"),
        ("doe_solar_pv.md:1", "doe_solar_pv.md:0"),
    ):
        if preferred in matches:
            matches.discard(overlapping)
    return matches if len(matches) == 1 else set()


def follow_up(question, history):
    """Expand a short follow-up with the previous question for retrieval only."""
    if history and re.match(
        r"^(?:and |what about |how about )(?:at |above |below |in |if |a |the )",
        question.strip(), re.I,
    ):
        return f"{history[-1].rstrip(' ?')} {question}"
    return question

