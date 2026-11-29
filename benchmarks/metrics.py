from statistics import mean, median


def summarize(rows):
    """Eligible paired measurements. Missing answers remain visible in the denominator."""
    summary = {}
    for mode in ("natural", "equal"):
        baseline = {
            r["query"]: r
            for r in rows
            if r["strategy"] == "full_history"
            and r["mode"] == mode
            and r["status"] == "ok"
        }
        for strategy in sorted({r["strategy"] for r in rows}):
            group = [r for r in rows if r["mode"] == mode and r["strategy"] == strategy]
            eligible = [r for r in group if r["status"] != "exceeds_budget"]
            ok = [r for r in eligible if r["status"] == "ok"]
            consistency = [r["consistent"] for r in ok if "consistent" in r]
            paired = [
                r
                for r in ok
                if r["query"] in baseline
                and r.get("usage")
                and baseline[r["query"]].get("usage")
            ]
            input_baseline = sum(
                baseline[r["query"]]["usage"]["input_tokens"] for r in paired
            )
            times = sorted(r["seconds"] for r in eligible)
            summary[f"{mode}/{strategy}"] = {
                "total": len(group),
                "eligible": len(eligible),
                "successful": len(ok),
                "paired_count": len(paired),
                "recall_at_10": mean(r["recall_at_10"] for r in eligible)
                if eligible
                else None,
                "precision_at_10": mean(r["precision_at_10"] for r in eligible)
                if eligible
                else None,
                "packed_recall": mean(r["packed_recall"] for r in eligible)
                if eligible
                else None,
                "accuracy": sum(r["correct"] for r in ok) / len(eligible)
                if eligible
                else None,
                "answer_consistency": mean(consistency) if consistency else None,
                "answer_supported_proxy": mean(r["supported_answer"] for r in ok)
                if ok
                else None,
                "paired_accuracy_delta": mean(
                    r["correct"] - baseline[r["query"]]["correct"] for r in paired
                )
                if paired
                else None,
                "paired_input_reduction": 1
                - sum(r["usage"]["input_tokens"] for r in paired) / input_baseline
                if input_baseline
                else None,
                "p50_seconds": median(times) if times else None,
                "p95_seconds": times[(95 * len(times) + 99) // 100 - 1]
                if times
                else None,
            }
    return summary
