"""Compare search methods on a bounded, reviewed local video-title sample."""

import argparse
import json
import statistics
import sys
from pathlib import Path, PurePosixPath
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ribot.catalog_search import CatalogSearch, words
from ribot.knowledge_catalog import KnowledgeCatalog
from ribot.local_vectors import (DeterministicEmbeddings, OllamaEmbeddings, VectorCache,
                                 fuse_rankings, semantic_rank)
from ribot.private_paths import private_path

# Labels identify independently reviewed title matches, including copies of the same video.
CASES = (
    ("What equipment do I need to size a standalone photovoltaic system?", "how to size your solar power system", "off grid solar"),
    ("Beginner primer on getting electricity from sunlight without utilities", "off grid solar for dummies", "off grid solar"),
    ("Household 12 volt versus 24 volt photovoltaic setup", "12 volts vs 24 volts for off grid solar", "off grid solar"),
    ("How can I make a homemade strainer for untreated water?", "how to make a water filter with available items", "water filtration"),
    ("Tour a small homestead that uses ecological design", "limestone permaculture farm revisit", "permaculture"),
    ("Growing vegetables successfully by improving the dirt", "ultimate garden soil guide", "permaculture"),
    ("DIY compact dwelling constructed by one person", "1 man built this tiny house", "alternative building"),
    ("Putting green beans in pressure-sealed jars", "pressure canning green beans made easy", "food preservation"),
)
NEGATIVES = ("forecast for tomorrow", "hydraulic ram pump", "find today's internet news")


def milliseconds(operation):
    start = perf_counter()
    result = operation()
    return result, (perf_counter()-start)*1000


def normalize(text):
    return " ".join(words(text))


def sample(search, catalog):
    chosen = {}
    for _, _, topic in CASES:
        for hit in search.search(topic,limit=18,volumes=[]):
            chosen[hit["record"]] = (hit["title"],hit["metadata"]["description"])
    with catalog.connect() as db:
        for v in db.execute("SELECT id FROM volumes"):
            for r in db.execute("""SELECT id,relative,metadata FROM files WHERE volume=?
                     AND kind='video' AND missing=0
                     AND COALESCE(json_extract(metadata,'$.fragment_candidate'),0)=0
                     ORDER BY (id % 71),id LIMIT 32""",(v["id"],)):
                meta = json.loads(r["metadata"])
                chosen.setdefault(r["id"], (meta.get("title") or PurePosixPath(r["relative"]).stem,
                                            meta.get("description","")))
    return chosen


def evaluate(backend, catalog, search, cache, chosen):
    keys=list(chosen)
    texts=["\n".join(chosen[i]).strip()[:1000] for i in keys]
    vectors,build=milliseconds(lambda:cache.embed(backend,texts))
    _,warm_build=milliseconds(lambda:cache.embed(backend,texts))
    candidate=list(zip(keys,vectors))
    runs=[]
    for query,label,_ in CASES:
        wanted={i for i,(title,_) in chosen.items() if label in normalize(title)}
        if not wanted:
            raise RuntimeError("A reviewed expected title is no longer in the pilot.")
        qvec, embed_ms=milliseconds(lambda:cache.embed(backend,[query],query=True)[0])
        vector,score_ms=milliseconds(lambda:semantic_rank(qvec,candidate,limit=14))
        lex,fts_ms=milliseconds(lambda:[r["record"] for r in search.search(query,limit=14,volumes=[])])
        exact=[i for i,(title,_) in chosen.items() if normalize(title) in normalize(query)]
        hybrid=fuse_rankings(lex,exact,vector)
        result={}
        for name,ranking in (("fts",lex),("semantic",vector),("hybrid",hybrid)):
            result[name]={"hit1":int(bool(wanted.intersection(ranking[:1]))),
                          "hit3":int(bool(wanted.intersection(ranking[:3]))),
                          "top3":[{"id":i,"title":chosen.get(i,("Outside pilot",""))[0]}
                                  for i in ranking[:3]]}
        runs.append({"query":query,"gold_ids":sorted(wanted),"methods":result,
                     "query_ms":embed_ms,"cosine_ms":score_ms,"fts_ms":fts_ms})
    misses=[]
    for query in NEGATIVES:
        vec=cache.embed(backend,[query],query=True)[0]
        ranking=semantic_rank(vec,candidate,limit=3)
        misses.append({"query":query,"semantic_candidates":ranking,
                       "reason":"Evidence was not established by a vector score."})
    result={"provider":backend.identity,"dimensions":backend.dimension,"sample":len(keys),
            "cache_first_ms":build,"cache_warm_ms":warm_build,"rows":runs,"negative_inputs":misses}
    result["metrics"]={method:{k:sum(r["methods"][method][k] for r in runs)
                         for k in ("hit1","hit3")} for method in ("fts","semantic","hybrid")}
    result["median_embedding_ms"]=statistics.median(r["query_ms"] for r in runs)
    result["median_cosine_ms"]=statistics.median(r["cosine_ms"] for r in runs)
    try:
        import numpy as np
    except ImportError:
        pass
    else:
        matrix,setup=milliseconds(lambda:np.asarray(vectors,dtype=np.float32))
        query=np.asarray(vectors[0],dtype=np.float32)
        _,multiply=milliseconds(lambda:matrix @ query)
        result["numpy"]={"matrix_ms":setup,"matrix_vector_ms":multiply,"matrix_bytes":int(matrix.nbytes)}
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--ollama",action="store_true")
    args=parser.parse_args()
    catalog=KnowledgeCatalog()
    search=CatalogSearch(catalog)
    cache=VectorCache()
    chosen=sample(search,catalog)
    backend=OllamaEmbeddings() if args.ollama else DeterministicEmbeddings()
    report=evaluate(backend,catalog,search,cache,chosen)
    target=private_path("benchmarks",
                        "video-embeddings-ollama.json" if args.ollama else "video-embeddings-fake.json")
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print({k:v for k,v in report.items() if k not in ("rows","negative_inputs")})
