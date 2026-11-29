"""Compare the original and cached retrieval on shared disposable storage."""

import argparse
import cProfile
import gc
import json
import os
import platform
import pstats
import random
import subprocess
import tracemalloc
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from types import ModuleType
from unittest.mock import patch

from qdrant_client.local import distances, local_collection
from rank_bm25 import BM25Okapi

from contextforge.budget import pack
from contextforge.retrieval import retrieve
from contextforge.storage import Database

from .run import DATA, percentile, seed
from .stress import BUDGET, WORKSPACE, TimedIndex

BASELINE = "91924fb"


def baseline_retrieval():
    module = ModuleType("contextforge.retrieval_baseline")
    source = subprocess.check_output(["git", "show", f"{BASELINE}:contextforge/retrieval.py"])
    exec(compile(source, "retrieval_baseline.py", "exec"), module.__dict__)
    return module.retrieve


def measure(retriever, database, index, query, clock):
    embedding_before, search_before = index.embedding_seconds, index.search_seconds
    started = perf_counter()
    candidates = retriever(database, index, WORKSPACE, query, clock=clock)
    elapsed = perf_counter() - started
    _, trace = pack(query, [], candidates, BUDGET, fixed_budget=True)
    return {
        "seconds": elapsed,
        "embedding_seconds": index.embedding_seconds - embedding_before,
        "search_seconds": index.search_seconds - search_before,
        "ranked": [row["id"] for row in candidates if row["reason"] == "candidate"],
        "selected": trace["selected"],
    }


PROFILE_FUNCTIONS = {
    "sqlite_rows": ("memory.py", "records"),
    "bm25_build": ("rank_bm25.py", "__init__"),
    "bm25_score": ("rank_bm25.py", "get_scores"),
}


def profile(retriever, database, index, queries, clock):
    with cProfile.Profile() as profiler:
        for query in queries:
            retriever(database, index, WORKSPACE, query, clock=clock)
    stats = pstats.Stats(profiler).stats
    profile_rows = {}
    for key, (file, name) in PROFILE_FUNCTIONS.items():
        records = [
            record for (path, line, fn), record in stats.items()
            if Path(path).name == file and fn == name
            and (key != "bm25_build" or line == BM25Okapi.__init__.__code__.co_firstlineno)
        ]
        profile_rows[key] = {
            "calls": sum(record[1] for record in records),
            "cumulative_seconds": sum(record[3] for record in records),
        }
    return profile_rows


def dense_profile(index, queries):
    totals = {}

    def timed(name, original):
        def invoke(*args, **kwargs):
            start = perf_counter()
            try:
                return original(*args, **kwargs)
            finally:
                totals[name] = totals.get(name, 0) + perf_counter() - start

        return invoke

    with (
        patch.object(local_collection, "calculate_payload_mask",
                     timed("payload_filter", local_collection.calculate_payload_mask)),
        patch.object(distances, "cosine_similarity", timed("cosine", distances.cosine_similarity)),
        patch.object(local_collection.LocalCollection, "search",
                     timed("local_search", local_collection.LocalCollection.search)),
    ):
        for query in queries:
            index.search(WORKSPACE, query)
    return totals


def cache_bytes(database, index, query, clock):
    database.lexical_cache.clear()
    gc.collect()
    tracemalloc.start()
    try:
        retrieve(database, index, WORKSPACE, query, clock=clock)
        gc.collect()
        warm = tracemalloc.get_traced_memory()[0]
        database.lexical_cache.clear()
        gc.collect()
        return warm - tracemalloc.get_traced_memory()[0]
    finally:
        tracemalloc.stop()


def run():
    old = baseline_retrieval()
    seed_value = json.loads(DATA.read_bytes())["seed"]
    rng = random.Random(seed_value)
    corpus = [
        f"Shipment {i:05d} was checked at station {rng.randrange(1000):03d} during the morning inspection."
        for i in range(10000)
    ]
    large = rng.sample(range(10000), 20)
    rng.sample(range(100), 20)
    small = rng.sample(range(1000), 20)
    report = {
        "baseline_commit": BASELINE, "seed": seed_value, "provider_calls": 0,
        "python": platform.python_version(),
        "threads": {key: os.environ.get(key) for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS")},
        "scales": [],
    }
    for size, targets in ((1000, small), (10000, large)):
        with TemporaryDirectory(prefix="contextforge-retrieval-perf-") as directory:
            database = Database(directory)
            index = TimedIndex(directory, database)
            try:
                ids = seed(database, corpus[:size])
                index.reconcile()
                clock = datetime.now(UTC)
                queries = [f"Where was shipment {i:05d} checked?" for i in targets]
                # Both routes start with the same loaded models and data.
                index.search(WORKSPACE, queries[0])
                cold = measure(retrieve, database, index, queries[0], clock)
                rows = []
                for position, (query, target) in enumerate(zip(queries, targets, strict=True)):
                    methods = [("before", old), ("after", retrieve)]
                    if position % 2:
                        methods.reverse()
                    pair = {key: measure(method, database, index, query, clock) for key, method in methods}
                    if any(pair["before"][key] != pair["after"][key] for key in ("ranked", "selected")):
                        raise RuntimeError(f"Retrieval parity failed at {size}: {query}")
                    rows.append({"query": query, "target": ids[target], **pair})
                profiles = {
                    key: profile(method, database, index, queries[:5], clock)
                    for key, method in [("before", old), ("after", retrieve)]
                }
                dense = dense_profile(index, queries[:5])
                overhead = cache_bytes(database, index, queries[0], clock)
            finally:
                index.client.close()
        summary = {
            key: {
                field: {f"p{p}": percentile([row[key][field] for row in rows], p / 100)
                        for p in (50, 95)}
                for field in ("seconds", "embedding_seconds", "search_seconds")
            }
            for key in ("before", "after")
        }
        report["scales"].append({
            "size": size, "rows": rows, "summary": summary,
            "cold_cache_seconds": cold["seconds"], "retained_cache_bytes": overhead,
            "profiles_first_five": profiles,
            "qdrant_profile_first_five_seconds": dense,
        })
        print(f"{size:,} memories: {len(rows)} matching query pairs", flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(run(), indent=2) + "\n")
