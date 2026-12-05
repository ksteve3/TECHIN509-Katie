"""Classify a bounded local metadata batch, then resume from its committed cursor."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ribot.classification import ClassificationStore
from ribot.knowledge_catalog import KnowledgeCatalog


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--restart", action="store_true", help="Recheck existing metadata, including changes below the cursor.")
    parser.add_argument("--limit", type=int, default=250)
    args = parser.parse_args()
    store = ClassificationStore()
    end = store.update(KnowledgeCatalog(), after=0 if args.restart else None, limit=args.limit)
    print("Up to date" if end is None else f"Committed through catalog record {end}")
