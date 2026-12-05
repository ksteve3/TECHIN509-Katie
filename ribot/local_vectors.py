"""Bounded, provider-separated vector cache for a local search pilot."""

import hashlib
import json
import sqlite3
import struct
from contextlib import closing
from http.client import HTTPConnection
from math import isfinite, sqrt

from .embeddings import EMBED_DIM, fallback_embed
from .private_paths import private_path

BATCH = 16
TEXT_LIMIT = 1300
CANDIDATE_LIMIT = 512
MAX_RESPONSE = 512_000


def _loopback_json(path, data=None, *, timeout=None):
    with closing(HTTPConnection("127.0.0.1", 11434, timeout=timeout or (35 if data is not None else 4))) as connection:
        body = None if data is None else json.dumps(data).encode("utf-8")
        connection.request("GET" if data is None else "POST", path, body=body,
                           headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError("Local embedding request failed.")
        data = response.read(MAX_RESPONSE + 1)
    if len(data) > MAX_RESPONSE:
        raise RuntimeError("Local embedding response exceeded its limit.")
    parsed = json.loads(data)
    if not isinstance(parsed, dict):
        raise RuntimeError("Invalid local embedding response.")
    return parsed


class DeterministicEmbeddings:
    identity = "fallback:word-hash-normalized:v1"
    dimension = EMBED_DIM

    def batch(self, texts, *, query=False):
        return [fallback_embed(text) for text in texts]


class OllamaEmbeddings:
    model = "nomic-embed-text:v1.5"
    dimension = 768

    def __init__(self):
        installed = _loopback_json("/api/tags").get("models", [])
        model = next((row for row in installed if isinstance(row, dict)
                      and row.get("name") == self.model and row.get("digest")), None)
        if not model:
            raise RuntimeError("The approved local embedding model is not installed.")
        self.identity = f'ollama:{self.model}:{model["digest"]}:task-prefix-v1'

    def batch(self, texts, *, query=False):
        if not 1 <= len(texts) <= BATCH or any(not 0 < len(t) <= TEXT_LIMIT for t in texts):
            raise ValueError("Embedding batch exceeds its safe bounds.")
        prefix = "search_query: " if query else "search_document: "
        response = _loopback_json("/api/embed", {"model": self.model,
                    "input":[prefix + text for text in texts],"truncate":False,"keep_alive":"60s"})
        vectors = response.get("embeddings")
        if not isinstance(vectors, list):
            raise RuntimeError("Local embeddings were missing.")
        return vectors


class VectorCache:
    def __init__(self, path=None):
        self.path = private_path("indexes", "video-embeddings.sqlite3") if path is None else path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS vectors(
                       provider TEXT, dimension INTEGER, content_digest TEXT, packed BLOB NOT NULL,
                       PRIMARY KEY(provider,dimension,content_digest))""")

    def embed(self, backend, texts, *, query=False):
        if len(texts) > CANDIDATE_LIMIT:
            raise ValueError("Use a bounded pilot sample.")
        if not all(isinstance(t, str) and 0 < len(t) <= TEXT_LIMIT for t in texts):
            raise ValueError("Invalid embedding input.")
        dim = backend.dimension
        keys = [hashlib.sha256(("query:" if query else "document:").encode() +
                               text.encode("utf-8")).hexdigest() for text in texts]
        namespace = (backend.identity, dim)
        format_string = f"<{dim}f"
        values = {}
        with closing(sqlite3.connect(self.path)) as db, db:
            for key in dict.fromkeys(keys):
                hit = db.execute("""SELECT packed FROM vectors WHERE provider=? AND dimension=?
                                    AND content_digest=?""", (*namespace,key)).fetchone()
                if hit:
                    values[key] = struct.unpack(format_string,hit[0])
            missing = list({key:text for key,text in zip(keys,texts) if key not in values}.items())
        for offset in range(0,len(missing),BATCH):
            batch = missing[offset:offset+BATCH]
            vectors = backend.batch([text for _,text in batch],query=query)
            if len(vectors) != len(batch):
                raise RuntimeError("Embedding results did not match the batch.")
            rows = []
            for (key,_),vector in zip(batch,vectors):
                if len(vector)!=dim or not all(type(x) in (int,float) and isfinite(x) for x in vector):
                    raise RuntimeError("Embedding provider returned incompatible vectors.")
                norm = sqrt(sum(x*x for x in vector))
                vector = [x/norm for x in vector] if norm else vector
                packed = struct.pack(format_string,*vector)
                values[key] = struct.unpack(format_string,packed)
                rows.append((*namespace,key,packed))
            with closing(sqlite3.connect(self.path)) as db,db:
                db.executemany("INSERT OR IGNORE INTO vectors VALUES(?,?,?,?)",rows)
        return [values[key] for key in keys]


def semantic_rank(query_vector,candidates,limit=12):
    if any(len(vector)!=len(query_vector) for _,vector in candidates):
        raise ValueError("Cannot score vectors with different dimensions.")
    if not any(query_vector):
        return []
    scored = [(sum(a*b for a,b in zip(query_vector,vec)),uid) for uid,vec in candidates]
    return [uid for score,uid in sorted(scored,key=lambda pair:(-pair[0],pair[1]))[:limit] if score>0]


def fuse_rankings(*ranked_lists, constant=40):
    """Reciprocal rank fusion over independent lists. A rank is never an evidence score."""
    scores = {}
    for results in ranked_lists:
        for rank,uid in enumerate(dict.fromkeys(results),1):
            scores[uid] = scores.get(uid,0) + 1/(constant+rank)
    return sorted(scores,key=lambda uid:(-scores[uid],uid))


def rerank_article_passages(query, passages, *, timeout=2):
    """Optional rank-only Nomic pass on no more than eight shortlisted passages."""
    if not 2 <= len(passages) <= 8:
        return []
    inputs = ["search_query: " + query[:600]]
    inputs.extend("search_document: " + passage[:TEXT_LIMIT] for passage in passages)
    reply = _loopback_json("/api/embed", {"model":OllamaEmbeddings.model, "input":inputs,
                           "truncate":False, "keep_alive":"60s"}, timeout=timeout)
    vectors = reply.get("embeddings", [])
    if not isinstance(vectors,list) or len(vectors) != len(inputs):
        return []
    normalized = []
    for vector in vectors:
        if (not isinstance(vector,list) or len(vector)!=OllamaEmbeddings.dimension or
                not all(type(value) in (float,int) and isfinite(value) for value in vector)):
            return []
        norm = sqrt(sum(value*value for value in vector))
        normalized.append([value/norm for value in vector] if norm else vector)
    return semantic_rank(normalized[0],list(enumerate(normalized[1:])),limit=len(passages))
