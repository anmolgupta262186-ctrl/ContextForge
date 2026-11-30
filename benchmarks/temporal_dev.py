"""Paired, development-only temporal retrieval and optional local Ollama evaluation."""

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from benchmarks.rubric import Rubric, known_values, literal
from contextforge.budget import estimate, pack
from contextforge.index import Index
from contextforge.memory import Fact, create, records
from contextforge.retrieval import retrieve
from contextforge.storage import Database
from contextforge.temporal import stamp
from contextforge.workflow import Workflow

CLOCK = datetime(2026, 11, 30, 23, tzinfo=UTC)
REPEATS = 7
CAP = 512
CASES = (
    ("changing-preference", "What is my current beverage preference?",
     ("oolong",), ("hibiscus",), known_values("oolong", forbidden=(literal("hibiscus"),))),
    ("historical-recall", "What beverage did I prefer in January 2025?",
     ("hibiscus",), ("oolong",), known_values("hibiscus", forbidden=(literal("oolong"),))),
    ("ambiguous-date", "What beverage did I prefer in January?",
     (), (), Rubric((r"don't know|do not know|which year|what year|specify.{0,20}year",),
                   (literal("oolong"), literal("hibiscus")))),
    ("ambiguous-correction", "Where do I live now?",
     ("valencia",), ("porto",), known_values("valencia", forbidden=(literal("porto"),))),
    ("expiration", "What is my current training goal?",
     ("rowing",), ("fencing",), known_values("rowing", forbidden=(literal("fencing"),))),
    ("compound-periods", "What beverage did I prefer in January 2025, and what beverage do I prefer now?",
     ("hibiscus", "oolong"), (),
     Rubric((r"(?:january[^.!?;]*hibiscus|hibiscus[^.!?;]*january)",
             r"(?:now[^.!?;]*oolong|oolong[^.!?;]*now|current\w*[^.!?;]*oolong)"),
            (r"don't know",))),
)
SEED = (
    ("beverage preference", "I prefer hibiscus tea since 2025-01-01.", {}),
    ("beverage preference", "I switched to oolong tea on 2025-02-01.", {}),
    ("residence", "I live in Valencia.", {}),
    ("residence", "I moved to Porto sometime.", {}),
    ("training goal", "My training goal is fencing.",
     {"valid_from": "2026-01-01T00:00:00Z", "valid_until": "2026-03-01T00:00:00Z"}),
    ("training goal", "My training goal is rowing since 2026-03-01.", {}),
)


def seed(database):
    with database.connect() as db:
        db.executemany("INSERT INTO workspaces VALUES (?)", [("development",), ("extraction",)])
        with patch("contextforge.memory.now", return_value="2026-01-15T00:00:00.000000+00:00"):
            attribute, content, fields = SEED[4]
            create(db, "development", Fact(content=content, subject="user", attribute=attribute, **fields))
        with patch("contextforge.memory.now", return_value=stamp(CLOCK)):
            for i, (attribute, content, fields) in enumerate(SEED):
                if i != 4:
                    create(db, "development", Fact(
                        content=content, subject="user", attribute=attribute, **fields
                    ))


def extraction_probe(flow):
    stages = []
    for message in (
        "I live in Lisbon since 2024-08-01.",
        "I moved to Turin on 2025-10-01.",
        "I moved to Ghent sometime.",
        "Where did I live in September 2024?",
    ):
        state = flow.graph.invoke({"workspace": "extraction", "query": message, "cap": CAP})
        stages.append({
            "message": message, "facts": len(state["facts"]), "warnings": state["warnings"],
            "answer": state["answer"], "usage": state["usage"],
        })
    with flow.db.connect() as db:
        stored = records(db, "extraction")
    outcomes = {row["content"]: row["status"] for row in stored}
    passed = (
        outcomes == {
            "I live in Lisbon since 2024-08-01.": "superseded",
            "I moved to Turin on 2025-10-01.": "active",
            "I moved to Ghent sometime.": "review",
        }
        and all(row["source"] for row in stored)
        and known_values("lisbon", forbidden=(literal("turin"), literal("ghent")))
        .assess(stages[-1]["answer"])["correct"]
    )
    return {"passed": bool(passed), "statuses": outcomes, "stages": stages}


def run(directory, live):
    database = Database(directory)
    seed(database)
    index = Index(directory, database)
    model = os.getenv("CONTEXTFORGE_MODEL", "llama3.2:3b")
    flow = Workflow(database, index, model) if live else None
    rows = []
    try:
        index.reconcile()
        for offset, (name, query, expected, stale, rubric) in enumerate(CASES):
            paired = {mode: [] for mode in ("baseline", "temporal")}
            outcomes = {}
            for trial in range(REPEATS + 1):
                modes = ("baseline", "temporal")[::(-1 if (offset + trial) % 2 else 1)]
                for mode in modes:
                    temporal = mode == "temporal"
                    started = perf_counter()
                    candidates = retrieve(database, index, "development", query, clock=CLOCK, temporal=temporal)
                    if trial:
                        paired[mode].append((perf_counter() - started) * 1000)
                    outcomes[mode] = candidates
            for mode in paired if not offset % 2 else reversed(paired):
                candidates = outcomes[mode]
                top = [row for row in candidates if row["reason"] == "candidate"][:10]
                prompt, trace = pack(query, [], candidates, CAP, fixed_budget=True, temporal=mode == "temporal")
                values = [row["content"] for row in top]
                expected_hits = sum(any(value in text.casefold() for text in values) for value in expected)
                has_stale = any(value in text.casefold() for text in values for value in stale)
                row = {
                    "case": name, "mode": mode, "query": query, "expected": expected, "stale": stale,
                    "top10": values, "expected_hits": expected_hits, "has_stale": has_stale,
                    "retrieval_ms": paired[mode], "input_estimate": estimate(prompt),
                    "selected": [r["content"] for r in trace["candidates"] if r["reason"] == "selected"],
                }
                if flow:
                    response = flow.llm.invoke(prompt)
                    row.update(answer=response.content, usage=response.usage_metadata, rubric=rubric.assess(response.content))
                rows.append(row)
        probe = extraction_probe(flow) if flow else None
    finally:
        index.client.close()
    summary = {}
    for mode in ("baseline", "temporal"):
        group = [r for r in rows if r["mode"] == mode]
        summary[mode] = {
            "labeled_hits_at_10": sum(r["expected_hits"] for r in group),
            "query_stale_at_10": sum(r["has_stale"] for r in group),
            "query_count": len(group),
            "retrieval_p50_ms": median(t for row in group for t in row["retrieval_ms"]),
            "input_estimate": sum(r["input_estimate"] for r in group),
        }
        if live:
            summary[mode].update(
                correct=sum(r["rubric"]["correct"] for r in group),
                input_tokens=sum(r["usage"]["input_tokens"] for r in group),
                output_tokens=sum(r["usage"]["output_tokens"] for r in group),
            )
    return {"clock": stamp(CLOCK), "model": model if live else None, "cap": CAP,
            "summary": summary, "rows": rows, "extraction_probe": probe}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="contextforge-temporal-") as directory:
        result = run(directory, args.live)
    if args.output:
        args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result["summary"], indent=2))
    if args.live:
        print("Ollama extraction and historical recall:", result["extraction_probe"]["passed"])


if __name__ == "__main__":
    main()
