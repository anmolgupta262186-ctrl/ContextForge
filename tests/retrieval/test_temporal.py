from datetime import UTC, datetime
from unittest.mock import patch

import pytest

from contextforge import conversations
from contextforge.budget import pack
from contextforge.memory import Fact, create, delete, edit, one, public_record
from contextforge.retrieval import retrieve
from contextforge.temporal import fact_timing, query_period, stamp

JAN = "2025-01-01T00:00:00Z"
FEB = "2025-02-01T00:00:00Z"
CLOCK = datetime(2026, 11, 30, tzinfo=UTC)


def fact(text, *, attribute="beverage preference", **kwargs):
    return Fact(content=text, kind="preference", subject="user", attribute=attribute, **kwargs)


def selected(database, index, query, clock=CLOCK, **kwargs):
    return [
        row for row in retrieve(database, index, "alice", query, clock=clock, **kwargs)
        if row["reason"] == "candidate"
    ]


def test_compound_recall_change_provenance_and_archive_cleanup(store):
    database, index = store
    with database.connect() as db:
        conversation = conversations.create(db, "alice")
        source = conversations.append(db, "alice", conversation, "user", "Tea preference")
        old = create(db, "alice", fact("I prefer mint tea since 2025-01-01."), source)
        new = create(db, "alice", fact("I switched to coffee on 2025-02-01."))
        create(db, "bob", fact("I preferred private cocoa in January 2025."))
        stored = one(db, "alice", old["id"])
        assert stored["status"] == "superseded"
        assert stored["source"] == source
        assert datetime.fromisoformat(stored["valid_until"]) == datetime.fromisoformat(FEB)
        assert datetime.fromisoformat(stored["valid_from"]) == datetime.fromisoformat(JAN)
        assert stored["created"] == old["created"]
        assert db.execute("SELECT reason FROM revisions WHERE memory=?", (old["id"],)).fetchone()[0] == "superseded"
    index.reconcile()
    assert [row["id"] for row in selected(database, index, "What beverage do I prefer now?")] == [new["id"]]
    jan = "What beverage did I prefer in January?"
    first_year = datetime(2025, 12, 1, tzinfo=UTC)
    result, = selected(database, index, jan, clock=first_year)
    assert result["id"] == old["id"]
    assert "matching year 2025" in result["temporal_matches"][0]
    assert result["cosine"] is not None
    assert not selected(database, index, jan, clock=first_year, source=source)

    query = "What beverage did I prefer in January 2025, and what beverage do I prefer now?"
    candidates = selected(database, index, query)
    assert {row["id"] for row in candidates} == {old["id"], new["id"]}
    assert all(len(row["temporal_matches"]) == 1 for row in candidates)
    _, trace = pack(query, [{"role": "assistant", "content": "stale response"}], candidates, 2048, fixed_budget=True)
    assert set(trace["selected"]) == {old["id"], new["id"]}

    with database.connect() as db:
        delete(db, "alice", old["id"])
        assert not db.execute("SELECT 1 FROM revisions WHERE memory=?", (old["id"],)).fetchone()
        assert db.execute("SELECT 1 FROM messages WHERE id=?", (source,)).fetchone()
    assert not selected(database, index, jan, clock=first_year)  # Both SQL and cached BM25 reject stale vectors.
    index.reconcile()
    assert not index.client.retrieve("memories", [old["id"]])


