from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from contextforge.memory import Fact, create
from contextforge.retrieval import retrieve


@pytest.mark.parametrize(
    ("query", "study_intent"),
    [
        (
            "What is my preferred language for DSA and what topic am I studying?",
            "what topic am I studying?",
        ),
        (
            "What is my preferred DSA language and current study topic?",
            "current study topic?",
        ),
    ],
)
def test_compound_recall_gates_each_intent(store, monkeypatch, query, study_intent):
    db, index = store
    with db.connect() as conn:
        preference = create(conn, "alice", Fact(content="I prefer Java for DSA."))
        learning = create(
            conn, "alice", Fact(content="I am currently learning Binary Search Trees")
        )
        unrelated = create(conn, "alice", Fact(content="I live in Pune.", importance=1))

    def search(workspace, view):
        assert workspace == "alice"
        return [
            SimpleNamespace(
                id=row["id"], score=score, payload={"version": row["version"]}
            )
            for row, score in (
                (preference, 0.61 if view != study_intent else 0.05),
                (learning, 0.58 if view == study_intent else 0.23),
                (unrelated, 0.12),
            )
        ]

    def search_many(workspace, views):
        assert views == [query, query.split(" and ")[0], study_intent]
        return [search(workspace, view) for view in views]

    monkeypatch.setattr(index, "search_many", search_many)
    rows = {row["id"]: row for row in retrieve(db, index, "alice", query)}
    assert rows[preference["id"]]["reason"] == "candidate"
    assert rows[learning["id"]]["reason"] == "candidate"
    assert rows[learning["id"]]["cosine"] == 0.58
    assert rows[unrelated["id"]]["reason"] == "irrelevant"


def test_attribute_lookup_can_find_an_unnamed_value(store):
    db, index = store
    with db.connect() as conn:
        learning = create(
            conn,
            "alice",
            Fact(
                content="I am currently learning Binary Search Trees",
                kind="episode",
                subject="user",
                attribute="learning topic",
            ),
        )
    index.reconcile()
    rows = retrieve(db, index, "alice", "What topic am I studying?")
    assert rows[0]["id"] == learning["id"]
    assert rows[0]["cosine"] < 0.35
    assert rows[0]["bm25"] is not None and rows[0]["reason"] == "candidate"


def test_scope_gate_and_order(store):
    db, index = store
    with db.connect() as conn:
        create(conn, "alice", Fact(content="Ledger uses DuckDB"))
        create(conn, "alice", Fact(content="Coffee", importance=1))
        create(conn, "bob", Fact(content="Secret ledger project"))
    index.reconcile()
    clock = datetime.now(UTC)
    rows = retrieve(db, index, "alice", "ledger", clock=clock)
    assert rows == retrieve(db, index, "alice", "ledger", clock=clock)
    assert [(r["content"], r["reason"]) for r in rows] == [
        ("Ledger uses DuckDB", "candidate"),
        ("Coffee", "irrelevant"),
    ]


def test_stable_ties_and_stale_version(store):
    db, index = store
    with db.connect() as conn:
        first = create(conn, "alice", Fact(content="tea taste sweet"))
        second = create(conn, "alice", Fact(content="tea taste sour"))
        conn.execute(
            "UPDATE memories SET updated=? WHERE workspace='alice'", (first["updated"],)
        )
    index.reconcile()
    clock = datetime.now(UTC)
    before = retrieve(db, index, "alice", "tea taste", clock=clock)
    assert before == retrieve(db, index, "alice", "tea taste", clock=clock)
    assert {r["id"] for r in before} == {first["id"], second["id"]}
