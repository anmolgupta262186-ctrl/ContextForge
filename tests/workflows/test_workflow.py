import json
import os
import re
from types import SimpleNamespace

import pytest

from contextforge.index import Index
from contextforge.memory import records
from contextforge.storage import Database
from contextforge.workflow import Extraction, StatementLabel, Workflow


class FixtureProvider:
    def with_structured_output(self, *args, **kwargs):
        return SimpleNamespace(
            invoke=lambda _: {
                "parsed": Extraction(
                    facts=[
                        StatementLabel(
                            statement=1, kind="preference", subject="user", attribute="tea"
                        )
                    ]
                ),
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


PREFERENCE = "I prefer Java for DSA."
LEARNING = "I am currently learning Binary Search Trees"
PERSONAL = "I live in Pune."
RECALL = "What is my preferred language for DSA and what topic am I studying?"
LABELS = {
    PREFERENCE: ("preference", "DSA language"),
    LEARNING: ("episode", "learning topic"),
    PERSONAL: ("fact", "residence"),
}


def turn(flow, text, conversation=None):
    return flow.graph.invoke(
        {"workspace": "alice", "query": text, "conversation": conversation, "cap": 512}
    )


def check_stored(db):
    with db.connect() as conn:
        memories = {r["content"]: r for r in records(conn, "alice")}
        assert conn.execute("SELECT count(*) FROM memories").fetchone()[0] == 3
    assert set(memories) == set(LABELS)
    assert {r["kind"] for r in memories.values()} == {"preference", "episode", "fact"}
    for content, (kind, _) in LABELS.items():
        assert memories[content]["kind"] == kind
        assert memories[content]["subject"] == "user"
        assert memories[content]["status"] == "active"
        assert memories[content]["attribute"] and memories[content]["source"]
    assert memories[PREFERENCE]["importance"] > memories[LEARNING]["importance"]
    assert memories[LEARNING]["importance"] > memories[PERSONAL]["importance"]


def test_conversational_ingestion_stores_full_typed_memories_once(store):
    db, index = store
    flow = Workflow(db, index, "fixture")

    class LabelProvider(FixtureProvider):
        def with_structured_output(self, *args, **kwargs):
            def invoke(prompt):
                content = json.loads(prompt[-1][1])["1"]
                kind, attribute = LABELS.get(content, LABELS[LEARNING])
                label = StatementLabel(
                    statement=1, kind=kind, subject="user", attribute=attribute
                )
                return {
                    "parsed": Extraction(facts=[label, label, label]),
                    "raw": SimpleNamespace(usage_metadata={}),
                }

            return SimpleNamespace(invoke=invoke)

    flow.llm = LabelProvider()
    greeting = turn(flow, "Hello!")
    assert greeting["facts"] == [] and greeting["usage"]["extraction"] is None
    assert len(greeting["prompt"]) == 2
    assert "Respond directly and naturally" in greeting["prompt"][0][1]
    for content in LABELS:
        state = turn(flow, content, greeting["conversation"])
        assert [fact.content for fact in state["facts"]] == [content]
        assert state["prompt"][-1] == ("human", content)
        assert json.loads(state["prompt"][-2][1])["recent_turns"]
    repeated = turn(flow, LEARNING + ".", greeting["conversation"])
    assert not repeated["facts"] and repeated["usage"]["extraction"] is None
    question = turn(flow, "What is my current topic")
    assert not question["facts"] and question["usage"]["extraction"] is None
    check_stored(db)


def test_legacy_fragment_output_cannot_create_memories(store):
    db, index = store
    flow = Workflow(db, index, "fixture")

    class FragmentProvider(FixtureProvider):
        def with_structured_output(self, schema, **kwargs):
            fragments = ("Binary", "Trees", "Binary Search Trees")
            return SimpleNamespace(
                invoke=lambda _: {
                    "parsed": schema.model_validate(
                        {"facts": [{"content": text} for text in fragments]}
                    )
                }
            )

    flow.llm = FragmentProvider()
    result = turn(flow, LEARNING)
    assert not result["facts"] and result["warnings"]
    with db.connect() as conn:
        assert records(conn, "alice") == []


def test_correction_cues_do_not_apply_to_incidental_now(store):
    db, index = store
    flow = Workflow(db, index, "fixture")
    flow.llm = FixtureProvider()
    turn(flow, "I prefer black tea.")
    turn(flow, "For now I prefer green tea.")
    turn(flow, "I now prefer herbal tea.")
    with db.connect() as conn:
        assert {r["content"]: r["status"] for r in records(conn, "alice")} == {
            "I prefer black tea.": "superseded",
            "For now I prefer green tea.": "review",
            "I now prefer herbal tea.": "active",
        }


def test_explicit_learning_is_typed_even_when_model_uses_preference_label(store):
    db, index = store
    flow = Workflow(db, index, "fixture")
    flow.llm = FixtureProvider()
    state = turn(flow, "I'm currently studying printmaking.")
    fact, = state["facts"]
    assert (fact.kind, fact.subject, fact.attribute) == ("episode", "user", "learning topic")


def test_exact_retry_reconciles_previously_committed_memory(store, monkeypatch):
    db, index = store
    flow = Workflow(db, index, "fixture")
    flow.llm = FixtureProvider()

    def fail(*args, **kwargs):
        raise OSError("simulated interruption")

    with monkeypatch.context() as patch:
        patch.setattr(index.client, "upsert", fail)
        degraded = turn(flow, "I prefer white tea.")
        assert degraded["warnings"] == ["Vector index synchronization pending"]
        with db.connect() as conn:
            assert conn.execute("SELECT 1 FROM index_jobs").fetchone()
    duplicate = turn(flow, "I prefer white tea!")
    assert duplicate["usage"]["extraction"] is None
    assert not duplicate["warnings"]
    assert index.client.count("memories").count == 1
    with db.connect() as conn:
        assert len(records(conn, "alice")) == 1
        assert not conn.execute("SELECT 1 FROM index_jobs").fetchone()


@pytest.mark.skipif(
    os.getenv("CONTEXTFORGE_LIVE_TEST") != "1", reason="requires local Ollama"
)
def test_ollama_conversational_memory(tmp_path):
    db = Database(tmp_path)
    with db.connect() as conn:
        conn.execute("INSERT INTO workspaces VALUES('alice')")
    index = Index(tmp_path, db)
    model = os.getenv("CONTEXTFORGE_MODEL", "llama3.2:3b")
    try:
        flow = Workflow(db, index, model)
        first = turn(flow, "Hello!")
        conversation = first["conversation"]
        assert not first["facts"] and not first["trace"]["selected"]
        assert re.search(r"\b(?:hi|hello|hey)\b", first["answer"], re.IGNORECASE)
        assert not any(word in first["answer"].casefold() for word in ("json", "evidence"))
        for content in LABELS:
            state = turn(flow, content, conversation)
            assert not state["warnings"]
            assert [fact.content for fact in state["facts"]] == [content]
            assert not any(
                phrase in state["answer"].casefold()
                for phrase in ("json", "evidence", "don't have any prior")
            )
        repeated = turn(flow, LEARNING + ".", conversation)
        assert not repeated["facts"] and repeated["usage"]["extraction"] is None
        check_stored(db)
    finally:
        index.client.close()

    index = Index(tmp_path, db)
    try:
        recall = turn(Workflow(db, index, model), RECALL)
        assert recall["conversation"] != conversation
        assert not recall["facts"] and not recall["warnings"]
        assert {
            row["content"]
            for row in recall["trace"]["candidates"]
            if row["reason"] == "selected"
        } == {PREFERENCE, LEARNING}
        assert "java" in recall["answer"].casefold()
        assert "binary search tree" in recall["answer"].casefold()
        check_stored(db)
    finally:
        index.client.close()
