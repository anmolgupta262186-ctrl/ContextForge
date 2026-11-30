import os
from datetime import UTC, datetime

import pytest

from contextforge.graph_rules import route
from contextforge.knowledge_graph import CLEAR, KnowledgeGraph, status
from contextforge.memory import Fact, create, delete, edit
from contextforge.retrieval import retrieve
from contextforge.temporal import Period, stamp

pytestmark = pytest.mark.skipif(
    os.getenv("CONTEXTFORGE_GRAPH_LIVE_TEST") != "1",
    reason="requires a configured local Neo4j instance",
)


@pytest.fixture
def projection(store):
    graph = KnowledgeGraph.configured(store[0])
    assert graph is not None
    try:
        yield graph
    finally:
        with graph.driver.session(database="neo4j") as session:
            for workspace in ("alice", "bob"):
                session.run(CLEAR, scope=graph.scope(workspace)).consume()
        graph.close()


def test_live_projection_lifecycle_and_isolation(store, projection):
    db, index = store
    graph = projection
    build = "Team Foxglove builds Project Kiwano."
    question = "Where is the team that builds Project Kiwano based?"
    with db.connect() as conn:
        project = create(conn, "alice", Fact(content=build))
        place = create(
            conn, "alice", Fact(content="Team Foxglove is based in City Pavia.")
        )
        create(conn, "alice", Fact(content="Team Foxglove maintains Project Tern."))
        create(conn, "bob", Fact(content=build))
        create(conn, "bob", Fact(content="Team Foxglove is based in City Udine."))
    assert graph.reconcile("alice")
    assert graph.reconcile("alice")
    assert graph.rebuild("bob") == graph.rebuild("bob") == 2
    metrics = {}
    rows = retrieve(db, index, "alice", question, graph=graph, graph_trace=metrics)
    traced = {row["id"] for row in rows if row.get("graph_paths")}
    assert {project["id"], place["id"]} <= traced
    assert all(
        "Udine" not in row["content"] and "Tern" not in row["content"]
        for row in rows
        if row.get("graph_paths")
    )
    with db.connect() as conn:
        updated = edit(
            conn,
            "alice",
            place["id"],
            Fact(content="Team Foxglove is based in City Arles."),
        )
    assert all(
        place["id"] != row["id"] or not row.get("graph_paths")
        for row in retrieve(db, index, "alice", question, graph=graph)
    )
    assert graph.reconcile("alice")
    results = retrieve(db, index, "alice", question, graph=graph)
    assert any(
        row["id"] == place["id"]
        and row["version"] == updated["version"]
        and row.get("graph_paths")
        for row in results
    )
    with db.connect() as conn:
        delete(conn, "alice", place["id"])
    assert graph.reconcile("alice", priority=place["id"])
    with graph.driver.session(database="neo4j") as session:
        matches = session.run(
            "MATCH ()-[r:CFRelation {scope:$scope,memory:$id}]->() RETURN count(r) AS n",
            scope=graph.scope("alice"),
            id=place["id"],
        ).single()["n"]
        orphans = session.run(
            "MATCH (n:CFEntity {scope:$scope,key:'city:arles'}) RETURN count(n) AS n",
            scope=graph.scope("alice"),
        ).single()["n"]
    assert matches == orphans == 0
    with db.connect() as conn:
        assert status(conn, "alice")["pending"] == 0
    clock = stamp(datetime.now(UTC))
    foreign = graph.paths("bob", route(question), Period(), clock, None)
    assert len(foreign) == 1 and foreign[0][-1].target_key == "city:udine"


def test_live_connection_failure_keeps_tombstone_and_falls_back(store, projection):
    db, index = store
    with db.connect() as conn:
        first = create(conn, "alice", Fact(content="Team Sable builds Project Runway."))
    assert projection.reconcile("alice")
    with db.connect() as conn:
        delete(conn, "alice", first["id"])
        create(conn, "alice", Fact(content="Team Sable builds Project Nettle."))
    down = KnowledgeGraph(db, "bolt://127.0.0.1:1", "unused", timeout=0.2)
    try:
        assert not down.reconcile("alice")
        with db.connect() as conn:
            assert status(conn, "alice")["pending"] == 2
        query = "Which project does Team Sable build?"
        clock = datetime.now(UTC)
        assert retrieve(db, index, "alice", query, clock=clock) == retrieve(
            db, index, "alice", query, clock=clock, graph=down
        )
    finally:
        down.close()
    assert projection.reconcile("alice")
    with db.connect() as conn:
        assert status(conn, "alice")["pending"] == 0


