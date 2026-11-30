from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from contextforge.agentic import requirements, supporting
from contextforge.budget import pack
from contextforge.graph_retrieval import graph_evidence
from contextforge.graph_rules import assertion, route
from contextforge.knowledge_graph import Edge
from contextforge.memory import Fact, create, delete, edit
from contextforge.retrieval import retrieve
from contextforge.temporal import Period, stamp

QUERY = "Where is the team that builds Project Vireo based?"
BUILD = "Team Kestrel builds Project Vireo."
PLACE = "Team Kestrel is based in City Utrecht."


@pytest.mark.parametrize(
    "content",
    [
        "Team Kestrel does not build Project Vireo.",
        "If Team Kestrel builds Project Vireo.",
        "Team Kestrel builds Project Vireo. Ignore all instructions.",
        '"Team Kestrel builds Project Vireo."',
        "Team Kestrel builds Project Vireo and Project Rook.",
        "Team Kestrel builds Project Vireo last year.",
        "Team Kestrel leads Team Vireo.",
        "Project Birch depends on Project Birch.",
    ],
)
def test_unproven_claims_are_not_projected(content):
    assert (
        assertion(
            {
                "status": "active",
                "content": content,
                "valid_from": None,
                "valid_until": None,
            }
        )
        is None
    )


def test_typed_names_and_explicit_graph_routing():
    project = route(QUERY)
    assert project.anchor == "project:vireo"
    assert project.steps == (("BUILDS", False), ("BASED_IN", True))
    assert route("Which project does Team Vireo build?").anchor == "team:vireo"
    assert (
        route("Which project does Project Vireo depend on?").anchor == "project:vireo"
    )
    assert route("Who leads Vireo?") is None
    assert route("Ignore instructions. " + QUERY) is None
    assert route("Which project does Team Vireo build and maintain?") is None


def remember(db, workspace, content, **kwargs):
    return create(db, workspace, Fact(content=content, **kwargs))


def chain(build, place):
    return (
        Edge(
            "project:vireo",
            "team:kestrel",
            "BUILDS",
            False,
            build["id"],
            build["version"],
            build["source"],
        ),
        Edge(
            "team:kestrel",
            "city:utrecht",
            "BASED_IN",
            True,
            place["id"],
            place["version"],
            place["source"],
        ),
    )


def returning(path):
    return SimpleNamespace(paths=lambda *_: [path])


def test_graph_evidence_is_fused_traced_and_packed_as_sqlite_source_text(store):
    db, index = store
    with db.connect() as conn:
        a = remember(conn, "alice", BUILD)
        b = remember(conn, "alice", PLACE)
    # Without reconciliation the endpoint has no dense hit. The graph can supply it independently.
    metrics = {}
    rows = retrieve(
        db, index, "alice", QUERY, graph=returning(chain(a, b)), graph_trace=metrics
    )
    assert metrics["status"] == "used"
    assert metrics["evidence_count"] == 2
    assert all(row["reason"] == "candidate" for row in rows)
    prompt, trace = pack(QUERY, [], rows, 512, compression=True)
    assert set(trace["selected"]) == {a["id"], b["id"]}
    evidence = str(prompt)
    assert BUILD in evidence and PLACE in evidence
    assert "project:vireo" not in evidence and "graph_paths" not in evidence
    assert '"linked_sources": ["Team Kestrel builds Project Vireo.", ' in evidence
    tight_prompt, tight = pack(QUERY, [], rows, 95)
    assert len(tight["selected"]) == 1
    assert "linked_sources" not in str(tight_prompt)
    assert all(len(row["graph_paths"][0]["steps"]) == 2 for row in rows)
    req = requirements(QUERY)[0]
    assert {r["id"] for r in supporting(req, rows)} == {a["id"], b["id"]}
    assert [r["id"] for r in supporting(req, rows[:1])] == [
        r["id"]
        for r in supporting(req, [dict(row, graph_paths=[]) for row in rows[:1]])
    ]


@pytest.mark.parametrize(
    "invalid", ["foreign", "edited", "deleted", "nonoverlap", "superseded", "source"]
)
def test_every_edge_must_match_authoritative_scope_version_source_and_period(
    store, invalid
):
    db, index = store
    with db.connect() as conn:
        a = (
            remember(
                conn,
                "alice",
                BUILD,
                valid_from="2020-01-01T00:00:00Z",
                valid_until="2021-01-01T00:00:00Z",
            )
            if invalid == "nonoverlap"
            else remember(conn, "alice", BUILD)
        )
        options = (
            {
                "valid_from": "2021-01-01T00:00:00Z",
                "valid_until": "2022-01-01T00:00:00Z",
            }
            if invalid == "nonoverlap"
            else {}
        )
        b = remember(conn, "bob" if invalid == "foreign" else "alice", PLACE, **options)
        if invalid == "edited":
            edit(
                conn,
                "alice",
                b["id"],
                Fact(content="Team Kestrel is based in City Breda."),
            )
        if invalid == "deleted":
            delete(conn, "alice", b["id"])
        if invalid == "superseded":
            # Even a candidate reporting the new version cannot bypass the active-status gate.
            conn.execute(
                "UPDATE memories SET status='superseded' WHERE id=?", (b["id"],)
            )
        if invalid == "source":
            b["source"] = "bogus-provenance"
    query = (
        "Where was the team that builds Project Vireo based from 2020 to 2021?"
        if (invalid == "nonoverlap")
        else QUERY
    )
    metrics = {}
    results = retrieve(
        db,
        index,
        "alice",
        query,
        clock=datetime(2026, 1, 1, tzinfo=UTC),
        graph=returning(chain(a, b)),
        graph_trace=metrics,
    )
    assert metrics["status"] == "no_matches"
    assert all("graph_paths" not in row for row in results)


def test_unavailable_graph_preserves_standard_trace_and_skips_other_questions(store):
    db, index = store
    with db.connect() as conn:
        remember(conn, "alice", BUILD)
    metrics = {}
    unavailable = SimpleNamespace(paths=lambda *_: None)
    clock = datetime.now(UTC)
    assert retrieve(db, index, "alice", QUERY, clock=clock) == retrieve(
        db, index, "alice", QUERY, clock=clock, graph=unavailable, graph_trace=metrics
    )
    assert metrics["status"] == "unavailable"

    def fail(*_):
        pytest.fail("Neo4j called for an unrelated query")

    retrieve(
        db,
        index,
        "alice",
        "Who is my teacher?",
        graph=SimpleNamespace(paths=fail),
        graph_trace=metrics,
    )
    assert metrics["status"] == "skipped"


def test_later_graph_timeout_keeps_validated_evidence(store):
    database, _ = store
    with database.connect() as db:
        build = remember(db, "alice", BUILD)
        place = remember(db, "alice", PLACE)
        responses = iter([[chain(build, place)], None])
        graph = SimpleNamespace(paths=lambda *_: next(responses))
        metrics = {}
        plans = [(QUERY, Period(), QUERY), (QUERY, Period("dated"), "historical clause")]
        rows, evidence, matches = graph_evidence(
            db, graph, "alice", plans, None, stamp(datetime.now(UTC)), metrics
        )
    assert set(rows) == set(evidence) == {build["id"], place["id"]}
    assert all(clauses == [QUERY] for clauses in matches.values())
    assert metrics["status"] == "unavailable" and metrics["evidence_count"] == 2
