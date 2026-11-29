from types import SimpleNamespace

from contextforge.workflow import Extraction, Fact, Workflow


class FixtureProvider:
    def with_structured_output(self, *args, **kwargs):
        return SimpleNamespace(
            invoke=lambda _: {
                "parsed": Extraction(facts=[Fact(content="My tea is rooibos")]),
                "raw": SimpleNamespace(usage_metadata={}),
            }
        )

    def invoke(self, prompt):
        return SimpleNamespace(content="fixture answer", usage_metadata={})


def test_two_conversations(store):
    db, index = store
    workflow = Workflow(db, index, "fixture")
    workflow.llm = FixtureProvider()
    first = workflow.graph.invoke(
        {"workspace": "alice", "query": "My tea is rooibos", "cap": 512}
    )
    assert not first["trace"]["selected"]
    second = workflow.graph.invoke(
        {"workspace": "alice", "query": "Which tea?", "cap": 512}
    )
    assert second["trace"]["selected"]
    assert first["conversation"] != second["conversation"]


def test_invalid_extraction_is_reported_and_generation_error_propagates(store):
    import pytest

    db, index = store
    flow = Workflow(db, index, "fixture")

    class FailedProvider(FixtureProvider):
        def with_structured_output(self, *args, **kwargs):
            raise ValueError("bad schema")

    flow.llm = FailedProvider()
    state = flow.graph.invoke({"workspace": "alice", "query": "bad schema", "cap": 0})
    assert state["warnings"] and state["facts"] == []
    flow.llm.invoke = lambda prompt: (_ for _ in ()).throw(TimeoutError())
    with pytest.raises(TimeoutError):
        flow.graph.invoke({"workspace": "alice", "query": "timeout", "cap": 0})
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM memories").fetchone()[0] == 0
        assert (
            conn.execute(
                "SELECT count(*) FROM messages WHERE role='assistant'"
            ).fetchone()[0]
            == 1
        )


def test_question_fragment_is_not_ingested(store):
    db, index = store
    flow = Workflow(db, index, "fixture")
    flow.llm = FixtureProvider()
    state = flow.graph.invoke(
        {"workspace": "alice", "query": "My tea is rooibos?", "cap": 256}
    )
    assert state["facts"] == [] and not state["trace"]["selected"]
