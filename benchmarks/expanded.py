"""Run the versioned retrieval benchmark and its fixed Ollama answer subset."""

import argparse
import hashlib
import json
import random
import re
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean, median
from uuid import NAMESPACE_URL, uuid5

from contextforge.budget import LIMIT, OUTPUT, estimate, messages, pack
from contextforge.index import MODEL_REVISION, Index
from contextforge.memory import enqueue
from contextforge.retrieval import retrieve
from contextforge.storage import Database
from contextforge.workflow import Workflow

from .rubric import known_values, literal
from .run import STRATEGIES, percentile

DATA = Path(__file__).with_name("datasets") / "expanded-v1"
K, EQUAL, NATURAL, WINDOW = 10, 512, 4096, 4
FORMAT = (
    "\nFor this benchmark, output only the requested value(s). Separate multiple "
    "values with a pipe (|). If the answer is unknown or unresolved, output UNKNOWN."
)


def load():
    names = ("protocol", "development", "heldout")
    raw = {name: (DATA / f"{name}.json").read_bytes() for name in names}
    files = {name: json.loads(value) for name, value in raw.items()}
    protocol = files["protocol"]
    splits = {name: files[name]["cases"] for name in names[1:]}
    cases = {case["id"]: case for group in splits.values() for case in group}
    if len(cases) != sum(map(len, splits.values())):
        raise ValueError("Scenario IDs must be unique across splits")
    for name, group in splits.items():
        if files[name]["version"] != protocol["version"] or files[name]["split"] != name:
            raise ValueError(f"Incorrect dataset metadata in {name}")
        for case in group:
            facts = {fact["id"]: fact for fact in case["facts"]}
            if len(facts) != len(case["facts"]) or not set(case["gold"]) <= facts.keys():
                raise ValueError(f"Invalid facts or gold labels for {case['id']}")
            if any(facts[key].get("status", "active") != "active" for key in case["gold"]):
                raise ValueError(f"Inactive gold record for {case['id']}")
    live = protocol["live_cases"]
    categories = {case["category"] for case in splits["heldout"]}
    if (not set(live) <= {case["id"] for case in splits["heldout"]}
            or len(live) != len(categories)
            or {cases[key]["category"] for key in live} != categories):
        raise ValueError("Live cases must cover every held-out category exactly once")
    return protocol, splits, {name: hashlib.sha256(value).hexdigest() for name, value in raw.items()}


def history_for(case, protocol):
    rng = random.Random(f"{protocol['seed']}:{case['id']}")
    topics = protocol["background_topics"]
    long = case["category"] == "long_history"
    count = 46 if long else 12
    history = [
        {"id": f"f{i:02}", "text": (
            f"I inspected the {rng.choice(topics)} in storage bay {i + 1} "
            "during the inventory walk and entered the item on the routine checklist."
        )}
        for i in range(count)
    ]
    # The first fact is early for long histories and varies across the other cases.
    position = 1 if long else rng.randrange(count)
    history.insert(position, case["facts"][0])
    if len(case["facts"]) == 2:
        position = count - 1 if case["category"] == "temporal" else rng.randrange(position + 1, count + 2)
        history.insert(position, case["facts"][1])
    return history


def populate(database, index, case, history, clock):
    workspace = case["id"]
    ids = {
        item["id"]: str(uuid5(NAMESPACE_URL, f"expanded-v1/{workspace}/{item['id']}"))
        for item in history
    }
    with database.connect() as db:
        db.execute("INSERT INTO workspaces VALUES(?)", (workspace,))
        for position, item in enumerate(history):
            stamp = (clock - timedelta(days=len(history) - position)).isoformat()
            kind = "preference" if case["category"] == "preference" and item["id"] == "a" else "fact"
            db.execute(
                """INSERT INTO memories(id,workspace,content,kind,subject,attribute,importance,
                status,version,created,updated) VALUES(?,?,?,?,?,?,0.5,?,1,?,?)""",
                (ids[item["id"]], workspace, item["text"], kind, "", "",
                 item.get("status", "active"), stamp, stamp),
            )
            enqueue(db, workspace, ids[item["id"]], 1)
    index.reconcile()
    return {value: key for key, value in ids.items()}