def test_overlap_ambiguity_and_expiry_without_reindex(store):
    database, index = store
    with database.connect() as db:
        with patch("contextforge.memory.now", return_value=stamp(datetime(2025, 1, 7, tzinfo=UTC))):
            expired = create(db, "alice", fact("The studio goal is ceramics.", attribute="goal", valid_from=JAN, valid_until=FEB))
        later = create(db, "alice", fact("My goal is printmaking.", attribute="goal"))
        ambiguous = create(db, "alice", fact("My goal changed in February.", attribute="goal"))
        overlap = create(db, "alice", fact("My studio goal was sculpture in January 2025.", attribute="goal"))
        assert later["status"] == "active"
        assert ambiguous["status"] == overlap["status"] == "review"
        assert (ambiguous["valid_from"], ambiguous["valid_until"]) == (None, None)
        assert public_record(expired, stamp(CLOCK))["temporal_state"] == "expired"
    index.reconcile()
    assert [r["id"] for r in selected(database, index, "What is my current studio goal?")] == [later["id"]]
    assert [r["id"] for r in selected(database, index, "What was my studio goal in January 2025?")] == [expired["id"]]
    with database.connect() as db:
        edit(db, "alice", expired["id"], fact("The studio goal is glasswork.", attribute="goal", valid_from=JAN, valid_until=FEB))
    updated, = selected(database, index, "What was my studio goal in January 2025?")
    assert "glasswork" in updated["content"] and updated["cosine"] is None
    index.reconcile()
    assert selected(database, index, "What was my studio goal in January 2025?")[0]["cosine"] is not None


def test_month_without_year_needs_unique_relevant_evidence(store):
    database, index = store
    with database.connect() as db:
        first = create(db, "alice", fact("I preferred tea in January 2024."))
        assert public_record(first, stamp(CLOCK))["temporal_state"] == "historical"
        create(db, "alice", fact("I preferred cider in January 2025."))
    index.reconcile()
    assert not selected(database, index, "What beverage did I prefer in January?")
    assert not selected(database, index, "What beverage did I prefer on 01/02/2025?")
    assert [r["id"] for r in selected(database, index, "What beverage did I prefer in January 2024?")] == [first["id"]]
    assert query_period("What beverage did I prefer in January last year?").mode == "unresolved"


@pytest.mark.parametrize("text", [
    "I switched to tea recently.",
    "Maybe I now prefer tea.",
    "I preferred tea before January 2025.",
    "I switched to tea in January 2025.",
    "I switched to tea in January.",
    "I switched to tea on 02/03/2025.",
    "I switched to tea on 2025-02-29.",
    "I switched to tea on 2025-2-08.",
    "I switched to tea.",
    "Actually, I prefer tea.",
    "I used to like tea and I now prefer coffee.",
])
def test_no_invented_change_boundary(text):
    assert fact_timing(text, stamp(CLOCK))[:2] == (None, None)
    assert fact_timing(text, stamp(CLOCK))[2]


def test_explicit_current_recall_excludes_unverified_recent_turns():
    current = "What is my current training goal?"
    history = [{"role": "user", "content": "My old goal was fencing."}]
    assert all("fencing" not in text for _, text in pack(current, history, [], 512)[0])
    assert any("fencing" in text for _, text in pack(current, history, [], 512, temporal=False)[0])


def test_no_substitution_for_missing_compound_period(store):
    database, index = store
    with database.connect() as db:
        old = create(db, "alice", fact("I preferred chicory in January 2025."))
        new = create(db, "alice", fact("I like matcha since 2025-03-01."))
    index.reconcile()
    query = "What beverage did I prefer in February 2025 and what do I prefer now?"
    result, = selected(database, index, query)
    assert result["id"] == new["id"] and old["id"] != result["id"]
    assert result["temporal_matches"] == ["what do I prefer now?"]


@pytest.mark.parametrize("query", [
    "Which lens did I use for the microscope?",
    "What was my microscope lens?",
])
def test_ordinary_past_tense_keeps_undated_evidence(store, query):
    database, index = store
    with database.connect() as db:
        active = create(db, "alice", fact("My microscope lens is fluorite.", attribute="microscope lens"))
        closed = create(db, "alice", fact(
            "My microscope lens was quartz.", attribute="microscope lens", valid_from=JAN, valid_until=FEB,
        ))
    index.reconcile()
    assert [row["id"] for row in selected(database, index, query)] == [active["id"]]
    assert [row["id"] for row in selected(
        database, index, "Which microscope lens did I use previously?",
    )] == [closed["id"]]
    assert [row["id"] for row in selected(
        database, index, "Which microscope lens did I use in January 2025?",
    )] == [closed["id"]]


def test_multiple_month_constraints_in_one_clause_are_unresolved():
    assert query_period("Which microscope lens did I use in January or in March?").mode == "unresolved"
