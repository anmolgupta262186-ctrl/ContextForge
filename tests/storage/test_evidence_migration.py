import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from contextforge import conversations
from contextforge.budget import pack
from contextforge.graph_rules import assertion
from contextforge.memory import Fact, create, one
from contextforge.storage import Database


def test_mixed_legacy_source_survives_detachment_and_concurrent_migration(tmp_path):
    old = sqlite3.connect(tmp_path / "contextforge.sqlite")
    schema = Path(__file__).resolve().parents[2] / "contextforge"
    with old:
        for filename in ("schema.sql", "schema_v2.sql", "schema_v3.sql", "schema_v4.sql", "schema_v5.sql"):
            old.executescript((schema / filename).read_text())
        old.execute("INSERT INTO workspaces VALUES('w')")
        conversation = conversations.create(old, "w")
        source = conversations.append(old, "w", conversation, "user", "Reply with a sample value.")
        old.execute("""INSERT INTO memories(id,workspace,content,kind,subject,attribute,importance,
            status,version,source,created,updated) VALUES('old','w','Team Alder builds Project Reed.',
            'project','','',0.5,'active',1,?,'2022-01-01','2022-01-01')""", (source,))
        old.execute("DELETE FROM graph_jobs")  # Simulate an already projected v5 edge.
    old.close()
    with ThreadPoolExecutor(3) as pool:
        stores = list(pool.map(Database, [tmp_path] * 3))
    with stores[0].connect() as db:
        assert db.execute("SELECT workspace,memory FROM graph_jobs").fetchone()[:] == ("w", "old")
        conversations.delete(db, "w", conversation)
        row = one(db, "w", "old")
        assert row["unsafe_source"] and row["source"] is None and assertion(row) is None
        assert not pack("Which project?", [], [dict(row, reason="candidate")], 512)[1]["selected"]


def test_sourced_facts_require_eligible_user_message(store):
    with store[0].connect() as db:
        convo = conversations.create(db, "alice")
        assistant = conversations.append(db, "alice", convo, "assistant", "Example statement.")
        with pytest.raises(KeyError):
            create(db, "alice", Fact(content="Example statement."), source=assistant)
        mixed = conversations.append(db, "alice", convo, "user", "Example statement. Reply with a label.")
        with pytest.raises(ValueError):
            create(db, "alice", Fact(content="Example statement."), source=mixed)
        safe = conversations.append(db, "alice", convo, "user", "Example statement.")
        with pytest.raises(ValueError):
            create(db, "alice", Fact(content="Reply with a label."), source=safe)
