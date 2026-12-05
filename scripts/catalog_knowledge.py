"""Local catalog enrollment and resumable scanning on Windows."""

import argparse
import json
import msvcrt
import sys
from pathlib import Path
from time import monotonic, sleep

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ribot.catalog_volumes import discover
from ribot.knowledge_catalog import KnowledgeCatalog


def scan(catalog, letters, inventory, delay_ms=15):
    connected = discover()
    wanted = [v for v in connected if v.letter in letters]
    if len(wanted) != len(letters) or len({v.id for v in wanted}) != len(wanted):
        raise ValueError("One or more requested drive identities are unavailable or ambiguous.")
    if any(v.letter in ("A","B","C") for v in wanted):
        raise ValueError("The scanner is limited to enrolled external knowledge drives.")
    lock_path = catalog.path.with_suffix(".scan.lock")
    with lock_path.open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise SystemExit("A catalog scan is already active.")
        if inventory:
            print("Legacy ZIM records imported:",catalog.import_legacy(inventory),flush=True)
        for v in wanted:
            catalog.enroll(v)
        stop = catalog.path.with_suffix(".pause")
        for v in sorted(wanted,key=lambda disk:disk.letter):
            if stop.exists():
                break
            print("Scanning",v.letter,v.label,flush=True)
            last = monotonic()
            def progress(job):
                nonlocal last
                if monotonic()-last >= 7:
                    print(v.letter,job["dirs"],"directories",job["files"],"files",flush=True)
                    last = monotonic()
                if delay_ms:
                    sleep(delay_ms / 1000)
            job = catalog.scan(v,progress,stop.exists,incremental=True)
            print(v.letter,json.dumps({k:job[k] for k in
                  ("dirs","files","skipped","errors","seconds","state")}),flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("letters",nargs="+",type=str.upper)
    parser.add_argument("--inventory",type=Path)
    parser.add_argument("--delay-ms",type=int,default=15)
    args = parser.parse_args()
    if not all(len(v)==1 and v in "DEFGHIJKLMNOPQRSTUVWXYZ" for v in args.letters):
        parser.error("Supply specific mounted external drive letters.")
    if not 0<=args.delay_ms<=250:
        parser.error("Delay must be between zero and 250 milliseconds.")
    scan(KnowledgeCatalog(),args.letters,args.inventory,args.delay_ms)
