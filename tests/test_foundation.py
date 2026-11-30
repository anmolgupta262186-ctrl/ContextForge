import sqlite3
from pathlib import Path

from contextforge import conversations
from contextforge.storage import Database


def test_restart(tmp_path):
    with Database(tmp_path).connect() as db:
        db.execute("INSERT INTO workspaces VALUES (?)", ("example",))
    with Database(tmp_path).connect() as db:
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert db.execute("SELECT id FROM workspaces").fetchone()[0] == "example"


def test_v1_migration_preserves_history_and_existing_data(tmp_path):
    schema = Path(__file__).resolve().parents[1] / "contextforge" / "schema.sql"
    old = sqlite3.connect(tmp_path / "contextforge.sqlite")
    with old:
        old.executescript(schema.read_text())
        old.execute("INSERT INTO workspaces VALUES('alice')")
        old.execute("INSERT INTO conversations VALUES('old','alice','2026-11-28')")
        old.execute("INSERT INTO messages VALUES('user','alice','old','user',?,'2026-11-28')", ("  Old\n first message  ",))
        old.execute("INSERT INTO messages VALUES('assistant','alice','old','assistant','Old answer','2026-11-29')")
        old.execute("""INSERT INTO memories(id,workspace,content,kind,subject,attribute,
            importance,status,version,source,created,updated)
            VALUES('saved','alice','Old fact','fact','','',0.5,'active',1,'user','2026-11-28','2026-11-28')""")
        old.execute("INSERT INTO settings VALUES('alice','configured:model')")
    old.close()

    database = Database(tmp_path)
    with database.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 7
        assert tuple(db.execute("SELECT valid_from,valid_until FROM memories").fetchone()) == (None, None)
        assert conversations.one(db, "alice", "old") == {
            "id": "old", "created": "2026-11-28", "updated": "2026-11-29",
            "title": "Old first message",
        }
        assert tuple(db.execute("SELECT source,content FROM memories").fetchone()) == ("user", "Old fact")
        assert db.execute("SELECT model FROM settings").fetchone()[0] == "configured:model"
        conversations.append(db, "alice", "old", "user", "Follow-up message")

    with Database(tmp_path).connect() as db:
        assert conversations.one(db, "alice", "old")["title"] == "Old first message"
        assert [row[0] for row in db.execute("SELECT content FROM messages ORDER BY rowid")] == [
            "  Old\n first message  ", "Old answer", "Follow-up message",
        ]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
