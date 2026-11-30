from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Event
from types import SimpleNamespace

import pytest

from contextforge import conversations, retrieval
from contextforge.memory import Fact, create, delete, edit
from contextforge.storage import Database


def test_cache_reuse_and_scoped_mutation_invalidation(store, monkeypatch):
    database, index = store
    monkeypatch.setattr(index, "search_many", lambda workspace, views: [[] for _ in views])
    original = retrieval.build_lexical
    builds = []

    def record_build(db, workspace, strategy, excluded_source=None):
        builds.append((workspace, strategy))
        return original(db, workspace, strategy, excluded_source)

    monkeypatch.setattr(retrieval, "build_lexical", record_build)
    with database.connect() as db:
        old = create(db, "alice", Fact(content="Ledger uses DuckDB", subject="ledger", attribute="storage"))
        create(db, "bob", Fact(content="Ledger uses a private engine"))
    clock = datetime.now(UTC)

    def read(workspace="alice", strategy="contextforge", instant=None):
        return retrieval.retrieve(database, index, workspace, "ledger", clock=instant or clock, strategy=strategy)

    assert [row["id"] for row in read()] == [old["id"]]
    assert read()[0]["content"] == old["content"]
    bob = read("bob")
    assert bob[0]["workspace"] == "bob"
    assert read(strategy="hybrid")[0]["id"] == old["id"]
    assert builds == [("alice", "contextforge"), ("bob", "contextforge"), ("alice", "hybrid")]

    # A second database handle must invalidate the first handle after commit.
    with Database(database.path.parent).connect() as db:
        db.execute("UPDATE memories SET frequency=frequency+1 WHERE id=?", (old["id"],))
    assert read()[0]["frequency"] == 1
    assert len(builds) == 3
    with pytest.raises(RuntimeError), database.connect() as db:
        delete(db, "alice", old["id"])
        raise RuntimeError("roll back")
    assert read()[0]["id"] == old["id"]
    assert len(builds) == 3

    with database.connect() as db:
        pending = create(
            db, "alice", Fact(content="Ledger uses PostgreSQL", subject="ledger", attribute="storage")
        )
    assert pending["status"] == "review"
    assert read()[0]["id"] == old["id"]
    assert len(builds) == 3
    with database.connect() as db:
        revised = create(
            db, "alice", Fact(content="Ledger uses SQLite", subject="ledger", attribute="storage"),
            explicit_update=True,
        )
    assert [row["id"] for row in read(instant=datetime.now(UTC))] == [revised["id"]]
    assert read("bob") == bob
    with Database(database.path.parent).connect() as db:
        edit(db, "alice", revised["id"], Fact(content="Ledger stores JSON"))
    assert read(instant=datetime.now(UTC))[0]["content"] == "Ledger stores JSON"
    with database.connect() as db:
        delete(db, "alice", revised["id"])
    assert read() == []
    with database.connect() as db:
        added = create(db, "alice", Fact(content="Ledger has a new entry"))
    assert [row["id"] for row in read()] == [added["id"]]
    assert builds.count(("bob", "contextforge")) == 1


def test_source_filter_preserves_bm25_statistics_and_stale_dense_versions(store, monkeypatch):
    database, index = store
    with database.connect() as db:
        conversation = conversations.create(db, "alice")
        message = conversations.append(db, "alice", conversation, "user", "Ledger")
        current = create(db, "alice", Fact(content="Ledger source context"), source=message)
        stale = create(db, "alice", Fact(content="Unrelated original content"))
        foreign = create(db, "bob", Fact(content="Ledger foreign content"))
    points = [
        SimpleNamespace(id=row["id"], score=0.75, payload={"version": row["version"]})
        for row in (current, stale, foreign)
    ]
    monkeypatch.setattr(index, "search_many", lambda workspace, views: [points for _ in views])

    def read(strategy, source=None):
        return retrieval.retrieve(database, index, "alice", "ledger", source=source, strategy=strategy)

    assert {row["id"] for row in read("semantic")} == {current["id"], stale["id"]}
    with database.connect() as db:
        edit(db, "alice", stale["id"], Fact(content="Ledger also mentions dates"))
    assert [row["id"] for row in read("semantic")] == [current["id"]]
    assert read("semantic", message) == []
    read("contextforge")  # Build the full variant before the source-filtered query.
    filtered = read("contextforge", message)
    assert [row["id"] for row in filtered] == [stale["id"]]
    assert filtered[0]["cosine"] is None
    with database.connect() as db:
        _, bm25 = retrieval.build_lexical(db, "alice", "contextforge", message)
    assert filtered[0]["bm25"] == float(bm25.get_scores(["ledger"])[0])
    assert {row["id"] for row in read("contextforge")} == {current["id"], stale["id"]}


def test_reader_keeps_one_sql_snapshot_across_committed_update(store, monkeypatch):
    database, index = store
    with database.connect() as db:
        row = create(db, "alice", Fact(content="Ledger old value"))
    entered, resume = Event(), Event()

    def search(workspace, views):
        entered.set()
        assert resume.wait(5)
        return [[] for _ in views]

    monkeypatch.setattr(index, "search_many", search)

    def read():
        return retrieval.retrieve(database, index, "alice", "ledger")

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(read)
        try:
            assert entered.wait(5)
            with database.connect() as db:
                edit(db, "alice", row["id"], Fact(content="Ledger new value"))
        finally:
            resume.set()
        assert future.result(timeout=5)[0]["content"] == "Ledger old value"
    assert read()[0]["content"] == "Ledger new value"
