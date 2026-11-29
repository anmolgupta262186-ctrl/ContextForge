"""Check the real encoder on the development split before held-out evaluation."""

import json
import tempfile
from pathlib import Path

from benchmarks.run import seed
from contextforge.index import Index
from contextforge.retrieval import retrieve
from contextforge.storage import Database


if __name__ == "__main__":
    dev = json.loads(Path("benchmarks/scenarios.json").read_text())["dev"]
    with tempfile.TemporaryDirectory() as directory:
        database = Database(directory)
        index = Index(directory, database)
        try:
            ids = seed(
                database,
                [r[1] for r in dev] + ["My favourite drink is peppermint tea."],
            )
            index.reconcile()
            for i, (query, _, _) in enumerate(dev):
                rows = retrieve(database, index, "evaluation", query)
                assert rows[0]["id"] == ids[i] and rows[0]["reason"] == "candidate"
            rows = retrieve(database, index, "evaluation", "Which beverage do I enjoy?")
            assert rows[0]["id"] == ids[-1] and rows[0]["reason"] == "candidate"
            rows = retrieve(
                database, index, "evaluation", "intergalactic orbital mechanics"
            )
            assert all(r["reason"] == "irrelevant" for r in rows)
            print("Development label, semantic paraphrase and unrelated gate passed")
        finally:
            index.client.close()
