"""Report an independent full-catalog query set against each ranking path."""

import json
import sys
from pathlib import Path
from statistics import median
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ribot.catalog_search import CatalogSearch, words
from ribot.knowledge_catalog import KnowledgeCatalog
from ribot.private_paths import private_path
from scripts.evaluate_intelligence import guard

# Fixed before observing ranking results. Labels match title metadata, never spoken content.
CASES = (
    ("find a tutorial about a buck converter", ("buck converter",)),
    ("videos explaining drip irrigation emitters", ("drip irrigation",)),
    ("find hardwood mushroom cultivation using logs", ("mushroom logs", "growing mushrooms on logs", "shiitake logs")),
    ("videos about making a clay oven", ("clay oven", "cob oven", "earthen oven")),
    ("can I watch a soldering video about surface mount parts", ("surface mount soldering", "smd soldering")),
    ("find videos about making biochar from wood", ("biochar",)),
    ("find a diy greywater treatment video", ("greywater", "grey water", "graywater")),
    ("show me an ultrasonic cleaner teardown", ("ultrasonic cleaner",)),
    ("find a video that shows a brushless motor speed controller", ("brushless motor", "esc brushless")),
    ("where are videos explaining apple grafting", ("apple grafting", "grafting apple", "graft apple")),
    ("show a recorded tornado forecast for this exact address tomorrow", ()),
    ("find instructions for an interstellar police radio that travels backwards in time", ()),
    ("show the 2066 Martian council signing a lunar avocado tariff", ()),
    ("which local video shows a submarine designed to run exclusively on telepathy", ()),
)


def main():
    cat = KnowledgeCatalog()
    phrase = CatalogSearch(cat)
    hybrid = CatalogSearch(cat, semantic=True)
    with cat.connect() as db:
        titles = {row[0]:" ".join(words(row[1])) for row in db.execute("""SELECT id,json_extract(metadata,'$.title')
            FROM files WHERE kind='video' AND missing=0 AND COALESCE(json_extract(metadata,'$.fragment_candidate'),0)=0
            ORDER BY ((id*2654435761+42427)&2147483647),id""")}
    methods = {"phrase":phrase.search,"token_bm25":phrase.token_candidates,"hybrid":hybrid.search_with_suggestions}
    rows = []
    catalog_examples = list(dict.fromkeys(title for title in titles.values()
                            if 4 <= len(title.split()) <= 8 and len(title) < 100))[:12]
    ordered = [(title, (title,), "exact title") for title in catalog_examples[:6]]
    for title in catalog_examples[6:]:
        tokens = title.split()
        reordered = " ".join(tokens[2:] + tokens[:2])
        if reordered != title:
            ordered.append((reordered, (title,), "reordered title"))
    for query, accepted, group in [(q,a,"natural") for q,a in CASES] + ordered:
        gold = {i for i,title in titles.items() if any(
            title == label if group != "natural" else f" {label} " in f" {title} " for label in accepted)}
        results = {}
        for name, search in methods.items():
            start = perf_counter()
            hits = search(query, 3)
            results[name] = dict(hit=any(h["record"] in gold for h in hits), returned=len(hits),
                                 milliseconds=round((perf_counter()-start)*1000,2), hits=hits)
        rows.append(dict(query=query, group=group, gold_count=len(gold), planned_positive=bool(accepted), methods=results))
    summary = {}
    for group in ("natural", "exact title", "reordered title"):
        cohort = [row for row in rows if row["group"] == group]
        positive = [row for row in cohort if row["gold_count"]]
        absent = [row for row in cohort if not row["planned_positive"]]
        counts = {name:dict(hit3=sum(r["methods"][name]["hit"] for r in positive),
                            unsupported_returned=sum(bool(r["methods"][name]["returned"]) for r in absent),
                            median_ms=round(median(r["methods"][name]["milliseconds"] for r in cohort),2)) for name in methods}
        summary[group] = dict(positive=len(positive), unsupported=len(absent),
                              uncovered=len(cohort)-len(positive)-len(absent), methods=counts)
    private_path("benchmarks","independent-catalog-ranking.json").write_text(
        json.dumps(dict(summary=summary,rows=rows),ensure_ascii=False,indent=2),encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    sys.addaudithook(guard)
    main()
