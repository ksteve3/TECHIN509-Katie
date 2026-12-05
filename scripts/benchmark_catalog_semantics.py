"""Compare four ranking paths on the same stratified local catalog sample."""

import argparse
import json
import re
import statistics
import sys
from pathlib import Path
from time import perf_counter

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ribot.catalog_search import CatalogSearch, words
from ribot.knowledge_catalog import KnowledgeCatalog
from ribot.local_vectors import DeterministicEmbeddings, OllamaEmbeddings, VectorCache, fuse_rankings
from ribot.private_paths import private_path
from scripts.evaluate_intelligence import guard

LIMIT=1600


def normalized(value):
    return " ".join(words(value))


def catalog_sample(catalog,search,cases):
    items={}
    for topic in {case.get("pool") for case in cases} - {None}:
        for hit in search.search(topic,limit=18,volumes=[]):
            items[hit["record"]]=hit["title"]
    with catalog.connect() as db:
        for vol in db.execute("SELECT id FROM volumes ORDER BY id").fetchall():
            rows=db.execute("""SELECT id,json_extract(metadata,'$.title') AS title FROM files
            WHERE volume=? AND kind='video' AND missing=0 AND
            COALESCE(json_extract(metadata,'$.fragment_candidate'),0)=0
            ORDER BY ((id*1103515245+12345)&2147483647),id LIMIT 325""",(vol["id"],))
            for row in rows:
                items.setdefault(row["id"],row["title"])
        for case in cases:
            for phrase in case.get("gold",[]):
                for row in db.execute("""SELECT id,json_extract(metadata,'$.title') AS title FROM files
                         WHERE kind='video' AND missing=0 AND
                         COALESCE(json_extract(metadata,'$.fragment_candidate'),0)=0"""):
                    if phrase in normalized(row["title"]):
                        items[row["id"]]=row["title"]
    if not 1000<=len(items)<=LIMIT:
        raise RuntimeError("Unexpected evaluation sample size.")
    return items


def predict(cache,model,items,cases):
    ids=list(items)
    texts=[items[i][:1000] for i in ids]
    start=perf_counter()
    vectors=[]
    for offset in range(0,len(texts),128):
        vectors.extend(cache.embed(model,texts[offset:offset+128]))
        print(model.identity.partition(":")[0],len(vectors),"/",len(texts),flush=True)
    build_ms=(perf_counter()-start)*1000
    matrix=np.asarray(vectors,dtype=np.float32)
    outputs={}
    for case in cases:
        start=perf_counter()
        query=np.asarray(cache.embed(model,[case["query"]],query=True)[0],dtype=np.float32)
        scores=matrix@query
        indexes=np.argsort(-scores,kind="stable")[:14]
        outputs[case["query"]]={
            "ranks":[ids[i] for i in indexes if scores[i]>0],
            "score":float(scores[indexes[0]]),
            "ms":(perf_counter()-start)*1000,
        }
    return outputs,{"build_ms":build_ms,"matrix_bytes":matrix.nbytes,
                    "median_ms":statistics.median(x["ms"] for x in outputs.values())}


def category_hits(ranks,groups,cut):
    return len(groups)>0 and all(set(ranks[:cut]) & group for group in groups)


def main():
    sys.addaudithook(guard)
    c=KnowledgeCatalog()
    search=CatalogSearch(c)
    items_path=private_path("benchmarks","expanded-catalog-cases.json")
    cases=json.loads(items_path.read_text(encoding="utf-8"))
    items=catalog_sample(c,search,cases)
    cache=VectorCache()
    fake,fake_stats=predict(cache,DeterministicEmbeddings(),items,cases)
    nomic,nomic_stats=predict(cache,OllamaEmbeddings(),items,cases)
    negatives=[v["query"] for v in cases if v["kind"]=="calibration"]
    threshold=max(.61,max(nomic[q]["score"] for q in negatives)+.018)
    rows=[]
    for case in cases:
        q,kind=case["query"],case["kind"]
        if kind=="calibration":
            continue
        start=perf_counter()
        lex=[h["record"] for h in search.search(q,limit=14,volumes=[]) if h["record"] in items]
        lex_ms=(perf_counter()-start)*1000
        exact=[i for i,title in items.items() if normalized(title) and normalized(title) in normalized(q)]
        n=nomic[q]
        # Preserve exact results first, then lexical candidates, then thresholded discovery.
        guarded=n["ranks"] if n["score"]>=threshold else []
        hybrid=fuse_rankings(exact,lex,guarded)
        if exact:
            hybrid=exact+[i for i in hybrid if i not in exact]
        groups=[{i for i,title in items.items() if phrase in normalized(title)} for phrase in case.get("gold",[])]
        methods={name:{"top3":ranks[:3],"hit1":category_hits(ranks,groups,1),
                       "hit3":category_hits(ranks,groups,3),"returned":bool(ranks)}
                 for name,ranks in (("fts",lex),("fake",fake[q]["ranks"]),("nomic",n["ranks"]),("hybrid",hybrid))}
        rows.append({"query":q,"kind":kind,"group_count":len(groups),"methods":methods,
                     "nomic_score":n["score"],"fts_ms":lex_ms})
    positive=[row for row in rows if row["group_count"]]
    negative=[row for row in rows if not row["group_count"]]
    measures={method:{"hit1":sum(r["methods"][method]["hit1"] for r in positive),
                      "hit3":sum(r["methods"][method]["hit3"] for r in positive),
                      "unsupported_with_results":sum(r["methods"][method]["returned"] for r in negative)}
             for method in ("fts","fake","nomic","hybrid")}
    improvement=measures["hybrid"]["hit3"]-measures["fts"]["hit3"]
    eligible=improvement>=3 and measures["hybrid"]["unsupported_with_results"]<=measures["fts"]["unsupported_with_results"]
    summary={"records":len(items),"positive":len(positive),"unsupported_or_ambiguous":len(negative),
             "threshold":threshold,"methods":measures,"fake":fake_stats,"nomic":nomic_stats,
             "fts_median_ms":statistics.median(row["fts_ms"] for row in rows),
             "eligible_for_full_index":eligible}
    private_path("benchmarks","expanded-catalog-semantics.json").write_text(
        json.dumps({"summary":summary,"cases":rows},ensure_ascii=False,indent=2),encoding="utf-8")
    print(summary,flush=True)


if __name__=="__main__":
    main()