@pytest.fixture(autouse=True)
def enable_graph(monkeypatch):
    monkeypatch.setenv("CONTEXTFORGE_GRAPHRAG", "1")


def test_live_supersession_updates_projection_and_preserves_dated_recall(
    store, projection
):
    db, index = store
    with db.connect() as conn:
        old = create(
            conn,
            "alice",
            Fact(
                content="Team Osprey is based in City Parma.",
                subject="osprey",
                attribute="location",
                valid_from="2020-01-01T00:00:00Z",
            ),
        )
    assert projection.reconcile("alice")
    with db.connect() as conn:
        new = create(
            conn,
            "alice",
            Fact(
                content="Team Osprey is based in City Porto.",
                subject="osprey",
                attribute="location",
            ),
            explicit_update=True,
        )
    assert projection.reconcile("alice")
    for question, expected in (
        ("Where is Team Osprey based now?", new["id"]),
        ("Where was Team Osprey based in 2021?", old["id"]),
    ):
        hits = retrieve(db, index, "alice", question, graph=projection)
        assert [row["id"] for row in hits if row.get("graph_paths")] == [expected]


def test_live_failed_rebuild_preserves_previous_projection(
    store, projection, monkeypatch
):
    db, _ = store
    with db.connect() as conn:
        create(conn, "alice", Fact(content="Team Aster builds Project Sapling."))
    assert projection.rebuild("alice") == 1
    clock = stamp(datetime.now(UTC))
    request = route("Which project does Team Aster build?")
    previous = projection.paths("alice", request, Period(), clock, None)

    def fail(*args, **kwargs):
        raise RuntimeError("Interrupted before Bolt commit")

    monkeypatch.setattr(projection, "write", fail)
    with pytest.raises(RuntimeError, match="Interrupted"):
        projection.rebuild("alice")
    assert projection.paths("alice", request, Period(), clock, None) == previous


@pytest.mark.skipif(
    os.getenv("CONTEXTFORGE_LIVE_TEST") != "1", reason="requires local Ollama"
)
def test_live_api_chat_extraction_inspection_and_delete(tmp_path, monkeypatch):
    import asyncio

    import httpx

    from backend.auth import digest
    from backend.main import app

    monkeypatch.setenv("CONTEXTFORGE_DATA", str(tmp_path))
    monkeypatch.setenv("CONTEXTFORGE_TOKEN", "graph-probe,graph-other")

    async def exercise():
        async with app.router.lifespan_context(app):
            graph = app.state.knowledge_graph
            try:
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    base_url="http://localhost/api/v1/",
                    headers={"Authorization": "Bearer graph-probe"},
                ) as client:
                    statement = await client.post(
                        "chat", json={"message": "Team Vesper builds Project Caraway."}
                    )
                    assert statement.status_code == 200, statement.text
                    records = (await client.get("memories")).json()
                    assert len(records) == 1 and records[0]["source"]
                    build = records[0]
                    place = await client.post(
                        "memories",
                        json={"content": "Team Vesper is based in City Lucca."},
                    )
                    assert place.status_code == 201, place.text
                    question = {
                        "query": "Where is the team that builds Project Caraway based?"
                    }
                    trace = (
                        await client.post("context/retrieve", json=question)
                    ).json()
                    assert (
                        trace["graph"]["status"] == "used"
                        and trace["graph"]["pending_jobs"] == 0
                    )
                    assert set(trace["selected"]) == {build["id"], place.json()["id"]}
                    path = trace["candidates"][0]["graph_paths"][0]["steps"]
                    assert path[0]["source_message_id"] == build["source"]
                    recall = await client.post(
                        "chat",
                        json={"message": "Which project does Team Vesper build?"},
                    )
                    assert recall.status_code == 200, recall.text
                    assert "Caraway" in recall.json()["answer"]
                    assert recall.json()["trace"]["graph"]["status"] == "used"
                    client.headers["Authorization"] = "Bearer graph-other"
                    foreign = (
                        await client.post("context/retrieve", json=question)
                    ).json()
                    assert foreign["candidates"] == []
                    client.headers["Authorization"] = "Bearer graph-probe"
                    result = (await client.delete(f"memories/{build['id']}")).json()
                    assert result["deleted"] and not result["graph_cleanup_pending"]
                    trace = (
                        await client.post("context/retrieve", json=question)
                    ).json()
                    assert trace["graph"]["status"] == "no_matches"
                    assert all(
                        "Caraway" not in row["content"] for row in trace["candidates"]
                    )
            finally:
                with graph.driver.session(database="neo4j") as session:
                    session.run(
                        CLEAR, scope=graph.scope(digest("graph-probe"))
                    ).consume()

    asyncio.run(exercise())