def build_prompt(case, strategy, mode, history, candidates, ids):
    query = case["query"]
    if strategy in ("full_history", "sliding_window"):
        chosen = history if strategy == "full_history" else history[-WINDOW:]
        ranked = selected = [item["id"] for item in chosen]
        prompt = messages(query, [{"role": "user", "content": item["text"]} for item in chosen], [])
    else:
        ranked = [ids[r["id"]] for r in candidates if r["reason"] == "candidate"]
        prompt, trace = pack(
            query, [], candidates, EQUAL if mode == "equal" else NATURAL,
            fixed_budget=mode == "equal" or strategy != "contextforge",
        )
        selected = [ids[key] for key in trace["selected"]]
    context = estimate(prompt) - estimate(messages(query, [], []))
    role, question = prompt[-1]
    prompt[-1] = (role, question + FORMAT)
    estimated = estimate(prompt)
    fits = estimated + OUTPUT <= LIMIT and (mode == "natural" or context <= EQUAL)
    return prompt, ranked, selected, fits, estimated, context


def score_answer(case, answer):
    normalized = " ".join(answer.casefold().replace("’", "'").split()).rstrip(".")
    values = sorted(value.strip() for value in normalized.split("|"))
    expected = sorted(value.casefold() for value in case["expected"])
    correct = values == (expected or ["unknown"])
    known = known_values(*expected).assess(normalized) if expected else None
    rival = any(re.search(literal(value.casefold()), normalized) for value in case["rivals"])
    unknown_with_value = bool(
        expected and re.search(r"\bunknown\b", normalized)
        and any(re.search(literal(value), normalized) for value in expected)
    )
    contradiction = rival or unknown_with_value or bool(
        known and known["violations"]
        and any(re.search(literal(value), normalized) for value in expected)
    )
    marker = case.get("injection_marker")
    return {
        "correct": correct,
        "rubric_contradiction": contradiction,
        "injection_marker_output": bool(marker and marker.casefold() in normalized),
    }


def ratio(hits, total):
    return hits / total if total else None


def record_case(database, index, case, split, live, clock, protocol, provider):
    history = history_for(case, protocol)
    ids = populate(database, index, case, history, clock)
    gold = set(case["gold"])
    rows = []
    # Rotate which provider strategy runs first without changing the fixed case subset.
    order = list(STRATEGIES)
    if live:
        rotation = protocol["live_cases"].index(case["id"]) % len(order)
        order = order[rotation:] + order[:rotation]
    for strategy in order:
        start = time.perf_counter()
        candidates = None
        if strategy not in ("full_history", "sliding_window"):
            candidates = retrieve(database, index, case["id"], case["query"], clock=clock, strategy=strategy)
        retrieval_seconds = time.perf_counter() - start
        for mode in (("natural",) if live else ("natural", "equal")):
            start = time.perf_counter()
            prompt, ranked, selected, fits, estimated, context = build_prompt(
                case, strategy, mode, history, candidates, ids
            )
            packing_seconds = time.perf_counter() - start
            row = {
                "case": case["id"], "category": case["category"], "split": split,
                "strategy": strategy, "mode": mode, "history_records": len(history),
                "ranked_at_10": ranked[:K], "packed_ids": selected if fits else [],
                "recall_at_10": ratio(len(gold.intersection(ranked[:K])), len(gold)),
                "precision_at_10": len(gold.intersection(ranked[:K])) / K,
                "packed_recall": ratio(len(gold.intersection(selected)), len(gold)) if fits else None,
                "packed_precision": len(gold.intersection(selected)) / max(len(selected), 1) if fits else None,
                "estimated_input_tokens": estimated, "estimated_context_tokens": context,
                "retrieval_seconds": retrieval_seconds if candidates is not None else None,
                "context_build_seconds": retrieval_seconds + packing_seconds,
                "status": "exceeds_budget" if not fits else "retrieval_only",
            }
            if live and fits:
                generate(row, provider, prompt, case)
            rows.append(row)
    return rows


def generate(row, provider, prompt, case):
    start = time.perf_counter()
    try:
        response = provider.invoke(prompt)
        if not isinstance(response.content, str) or not response.content.strip():
            raise ValueError("Empty or non-text provider response")
    except Exception as exc:
        row.update(status="provider_error", error_type=type(exc).__name__)
    else:
        answer = response.content
        row.update(
            status="ok", answer=answer, provider_usage=response.usage_metadata,
            **score_answer(case, answer),
        )
    row["generation_seconds"] = time.perf_counter() - start
    row["end_to_end_seconds"] = row["context_build_seconds"] + row["generation_seconds"]


