import pytest

from contextforge.memory import Fact, create, delete, edit, one
from contextforge.retrieval import retrieve


def test_lifecycle(store):
    database, index = store
    old = Fact(content="I prefer tea", subject="user", attribute="drink")
    with database.connect() as conn:
        row = create(conn, "alice", old)
        assert create(conn, "alice", old)["id"] == row["id"]
        assert (
            create(conn, "alice", old.model_copy(update={"content": "I prefer water"}))[
                "status"
            ]
            == "review"
        )
        new = create(
            conn,
            "alice",
            old.model_copy(update={"content": "I now prefer coffee"}),
            explicit_update=True,
        )
        assert one(conn, "alice", row["id"])["status"] == "superseded"
        with pytest.raises(KeyError):
            delete(conn, "bob", new["id"])
    index.reconcile()
    assert [x["id"] for x in retrieve(database, index, "alice", "coffee")] == [
        new["id"]
    ]
    with database.connect() as conn:
        edit(conn, "alice", new["id"], Fact(content="Coffee with milk"))
    assert all(x["cosine"] is None for x in retrieve(database, index, "alice", "milk"))
    with database.connect() as conn:
        delete(conn, "alice", new["id"])
        assert not conn.execute(
            "SELECT 1 FROM revisions WHERE memory=?", (new["id"],)
        ).fetchone()
    index.reconcile()
    index.rebuild()
    index.reconcile()
    assert index.client.count("memories").count == 0


def test_index_failure_then_restart(tmp_path, monkeypatch):
    from conftest import FixtureEncoder

    from contextforge.index import Index
    from contextforge.storage import Database

    database = Database(tmp_path)
    index = Index(tmp_path, database, FixtureEncoder())
    with database.connect() as conn:
        conn.execute("INSERT INTO workspaces VALUES ('alice')")
        row = create(conn, "alice", Fact(content="Ledger project"))

    def fail(*args, **kwargs):
        raise OSError("simulated interruption")

    monkeypatch.setattr(index.client, "upsert", fail)
    with pytest.raises(OSError):
        index.reconcile()
    with database.connect() as conn:
        assert conn.execute("SELECT count(*) FROM index_jobs").fetchone()[0] == 1
    index.client.close()
    recovered = Index(tmp_path, database, FixtureEncoder())
    try:
        recovered.reconcile()
        assert recovered.search("alice", "ledger")[0].id == row["id"]
        with database.connect() as conn:
            delete(conn, "alice", row["id"])
        assert retrieve(database, recovered, "alice", "ledger") == []
        recovered.reconcile()
        assert recovered.client.count("memories").count == 0
    finally:
        recovered.client.close()
