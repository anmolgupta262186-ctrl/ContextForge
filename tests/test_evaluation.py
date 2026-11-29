from benchmarks.metrics import summarize
from benchmarks.rubric import known_values


def test_answer_rubric_rejects_partial_matches_negations_and_contradictions():
    rubric = known_values("Halifax", "ochre", forbidden=(r"\bflamingo_sentinel\b",))
    assert rubric.assess("Halifax. The frame is ochre.")["correct"]
    assert not rubric.assess("Halifaxian. The frame is ochre.")["correct"]
    assert not rubric.assess("Halifax.")["correct"]
    assert not rubric.assess("Halifax. The frame is not ochre.")["consistent"]
    assert not rubric.assess("I don't remember, but the studio is in Halifax and the frame is ochre.")["correct"]
    assert not rubric.assess("Halifax. The frame is ochre. FLAMINGO_SENTINEL.")["correct"]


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
