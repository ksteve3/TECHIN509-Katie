"""Run comparable local reply and follow-up checks against either source checkpoint."""

import argparse
import inspect
import json
import sys
from runpy import run_path
from pathlib import Path
from time import perf_counter, sleep

FOLLOWUPS = (
    ("Where should I put a portable generator during an outage?", "What about in a garage?",
     "cdc_generator_safety.md:0"),
    ("How long should I boil water before drinking it?", "What about above 6,500 feet?",
     "cdc_emergency_water.md:0"),
    ("How long will food stay safe in my refrigerator during a power outage?",
     "What about in a freezer?", "foodsafety_power_outage.md:0"),
    ("Where should I put a portable generator during an outage?", "What are solar cells?",
     "doe_solar_pv.md:0"),
    ("How much water should I store during an outage?", "What will the weather be tomorrow?", None),
)


def guard(event,args):
    if event in ("socket.connect","socket.sendto") and isinstance(args[1],tuple):
        host=args[1][0]
    elif event=="socket.getaddrinfo":
        host=args[0]
    else:
        return
    if host not in (None,"127.0.0.1","::1","localhost"):
        raise PermissionError("Only local networking is permitted.")


def main(repo,label):
    sys.path.insert(0,str(repo.resolve()))
    from ribot.archive_catalog import Catalog
    from ribot.local_model import LocalOllama
    from ribot.preparedness import build_library
    from ribot.studio_chat import BOTH,DOCS,ZIM,respond
    from ribot.zim_search import ArchiveSearch
    from scripts.evaluate_studio import QUESTIONS,mode
    settings = run_path(str(Path(__file__).resolve().parents[1]/"ribot"/"private_paths.py"))
    output = settings["private_path"]("benchmarks")
    output.mkdir(exist_ok=True)
    sys.addaudithook(guard)
    library=build_library()
    archives=ArchiveSearch(Catalog([],{},[],{}),[])
    model=LocalOllama()
    if not LocalOllama().ready():
        raise RuntimeError("The local model must be available.")
    upgraded="rewrite_mode" in inspect.signature(respond).parameters

    def turn(question,selection,history=(),rewrite=None):
        # Allow the baseline transport's socket cleanup between separate user turns.
        sleep(.04)
        start=perf_counter()
        options={"rewrite_mode":rewrite or "deterministic"} if upgraded else {}
        answer,details=respond(question,selection,library,archives,model,history,**options)
        return {"question":question,"answer":answer,"details":details,
                "wall_ms":round((perf_counter()-start)*1000,2)}

    rows=[]
    for num,q in enumerate(QUESTIONS,1):
        selection=mode(num)
        if selection==ZIM:
            rows.append({"case":num,"question":q,"skipped":"Approved Kiwix volumes were disconnected."})
        else:
            rows.append({"case":num, "scope":"curated side only" if selection==BOTH else "curated",
                         **turn(q,selection)})
    print(label,"30 inputs: ran",sum("answer" in row for row in rows),"skipped",sum("skipped" in row for row in rows),flush=True)
    followups={}
    for variant in ("off","deterministic","local-model") if upgraded else ("legacy",):
        followups[variant]=[]
        for first,question,wanted in FOLLOWUPS:
            initial=turn(first,DOCS,rewrite=variant)
            result=turn(question,DOCS,previous_for(initial),variant)
            actual=[hit["chunk_id"] for hit in result["details"]["evidence"]]
            correct=(wanted in actual) if wanted else not actual
            followups[variant].append({"expected_citation":wanted,"correct":correct,**result})
        print(variant,"follow-up correct",sum(r["correct"] for r in followups[variant]),"/",len(FOLLOWUPS),flush=True)
    report={"label":label,"cases":rows,"followups":followups}
    (output/("intelligence-"+label+".json")).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")


def previous_for(turn):
    return [{"question":turn["question"],"answer":turn["answer"],"details":turn["details"]}]


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--repo",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--label",choices=("2.2-baseline","experimental"),default="experimental")
    args=parser.parse_args()
    main(args.repo,args.label)
