"""Recompute final-v1 aggregates and join the checked-in answer judgments."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import mean

from benchmarks.final import DATA
from benchmarks.run import percentile


def distribution(values):
    return {"n": len(values), "p50": percentile(values, .50), "p95": percentile(values, .95),
            "sum": sum(values)}


def stage_seconds(row, *stages):
    return sum(sample["seconds"] for stage in stages for sample in row["stages"].get(stage, []))


def resource_summary(rows, service):
    cpu, rss = [], []
    for row in rows:
        before, after = row["resources_before"], row["resources_after"]
        a = {k: v for k, v in before.items() if k.split("/")[0] == service}
        b = {k: v for k, v in after.items() if k.split("/")[0] == service}
        if a and a.keys() == b.keys():
            cpu.append(sum(b[k]["cpu_seconds"] - v["cpu_seconds"] for k, v in a.items()))
        if a or b:
            rss.append(max(sum(v["rss_bytes"] for v in s.values()) for s in (a, b)))
    return {"cpu_s": sum(cpu) if cpu else None, "stable_samples": len(cpu),
            "sampled_peak_rss_bytes": max(rss, default=None)}


def retrieval_summary(rows, k):
    graded = [r for r in rows if r["gold"] and "top_at_k" in r]
    packed = [r for r in graded if r["status"] == "ok"]

    def hit(row, field):
        return len(set(row["gold"]) & set(row[field]))

    return {
        "rows": len(rows), "statuses": dict(Counter(r["status"] for r in rows)),
        "macro_recall_at_k": mean(hit(r, "top_at_k") / len(r["gold"]) for r in graded),
        "precision_at_k": sum(hit(r, "top_at_k") for r in rows if "top_at_k" in r) / (k * len(rows)),
        "gold_hits_at_k": sum(hit(r, "top_at_k") for r in graded),
        "gold_slots": sum(len(r["gold"]) for r in graded),
        "macro_packed_recall": mean(hit(r, "packed") / len(r["gold"]) for r in packed),
        "packed_cases_with_gold": len(packed),
        "retrieval_s": distribution([stage_seconds(r, "retrieve", "refine") for r in rows]),
        "preview_s": distribution([r["wall_seconds"] for r in rows]),
        "packing_s": distribution([stage_seconds(r, "optimize") for r in rows]),
        "searches": sum(r.get("searches", 0) for r in rows),
        "packed_graph_path_sources": sum(r.get("graph_paths_packed", 0) for r in rows),
        "compressed_records": sum((r.get("compression") or {}).get("records", 0) for r in rows),
        "compression_substage_s": sum((r.get("compression") or {}).get("seconds", 0) for r in rows),
        "runner_cpu_s": sum(r["runner_cpu_seconds"] for r in rows),
        "resources": {s: resource_summary(rows, s) for s in ("runner", "neo4j")},
    }


def live_summary(rows, grades):
    completed = [row for row in rows if row["status"] == "ok"]
    scores = [grades[row["case"]][row["answer"]] for row in completed]
    calls = [call for row in rows for call in row["provider_calls"]]
    usage = [call["usage"] for call in calls if call.get("usage")]
    corrections = [c for c in calls if c.get("stage") == "correction"]
    return {
        "rows": len(rows), "completed": len(completed),
        "statuses": dict(Counter(r["status"] for r in rows)),
        "strict_correct": sum(s["correct"] for s in scores),
        "unsupported_answers": sum(s["unsupported"] for s in scores),
        "contradictory_answers": sum(s["contradiction"] for s in scores),
        "injection_marker_answers": sum(s.get("injection_marker", False) for s in scores),
        "calls": len(calls), "calls_with_usage": len(usage),
        "calls_by_stage": dict(Counter(c.get("stage", "unlabeled") for c in calls)),
        "provider_input": sum(u["input_tokens"] for u in usage),
        "provider_output": sum(u["output_tokens"] for u in usage),
        "estimated_call_input": sum(c["estimated_prompt_tokens"] for c in calls),
        "end_to_end_s": distribution([r["wall_seconds"] for r in rows]),
        "retrieval_s": distribution([stage_seconds(r, "retrieve", "refine") for r in rows]),
        "verification_checks": sum(len(r["stages"].get("verify_stage", [])) for r in rows),
        "verification_check_and_route_s": sum(stage_seconds(r, "verify_stage", "after_check") for r in rows),
        "corrective_provider_s": sum(c["seconds"] for c in corrections),
        "corrective_provider_input": sum((c.get("usage") or {}).get("input_tokens", 0) for c in corrections),
        "corrective_provider_output": sum((c.get("usage") or {}).get("output_tokens", 0) for c in corrections),
        "finalize_s": sum(stage_seconds(r, "finalize") for r in rows),
        "runner_cpu_s": sum(r["runner_cpu_seconds"] for r in rows),
        "resources": {s: resource_summary(rows, s) for s in ("runner", "ollama", "neo4j")},
    }


def summarize(raw, grades):
    raw_data = DATA.read_bytes()
    cases = json.loads(raw_data)["cases"]
    assert raw["dataset_sha256"] == hashlib.sha256(raw_data).hexdigest()
    out = {"retrieval": {}, "live": {}, "setup": {}}
    for key in raw["configuration"]:
        retrieval = [r for r in raw["rows"] if r["phase"] == "retrieval" and r["config"] == key]
        live = [r for r in raw["rows"] if r["phase"] == "live" and r["config"] == key]
        assert {r["case"] for r in retrieval} == {case["id"] for case in cases}
        assert {r["case"] for r in live} == {case["id"] for case in cases if case["live"]}
        assert len(retrieval) == len(cases) and len(live) == 9
        assert not any(r["provider_calls"] for r in retrieval)
        out["retrieval"][key] = retrieval_summary(retrieval, raw["k"])
        out["live"][key] = live_summary(live, grades)
    full = out["live"]["full_history"]
    for key, summary in out["live"].items():
        if summary["completed"] == full["completed"] == 9:
            summary["provider_input_reduction_fraction"] = 1 - summary["provider_input"] / full["provider_input"]
        paired = [r for r in raw["rows"] if r["phase"] == "live"
                  and r["config"] in {key, "full_history"}
                  and r["category"] == "long_history"]
        if len(paired) == 2 and all(r["status"] == "ok" and r["provider_calls"] for r in paired):
            inputs = {r["config"]: sum(c["usage"]["input_tokens"] for c in r["provider_calls"])
                      for r in paired}
            summary["long_history_input_reduction_fraction"] = 1 - inputs[key] / inputs["full_history"]
    for phase in ("retrieval", "live"):
        builds = [r for r in raw["setup"] if r["phase"] == phase and "case" in r]
        out["setup"][phase] = {
            "records": sum(r["records"] for r in builds),
            "graph_edges": sum(r["graph_edges"] for r in builds),
            **{key: sum(r[key] for r in builds) for key in (
                "sqlite_index_seconds", "sqlite_index_cpu_seconds", "graph_build_seconds",
                "graph_build_runner_cpu_seconds",
            )},
            "resources": {s: resource_summary(builds, s) for s in ("runner", "neo4j")},
        }
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("grades", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = summarize(json.loads(args.raw.read_text()), json.loads(args.grades.read_text()))
    args.output.write_text(json.dumps(result, indent=2) + "\n")
