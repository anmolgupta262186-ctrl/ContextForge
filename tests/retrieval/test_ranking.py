from datetime import UTC, datetime

from contextforge.memory import Fact, create
from contextforge.retrieval import retrieve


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
