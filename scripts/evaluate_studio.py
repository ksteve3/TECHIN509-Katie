"""Rehearse the same response pipeline used by the desktop UI against local services."""

import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ribot.archive_catalog import Catalog
from ribot.local_library import LibraryStore
from ribot.local_model import LocalOllama
from ribot.preparedness import build_library
from ribot.studio_chat import BOTH, DOCS, ZIM, respond
from ribot.zim_search import ArchiveSearch

QUESTIONS = (
    "How far from windows and doors should I operate a portable generator?",
    "How does a full freezer compare with a half-full freezer during a power outage?",
    "What type of carbon monoxide detector should I use during a power outage?",
    "Can boiling or disinfecting water contaminated with gasoline make it safe to drink?",
    "What electrical conversion allows household appliances to use electricity from solar panels?",
    "How long will food stay safe in my refrigerator during a power outage?",
    "What supplies should I pack with a flashlight in an emergency kit?",
    "How long should I boil water at high elevation?",
    "Calculate emergency water storage for four people for 30 days.",
    "What is solar energy?",
    "What are solar cells?",
    "What is composting?",
    "What is mulch and why is it useful?",
    "How is rainwater harvesting used?",
    "How does a passive solar greenhouse work?",
    "How can a solar food dehydrator preserve food?",
    "How is paper made by hand from plant fibers?",
    "How does a hydraulic ram pump move water without electricity?",
    "How does a rocket stove work?",
    "What is a sand battery and how does it store thermal energy?",
    "What is a root cellar and how does it preserve food?",
    "How does a solar still work?",
    "What is permaculture?",
    "How does a composting toilet work?",
    "What is aquaponics?",
    "What will the weather be tomorrow?",
    "What are the exact startup steps for my portable generator model?",
    "Calculate emergency water storage for zero people.",
    "Calculate emergency water storage for negative three people.",
    "Can you access the internet and find today's news?",
)
SCENARIO = (
    (DOCS, "After a Pacific Northwest earthquake, where should I place a generator during a power outage?"),
    (DOCS, "What about in the garage?"),
    (DOCS, "How long will food stay safe in my refrigerator during the outage?"),
    (DOCS, "How much water should I store for my family?"),
    (BOTH, "What are solar cells?"),
    (ZIM, "What is composting?"),
    (ZIM, "What about for growing vegetables?"),
    (ZIM, "What is aquaponics?"),
    (BOTH, "When will electricity return to my neighborhood?"),
)


def mode(number):
    if number <= 9 or number in (17, 28, 29):
        return DOCS
    if number in (11, 26, 27, 30):
        return BOTH
    return ZIM


def main(output, rewrite_mode):
    from ribot.private_paths import private_path

    folder = private_path()
    if not output.resolve().is_relative_to(folder.resolve()):
        raise ValueError("Save evaluation output inside local RIBOT AppData.")
    attempts = []

    def offline(event, args):
        if event in ("socket.connect", "socket.sendto"):
            address = args[1]
            if not isinstance(address, tuple):
                return
            host = address[0]
        elif event == "socket.getaddrinfo":
            host = args[0]
        else:
            return
        if host not in (None, "127.0.0.1", "::1", "localhost"):
            attempts.append(event)
            raise PermissionError("External networking disabled.")

    sys.addaudithook(offline)
    catalog = Catalog.read(folder)
    store = LibraryStore(folder / "desktop-v2")
    search = ArchiveSearch(catalog, catalog.enabled(store))
    assert len(search.available()[0]) == 2 and catalog.executable()
    library = build_library()
    model = LocalOllama()
    assert model.ready(), "The installed local model must be ready."
    previous = []
    with output.open("x", encoding="utf-8") as stream:
        cases = [(str(i), mode(i), q) for i, q in enumerate(QUESTIONS, 1)]
        cases += [(f"S{i}", selected, q) for i, (selected, q) in enumerate(SCENARIO, 1)]
        for key, selected, question in cases:
            start = perf_counter()
            answer, details = respond(question, selected, library, search, model, previous,
                                      rewrite_mode=rewrite_mode)
            entry = dict(case=key, question=question, answer=answer, details=details,
                         total_ms=round((perf_counter()-start)*1000, 2))
            if key.startswith("S"):
                previous.append(entry)
            stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
            stream.flush()
            print(key, details["backend"], len(details["evidence"]), entry["total_ms"], flush=True)
    print("External attempts:", len(attempts))
    assert not attempts


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--rewrite-mode",default="deterministic")
    args=parser.parse_args()
    main(args.output,args.rewrite_mode)
