"""Optional semantic suggestions from the completed local video-title index."""

import hashlib
import json
import sqlite3
from contextlib import closing

from .local_vectors import OllamaEmbeddings, VectorCache
from .private_paths import private_path


def title_text(metadata):
    return metadata.get("title", "").strip()[:1000]


def title_digest(text):
    return hashlib.sha256(("document:" + text).encode("utf-8")).hexdigest()


def search_titles(query, limit):
    import numpy as np

    members = private_path("indexes", "catalog-semantic-members.sqlite3")
    vectors = private_path("indexes", "video-embeddings.sqlite3")
    if not members.is_file() or not vectors.is_file():
        return []
    gate = private_path("benchmarks", "expanded-catalog-semantics.json")
    summary = json.loads(gate.read_text(encoding="utf-8"))["summary"]
    if not summary["eligible_for_full_index"]:
        return []
    threshold = float(summary["threshold"])
    if not 0 < threshold <= 1:
        return []
    model = OllamaEmbeddings()
    with closing(sqlite3.connect(members.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        generation = db.execute("""SELECT generation FROM job WHERE provider=?
                                  AND dimension=? AND state='completed'""",
                                (model.identity, model.dimension)).fetchone()
        if generation is None:
            return []
        db.execute("ATTACH DATABASE ? AS cached", (vectors.as_uri() + "?mode=ro",))
        query_vector = np.asarray(VectorCache(vectors).embed(model, [query], query=True)[0],
                                  dtype=np.float32)
        matches = db.execute("""SELECT m.record,m.digest,v.packed FROM members m
                              JOIN cached.vectors v ON v.provider=m.provider AND v.content_digest=m.digest
                              WHERE m.provider=? AND v.dimension=? AND m.generation=? AND m.fragment=0""",
                             (model.identity, model.dimension, generation[0]))
        best = []
        while batch := matches.fetchmany(1024):
            matrix = np.frombuffer(b"".join(row[2] for row in batch), dtype="<f4")
            scores = matrix.reshape(-1, model.dimension) @ query_vector
            best.extend((float(score), row[0], row[1]) for row, score in zip(batch, scores)
                        if score >= threshold)
            best = sorted(best, key=lambda hit: (-hit[0], hit[1]))[:limit]
    return [(record, digest) for _, record, digest in best]
