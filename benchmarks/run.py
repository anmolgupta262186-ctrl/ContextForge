"""Isolated retrieval stress and paired local answer evaluations."""

import argparse
import hashlib
import json
import math
import os
import random
import resource
import tempfile
import time
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from contextforge.budget import LIMIT, OUTPUT, estimate, messages, pack
from contextforge.index import MODEL_REVISION, Index
from contextforge.memory import enqueue, now
from contextforge.retrieval import retrieve
from contextforge.storage import Database
from contextforge.workflow import Workflow

from .rubric import known_values

DATA = Path(__file__).with_name("scenarios.json")
STRATEGIES = ("full_history", "sliding_window", "semantic", "hybrid", "contextforge")


def seed(database, contents):
    stamp = now()
    ids = [
        str(uuid5(NAMESPACE_URL, "contextforge-fixture:" + text)) for text in contents
    ]
    with database.connect() as db:
        db.execute("INSERT INTO workspaces VALUES('evaluation')")
        db.executemany(
            """INSERT INTO memories(id,workspace,content,kind,subject,attribute,importance,status,
            version,created,updated) VALUES(?,'evaluation',?,'fact','','',0.5,'active',1,?,?)""",
            [(key, text, stamp, stamp) for key, text in zip(ids, contents)],
        )
        for key in ids:
            enqueue(db, "evaluation", key, 1)
    return ids


def percentile(values, p):
    return sorted(values)[max(0, math.ceil(len(values) * p) - 1)] if values else None


