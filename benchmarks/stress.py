"""Measure the synthetic shipment fixture through the real retrieval and packing path."""

import hashlib
import json
import platform
import random
import resource
import sqlite3
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

from contextforge.budget import OUTPUT, pack
from contextforge.index import COLLECTION, MODEL_REVISION, Index
from contextforge.retrieval import retrieve
from contextforge.storage import Database

SIZES = (100, 1000, 5000, 10000)
K = 10
BUDGET = 512
WORKSPACE = "evaluation"


class TimedIndex(Index):
    embedding_seconds = 0.0
    search_seconds = 0.0

    def embed(self, texts):
        start = perf_counter()
        vectors = super().embed(texts)
        self.embedding_seconds += perf_counter() - start
        return vectors

    def search_many(self, workspace, queries, limit=30):
        start = perf_counter()
        result = super().search_many(workspace, queries, limit)
        self.search_seconds += perf_counter() - start
        return result


def query_rows(database, index, queries, clock):
    rows = []
    for query, target in queries:
        embedding_before = index.embedding_seconds
        search_before = index.search_seconds
        start = perf_counter()
        candidates = retrieve(database, index, WORKSPACE, query, clock=clock)
        seconds = perf_counter() - start
        start = perf_counter()
        _, trace = pack(query, [], candidates, BUDGET, fixed_budget=True)
        packing_seconds = perf_counter() - start
        top = [row["id"] for row in candidates if row["reason"] == "candidate"][:K]
        hit = int(target in top)
        rows.append({
            "query": query,
            "target_id": target,
            "top_ids": top,
            "selected_ids": trace["selected"],
            "recall_at_10": hit,
            "precision_at_10": hit / K,
            "seconds": seconds,
            "query_embedding_seconds": index.embedding_seconds - embedding_before,
            "dense_path_seconds": index.search_seconds - search_before,
            "packing_seconds": packing_seconds,
        })
    return rows


def measure_scale(contents, query_indices, seed_records, percentile):
    count = len(contents)
    started = perf_counter()
    cpu_started = process_time()
    with TemporaryDirectory(prefix="contextforge-stress-") as directory:
        database = Database(directory)
        index = TimedIndex(directory, database)
        try:
            start = perf_counter()
            ids = seed_records(database, contents)
            seed_seconds = perf_counter() - start
            start = perf_counter()
            index.reconcile()
            reconcile_seconds = perf_counter() - start
            embedding_seconds = index.embedding_seconds
            queries = [(f"Where was shipment {i:05d} checked?", ids[i]) for i in query_indices]
            clock = datetime.now(UTC)
            rows = query_rows(database, index, queries, clock)
        finally:
            index.client.close()

        with database.connect() as db:
            sqlite_before = db.execute(
                "SELECT id,version FROM memories WHERE workspace=? AND status='active'",
                (WORKSPACE,),
            ).fetchall()

        sqlite_bytes = database.path.stat().st_size
        vector_bytes = sum(
            path.stat().st_size for path in (Path(directory) / "vectors").rglob("*")
            if path.is_file()
        )
        start = perf_counter()
        reopened = Database(directory)
        index = TimedIndex(directory, reopened)
        reopen_seconds = perf_counter() - start
        try:
            with reopened.connect() as db:
                sqlite_after = db.execute(
                    "SELECT id,version FROM memories WHERE workspace=? AND status='active'",
                    (WORKSPACE,),
                ).fetchall()
                pending = db.execute("SELECT count(*) FROM index_jobs").fetchone()[0]
            vector_count = index.client.count(COLLECTION, exact=True).count
            reopened_rows = query_rows(reopened, index, queries, clock)
        finally:
            index.client.close()

        persisted = (
            {tuple(row) for row in sqlite_before} == {(key, 1) for key in ids}
            and {tuple(row) for row in sqlite_after} == {(key, 1) for key in ids}
            and vector_count == count
            and pending == 0
            and all(
                original["top_ids"] == loaded["top_ids"]
                and original["selected_ids"] == loaded["selected_ids"]
                for original, loaded in zip(rows, reopened_rows, strict=True)
            )
        )
        if not persisted:
            raise RuntimeError(f"Persistence or retrieval mismatch at {count} records")

    wall = perf_counter() - started
    cpu = process_time() - cpu_started
    result = {
        "record_count": count,
        "query_count": len(rows),
        "rows": rows,
        "seed_seconds": seed_seconds,
        "reconcile_seconds": reconcile_seconds,
        "records_per_second": count / (seed_seconds + reconcile_seconds),
        "embedding_seconds": embedding_seconds,
        "first_query_seconds": rows[0]["seconds"],
        "sqlite_bytes": sqlite_bytes,
        "vector_bytes": vector_bytes,
        "disk_bytes": sqlite_bytes + vector_bytes,
        "elapsed_seconds": wall,
        "cpu_seconds": cpu,
        "cpu_percent_of_one_core": 100 * cpu / wall,
        "process_peak_rss_kib_so_far": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "reopen": {
            "passed": persisted,
            "open_seconds": reopen_seconds,
            "active_records": len(sqlite_after),
            "vector_count": vector_count,
            "pending_jobs": pending,
            "rows": reopened_rows,
        },
    }
    for key in ("recall_at_10", "precision_at_10"):
        result[key] = sum(row[key] for row in rows) / len(rows)
    latency_fields = {
        "retrieval": "seconds",
        "packing": "packing_seconds",
        "dense_path": "dense_path_seconds",
        "query_embedding": "query_embedding_seconds",
    }
    for name, field in latency_fields.items():
        for p in (50, 95, 99):
            result[f"{name}_p{p}"] = percentile([row[field] for row in rows], p / 100)
    return result


def run_stress(dataset_path, seed_records, percentile):
    dataset = dataset_path.read_bytes()
    random_seed = json.loads(dataset)["seed"]
    rng = random.Random(random_seed)
    contents = [
        f"Shipment {i:05d} was checked at station {rng.randrange(1000):03d} during the morning inspection."
        for i in range(SIZES[-1])
    ]
    # Keep the original 10k query sample even when smaller scales are measured.
    largest_queries = rng.sample(range(SIZES[-1]), 20)
    samples = [rng.sample(range(size), 20) for size in SIZES[:-1]] + [largest_queries]
    start = perf_counter()
    scales = [
        measure_scale(contents[:size], queries, seed_records, percentile)
        for size, queries in zip(SIZES, samples, strict=True)
    ]
    largest = scales[-1]
    return {
        "suite": "stress-10k",
        "fixture_version": "shipment-prefix-v1",
        "fixture_config_sha256": hashlib.sha256(dataset).hexdigest(),
        "corpus_sha256": hashlib.sha256("\n".join(contents).encode()).hexdigest(),
        "seed": random_seed,
        "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
        "embedding_revision": MODEL_REVISION,
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "packages": {name: version(name) for name in (
            "torch", "sentence-transformers", "qdrant-client", "rank-bm25"
        )},
        "k": K,
        "packing_budget": BUDGET,
        "output_reserve": OUTPUT,
        "provider_calls": 0,
        "failures": 0,
        "elapsed_seconds": perf_counter() - start,
        **{key: largest[key] for key in (
            "record_count", "rows", "retrieval_p50", "retrieval_p95", "retrieval_p99",
            "first_query_seconds", "disk_bytes",
        )},
        "scales": scales,
    }
