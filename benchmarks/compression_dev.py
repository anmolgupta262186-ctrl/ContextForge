"""Paired development-only compression comparison with the local Ollama model."""

import json
from tempfile import TemporaryDirectory
from time import perf_counter

from benchmarks.rubric import UNCERTAIN, Rubric, known_values
from contextforge.index import Index
from contextforge.memory import Fact, create, one
from contextforge.storage import Database
from contextforge.workflow import Workflow


CASES = (
    (
        "What are the Cedar greenhouse capacity and opening date?",
        ("The Cedar greenhouse holds 148 seedlings and opens on March 12. "
         "The eastern bench is reserved for germination trials only.",),
        Rubric((r"\b148\b", r"\b(?:march 12|12 march)\b"),
               (*UNCERTAIN, r"\bnot (?:148|open)\b")),
        True,
    ),
    (
        "Do I prefer mint tea, and what tea do I prefer?",
        ("I do not prefer mint tea. I prefer hojicha, provided it is served unsweetened. "
         "My preference applies to the office tea supply.",),
        Rubric((r"\b(?:no|not|don't|do not)\b[^.!?]*\bmint tea\b", r"\bhojicha\b"),
               UNCERTAIN),
        True,
    ),
    (
        "Where is my Atlas studio and who handles its deliveries?",
        ("My Atlas studio is in Dundee. Visitors can use the east entrance on weekdays.",
         "Marin handles deliveries for my Atlas studio. This arrangement excludes Sundays."),
        known_values("Dundee", "Marin"),
        True,
    ),
    (
        "What is the range of the Beacon field sensor?",
        ("The Beacon field sensor has a range of 36 meters in dry weather and 18 meters "
         "in rain. The shorter range applies only when using the standard antenna. "
         "The upgraded antenna is pending approval.",),
        known_values("36", "18", "dry", "rain"),
        False,
    ),
)


def run():
    with TemporaryDirectory() as path:
        db = Database(path)
        index = Index(path, db)
        try:
            flows = [Workflow(db, index, "llama3.2:3b", compression=enabled)
                     for enabled in (False, True)]
            for case, (query, passages, rubric, repeated) in enumerate(CASES):
                workspace = f"compression-dev-{case}"
                with db.connect() as conn:
                    conn.execute("INSERT INTO workspaces VALUES(?)", (workspace,))
                    expected = {}
                    for passage in passages:
                        content = f"{passage}\n\n{passage}" if repeated else passage
                        row = create(conn, workspace, Fact(content=content))
                        expected[row["id"]] = passage
                index.reconcile()

                for mode in (case % 2, 1 - case % 2):
                    with db.connect() as conn:
                        conn.execute(
                            "UPDATE memories SET frequency=0,last_retrieved=NULL WHERE workspace=?",
                            (workspace,),
                        )
                    start = perf_counter()
                    state = flows[mode].graph.invoke(
                        dict(workspace=workspace, query=query, cap=512)
                    )
                    seconds = perf_counter() - start
                    trace = state["trace"]
                    selected = {
                        row["id"]: row["content"] for row in trace["candidates"]
                        if row["reason"] == "selected"
                    }
                    with db.connect() as conn:
                        originals = {key: one(conn, workspace, key)["content"] for key in expected}
                    preserved = sum(
                        selected.get(key) in (passage, originals[key])
                        for key, passage in expected.items()
                    )
                    yield {
                        "case": case + 1,
                        "compression_enabled": bool(mode),
                        "answer": state["answer"],
                        "rubric": rubric.assess(state["answer"]),
                        "expected_records_preserved": preserved,
                        "expected_records": len(expected),
                        "input_estimate": trace["input_tokens"],
                        "usage": state["usage"],
                        "compression": trace.get("compression"),
                        "total_seconds": seconds,
                    }
        finally:
            index.client.close()


if __name__ == "__main__":
    for result in run():
        print(json.dumps(result), flush=True)
