"""Live two-session recall gate using only disposable local storage."""

import os
import tempfile

from contextforge.index import Index
from contextforge.storage import Database
from contextforge.workflow import Workflow

with tempfile.TemporaryDirectory() as directory:
    db = Database(directory)
    with db.connect() as conn:
        conn.execute("INSERT INTO workspaces VALUES('demo')")
    for query in ("My preferred tea is rooibos.", "Which tea do I prefer?"):
        index = Index(directory, db)
        try:
            state = Workflow(
                db, index, os.getenv("CONTEXTFORGE_MODEL", "llama3.2:3b")
            ).graph.invoke({"workspace": "demo", "query": query, "cap": 512})
            print(
                "Selected",
                len(state["trace"]["selected"]),
                "warnings",
                state["warnings"],
                "metrics",
                state["usage"],
            )
        finally:
            index.client.close()
    assert state["trace"]["selected"] and "rooibos" in state["answer"].lower()