def run(suite, live=True, model=None):
    spec = json.loads(DATA.read_text())
    rng = random.Random(spec["seed"])
    questions = spec["heldout"]
    distractors = [
        f"Shipment {i:05d} was checked at station {rng.randrange(1000):03d} during the morning inspection."
        for i in range(10000 if suite == "stress-10k" else 24)
    ]
    if suite == "stress-10k":
        contents = distractors
        questions = [
            (f"Where was shipment {i:05d} checked?", contents[i], "")
            for i in rng.sample(range(10000), 20)
        ]
    else:
        contents = [q[1] for q in questions] + distractors
    model = model or os.getenv("CONTEXTFORGE_MODEL", "llama3.2:3b")
    report = {
        "suite": suite,
        "seed": spec["seed"],
        "dataset_sha256": hashlib.sha256(DATA.read_bytes()).hexdigest(),
        "dataset_version": spec["version"],
        "model": model,
        "embedding_revision": MODEL_REVISION,
        "k": 10,
        "equal_budget": 512,
        "output_cap": OUTPUT,
        "record_count": len(contents),
        "rows": [],
        "failures": 0,
        "cost": "Local Ollama; no metered API fee. Electricity and hardware excluded.",
        "ingestion": "Pre-labeled explicit memories; extraction costs excluded.",
        "answer_rubric": "Required whole values; reject explicit negation and uncertainty.",
    }
    if live and suite == "heldout":
        import httpx

        tags = (
            httpx.get("http://127.0.0.1:11434/api/tags", timeout=10)
            .raise_for_status()
            .json()["models"]
        )
        report["model_digest"] = next(
            (m["digest"] for m in tags if m["name"] == model), None
        )
    started = time.monotonic()
    cpu = time.process_time()
    from .resources import ollama_processes

    initial_provider = ollama_processes()
    sampled_provider_rss = []
    with tempfile.TemporaryDirectory() as directory:
        database = Database(directory)
        index = Index(directory, database)
        try:
            ids = seed(database, contents)
            index.reconcile()
            report["index_seconds"] = time.monotonic() - started
            llm = Workflow(database, index, model).llm
            elapsed = []
            for query, gold, expected in questions:
                before = time.monotonic()
                candidates = retrieve(database, index, "evaluation", query)
                duration = time.monotonic() - before
                elapsed.append(duration)
                target = ids[contents.index(gold)]
                if suite == "stress-10k":
                    report["rows"].append(
                        {
                            "query": query,
                            "recall_at_10": int(
                                target
                                in [
                                    r["id"]
                                    for r in candidates
                                    if r["reason"] == "candidate"
                                ][:10]
                            ),
                            "seconds": duration,
                        }
                    )
                    continue
                for mode in ("natural", "equal"):
                    for strategy in STRATEGIES:
                        start = time.monotonic()
                        selected = []
                        if strategy in ("full_history", "sliding_window"):
                            seq = list(zip(ids, contents))
                            if strategy == "sliding_window":
                                seq = seq[-4:]
                            selected = [{"id": k, "content": v} for k, v in seq]
                            prompt = messages(
                                query,
                                [
                                    {"role": "user", "content": r["content"]}
                                    for r in selected
                                ],
                                [],
                            )
                            ranked = [r["id"] for r in selected]
                        else:
                            ordered = retrieve(
                                database, index, "evaluation", query, strategy=strategy
                            )
                            ranked = [
                                r["id"] for r in ordered if r["reason"] == "candidate"
                            ]
                            prompt, trace = pack(
                                query,
                                [],
                                ordered,
                                512 if mode == "equal" else 4096,
                                fixed_budget=mode == "equal"
                                or strategy != "contextforge",
                            )
                            selected = [
                                r
                                for r in trace["candidates"]
                                if r["reason"] == "selected"
                            ]
                        context = estimate(prompt) - estimate(messages(query, [], []))
                        row = {
                            "query": query,
                            "mode": mode,
                            "strategy": strategy,
                            "input_estimate": estimate(prompt),
                            "recall_at_10": int(target in ranked[:10]),
                            "precision_at_10": int(target in ranked[:10]) / 10,
                            "packed_recall": int(target in [r["id"] for r in selected]),
                            "status": "offline",
                        }
                        if estimate(prompt) + OUTPUT > LIMIT or (
                            mode == "equal" and context > 512
                        ):
                            row["status"] = "exceeds_budget"
                        elif live:
                            try:
                                generation_start = time.monotonic()
                                result = llm.invoke(prompt)
                                generation = time.monotonic() - generation_start
                                if (
                                    not isinstance(result.content, str)
                                    or not result.content.strip()
                                ):
                                    raise RuntimeError("Empty provider response")
                            except Exception:
                                row["status"] = "provider_error"
                                report["failures"] += 1
                            else:
                                sampled_provider_rss.append(
                                    sum(
                                        p["rss_bytes"]
                                        for p in ollama_processes().values()
                                    )
                                )
                                rubric = known_values(expected).assess(result.content)
                                row.update(
                                    status="ok",
                                    answer=result.content,
                                    supported_answer=int(
                                        rubric["correct"] and row["packed_recall"]
                                    ),
                                    usage=result.usage_metadata,
                                    generation_seconds=generation,
                                    **rubric,
                                )
                        row["seconds"] = time.monotonic() - start
                        report["rows"].append(row)
            report.update(
                first_query_seconds=elapsed[0],
                retrieval_p50=percentile(elapsed, 0.5),
                retrieval_p95=percentile(elapsed, 0.95),
                disk_bytes=sum(
                    p.stat().st_size for p in Path(directory).rglob("*") if p.is_file()
                ),
            )
        finally:
            index.client.close()
    report.update(
        cpu_seconds=time.process_time() - cpu,
        elapsed_seconds=time.monotonic() - started,
        process_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    )
    if live and suite == "heldout":
        final_provider = ollama_processes()
        report["ollama_cpu_seconds_observed"] = (
            sum(
                p["cpu_seconds"] - initial_provider.get(k, {}).get("cpu_seconds", 0)
                for k, p in final_provider.items()
            )
            if final_provider
            else None
        )
        report["ollama_max_sampled_rss_bytes"] = (
            max(sampled_provider_rss, default=None) or None
        )
    if suite == "heldout":
        from .metrics import summarize

        report["summary"] = summarize(report["rows"])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite", choices=["heldout", "stress-10k"], required=True)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args.suite, not args.offline), indent=2))
