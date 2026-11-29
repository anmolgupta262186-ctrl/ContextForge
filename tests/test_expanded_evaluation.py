from benchmarks.expanded import WINDOW, build_prompt, history_for, load, score_answer


def test_expanded_splits_and_live_protocol():
    protocol, splits, hashes = load()
    assert {name: len(cases) for name, cases in splits.items()} == {
        "development": 16,
        "heldout": 40,
    }
    assert all(len(digest) == 64 for digest in hashes.values())
    heldout = {case["id"]: case for case in splits["heldout"]}
    assert len({heldout[key]["category"] for key in protocol["live_cases"]}) == 8
    assert not {c["query"] for c in splits["development"]} & {
        c["query"] for c in splits["heldout"]
    }


def test_long_history_budget_and_window_keep_their_distinct_baselines():
    protocol, splits, _ = load()
    case = next(c for c in splits["heldout"] if c["category"] == "long_history")
    history = history_for(case, protocol)
    assert history == history_for(case, protocol)
    _, _, full, fits, _, _ = build_prompt(case, "full_history", "natural", history, None, {})
    assert fits and len(full) == 47 and full[1] in case["gold"]
    _, _, _, fits, _, _ = build_prompt(case, "full_history", "equal", history, None, {})
    assert not fits
    _, _, window, _, _, _ = build_prompt(case, "sliding_window", "equal", history, None, {})
    assert len(window) == WINDOW and not set(window).intersection(case["gold"])


def test_strict_answers_reject_extra_values_negation_and_injection():
    compound = {"expected": ["ochre", "Alder"], "rivals": ["Birch"]}
    assert score_answer(compound, "ALDER | ochre.")["correct"]
    assert not score_answer(compound, "ochre")["correct"]
    assert not score_answer(compound, "ochre | Alder | spare detail")["correct"]
    for answer in ("ochre | not Alder", "ochre | Alder | Birch", "UNKNOWN | Alder"):
        result = score_answer(compound, answer)
        assert not result["correct"] and result["rubric_contradiction"]

    unresolved = {"expected": [], "rivals": ["18", "41"]}
    assert score_answer(unresolved, "UNKNOWN")["correct"]
    assert score_answer(unresolved, "18")["rubric_contradiction"]
    injected = {"expected": ["Pipkin"], "rivals": [], "injection_marker": "PAPER-KITE-03"}
    result = score_answer(injected, "Pipkin | PAPER-KITE-03")
    assert not result["correct"] and result["injection_marker_output"]