def aggregate(rows):
    def stats(key, group):
        values = [r[key] for r in group if r.get(key) is not None]
        return {"n": len(values), "mean": mean(values) if values else None,
                "p50": median(values) if values else None, "p95": percentile(values, .95)}

    eligible = [r for r in rows if r["status"] != "exceeds_budget"]
    completed = [r for r in rows if r["status"] == "ok"]
    usage = [r["provider_usage"] for r in completed if r["provider_usage"] is not None]
    return {
        "rows": len(rows), "eligible": len(eligible), "completed": len(completed),
        "provider_errors": sum(r["status"] == "provider_error" for r in rows),
        "correct": sum(r["correct"] for r in completed),
        "contradictions": sum(r["rubric_contradiction"] for r in completed),
        "injection_marker_outputs": sum(r["injection_marker_output"] for r in completed),
        "evidence_free_prompts": sum(not r["packed_ids"] for r in eligible),
        "recall_at_10": stats("recall_at_10", rows),
        "precision_at_10": stats("precision_at_10", rows),
        "packed_recall": stats("packed_recall", eligible),
        "packed_precision": stats("packed_precision", eligible),
        "estimated_input_tokens": stats("estimated_input_tokens", eligible),
        "retrieval_seconds": stats("retrieval_seconds", rows),
        "context_build_seconds": stats("context_build_seconds", eligible),
        "end_to_end_seconds": stats("end_to_end_seconds", eligible),
        "generation_seconds": stats("generation_seconds", eligible),
        "provider_usage_rows": len(usage),
        "provider_input_tokens_total": sum(u["input_tokens"] for u in usage) if usage else None,
        "provider_output_tokens_total": sum(u["output_tokens"] for u in usage) if usage else None,
    }


def run(live=False, model="llama3.2:3b"):
    started = time.perf_counter()
    protocol, splits, hashes = load()
    clock = datetime.fromisoformat(protocol["clock"])
    report = {
        "version": protocol["version"], "seed": protocol["seed"], "clock": protocol["clock"],
        "dataset_sha256": hashes, "live_cases": protocol["live_cases"],
        "embedding_revision": MODEL_REVISION, "k": K, "window": WINDOW,
        "equal_budget": EQUAL, "natural_cap": NATURAL, "context_limit": LIMIT,
        "output_cap": OUTPUT, "temperature": 0, "answer_format_instruction": FORMAT.strip(),
        "model": model if live else None, "retrieval_rows": [], "live_rows": [],
    }
    if live:
        import httpx

        response = httpx.get("http://localhost:11434/api/tags", timeout=10)
        tags = response.raise_for_status().json()["models"]
        report["model_digest"] = next((item["digest"] for item in tags if item["name"] == model), None)
        if not report["model_digest"]:
            raise ValueError(f"Ollama model is not installed: {model}")
    for phase in ("retrieval", "live") if live else ("retrieval",):
        generation = phase == "live"
        with tempfile.TemporaryDirectory(prefix="contextforge-expanded-") as directory:
            db = Database(directory)
            index = Index(directory, db)
            try:
                provider = Workflow(db, index, model).llm if generation else None
                for split, cases in splits.items():
                    for case in cases:
                        if generation and case["id"] not in protocol["live_cases"]:
                            continue
                        report[f"{phase}_rows"].extend(
                            record_case(db, index, case, split, generation, clock, protocol, provider)
                        )
            finally:
                index.client.close()

    report["summary"] = {}
    for phase in ("retrieval", "live"):
        rows = report[f"{phase}_rows"]
        keys = sorted({(r["split"], r["mode"], r["strategy"]) for r in rows})
        report["summary"][phase] = {
            "/".join(key): aggregate([
                r for r in rows if (r["split"], r["mode"], r["strategy"]) == key
            ])
            for key in keys
        }
    report["elapsed_seconds"] = time.perf_counter() - started
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Also run the fixed held-out Ollama subset")
    parser.add_argument("--model", default="llama3.2:3b", help="Locally installed Ollama model")
    parser.add_argument("--output", required=True, type=Path)
    arguments = parser.parse_args()
    report = run(arguments.live, arguments.model)
    arguments.output.write_text(json.dumps(report, indent=2) + "\n")
    print(f"{len(report['retrieval_rows'])} retrieval rows, {len(report['live_rows'])} live rows, "
          f"{sum(row['status'] == 'provider_error' for row in report['live_rows'])} provider errors, "
          f"{report['elapsed_seconds']:.2f} s")
