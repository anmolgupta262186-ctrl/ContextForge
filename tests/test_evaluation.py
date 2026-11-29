from benchmarks.metrics import summarize


def test_ineligible_baseline_and_provider_failure():
    rows = [
        dict(
            query="q",
            mode="natural",
            strategy="full_history",
            status="exceeds_budget",
            seconds=0,
        ),
        dict(
            query="q",
            mode="natural",
            strategy="contextforge",
            status="provider_error",
            recall_at_10=1,
            precision_at_10=0.1,
            packed_recall=1,
            seconds=0.1,
        ),
    ]
    summary = summarize(rows)["natural/contextforge"]
    assert summary["eligible"] == 1 and summary["successful"] == 0
    assert summary["paired_input_reduction"] is None
