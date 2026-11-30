import asyncio
from datetime import UTC, datetime

import httpx
import pytest
from ollama import ResponseError

from backend import limits
from contextforge.memory import Fact, create, delete
from contextforge.retrieval import lexical_snapshot, retrieve
from contextforge import workflow


def test_body_read_deadline(monkeypatch):
    monkeypatch.setattr(limits, "BODY_SECONDS", 0.01)
    sent = []

    async def receive():
        await asyncio.Event().wait()

    async def send(event):
        sent.append(event)

    asyncio.run(limits.BodyLimit(None)({"type": "http", "method": "POST"}, receive, send))
    assert sent[0]["status"] == 408


@pytest.mark.parametrize("large_file", [True, False])
def test_model_cache_checks_contents_on_reuse(tmp_path, large_file):
    import hashlib

    from scripts.model import verified

    path = tmp_path / "model"
    payload = b"model data"
    info = {"size": len(payload), "blobId": hashlib.sha1(b"blob 10\x00" + payload).hexdigest()}
    if large_file:
        info["lfs"] = {"sha256": hashlib.sha256(payload).hexdigest()}
    path.write_bytes(payload)
    assert verified(path, info)
    path.write_bytes(b"other data")
    assert not verified(path, info)


def test_delete_replays_without_embedding_unrelated_jobs(store, monkeypatch):
    database, index = store
    with database.connect() as db:
        target = create(db, "alice", Fact(content="Rooibos"))
    index.reconcile()
    with database.connect() as db:
        other = create(db, "bob", Fact(content="Bob's pending memory"))
        create(db, "alice", Fact(content="Alice's pending memory"))
        delete(db, "alice", target["id"])

    monkeypatch.setattr(index, "embed", lambda _: pytest.fail("tombstones need no embedding"))
    assert index.sync_workspace("alice", priority=target["id"], deletion=True)
    assert not index.client.retrieve("memories", [target["id"]])
    with database.connect() as db:
        assert {
            row[0] for row in db.execute("SELECT memory FROM index_jobs WHERE workspace='bob'")
        } == {other["id"]}
        assert db.execute("SELECT count(*) FROM index_jobs").fetchone()[0] == 2


def test_archived_replace_invalidates_cached_bm25(store):
    database, index = store
    clock = datetime(2026, 1, 1, tzinfo=UTC)
    query = "What was the glacier project in January 2024?"
    with database.connect() as db:
        row = create(db, "alice", Fact(content="Glacier project", valid_from="2024-01-01T00:00Z",
                                       valid_until="2024-02-01T00:00Z"))
        db.execute("UPDATE memories SET status='superseded' WHERE id=?", (row["id"],))
        create(db, "alice", Fact(content="An independent historical observation",
                                  valid_from="2024-01-01T00:00Z", valid_until="2024-03-01T00:00Z"))
    assert [r["id"] for r in retrieve(database, index, "alice", query, clock=clock)] == [row["id"]]
    with database.connect() as db:
        db.execute(
            """INSERT OR REPLACE INTO memories(id,workspace,content,kind,subject,attribute,
                   importance,status,version,created,updated)
               SELECT id,workspace,content,kind,subject,attribute,importance,'review',
                      version,created,updated FROM memories WHERE id=?""",
            (row["id"],),
        )
    with database.connect() as db:
        ids, _ = lexical_snapshot(database, db, "alice", "contextforge-history", None)
    assert row["id"] not in ids
    assert not retrieve(database, index, "alice", query, clock=clock)


def test_ollama_ignores_ambient_credentials_and_rejects_redirects(store, monkeypatch):
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(307, headers={"Location": "https://example.invalid"})

    adapter = workflow.ChatOllama

    def mock_transport(**kwargs):
        kwargs["client_kwargs"]["transport"] = httpx.MockTransport(respond)
        return adapter(**kwargs)

    monkeypatch.setattr(workflow, "ChatOllama", mock_transport)
    monkeypatch.setenv("OLLAMA_API_KEY", "fixture-api-key")
    monkeypatch.setenv("OLLAMA_HOST", "https://example.invalid")
    llm = workflow.Workflow(*store, "fixture-model").llm
    with pytest.raises(ResponseError):
        llm.invoke("fixture")
    with pytest.raises(ResponseError):
        asyncio.run(llm.ainvoke("fixture"))
    assert [str(request.url) for request in requests] == ["http://127.0.0.1:11434/api/chat"] * 2
    assert all("authorization" not in request.headers for request in requests)
