"""Index saved sidecars and optionally probe at most twelve media headers per connected disk."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from ribot.knowledge_catalog import KnowledgeCatalog
from ribot.media_probe import track_types
from ribot.private_paths import private_path
from ribot.subtitle_index import SubtitleIndex


def probe(catalog):
    results=[]
    for vol in (x for x in catalog.volume_status() if x["connected"]):
        probes=[]
        with catalog.connect() as db:
            rows=db.execute("""SELECT id,relative FROM files WHERE volume=? AND kind='video'
                  AND missing=0 AND COALESCE(json_extract(metadata,'$.fragment_candidate'),0)=0
                  AND (lower(relative) LIKE '%.mp4' OR lower(relative) LIKE '%.mkv'
                       OR lower(relative) LIKE '%.webm')
                  ORDER BY (id % 127),id LIMIT 12""",(vol["id"],)).fetchall()
        for row in rows:
            try:
                tracks=track_types(catalog.playback_path(row["id"]))
            except (OSError,ValueError):
                tracks=None
            probes.append({"record":row["id"],"relative":row["relative"],"tracks":tracks})
        results.append({"drive":vol["name"],"letter":vol["current_letter"],"sample":probes})
    return results


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--probe",action="store_true")
    args=parser.parse_args()
    catalog=KnowledgeCatalog()
    index=SubtitleIndex()
    stop=private_path("catalog","transcripts.pause")
    result={"sidecars":index.index_connected(catalog,stop=stop.exists)}
    if args.probe and not stop.exists():
        result["embedded"]=probe(catalog)
    path=private_path("benchmarks","caption-inventory.json")
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(result["sidecars"])
    for drive in result.get("embedded",[]):
        samples=drive["sample"]
        print(drive["drive"],"sampled",len(samples),"readable",sum(r["tracks"] is not None for r in samples),
              "with subtitle track",sum("subtitle" in (r["tracks"] or []) for r in samples))
