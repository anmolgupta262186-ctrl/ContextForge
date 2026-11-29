from contextforge.storage import Database


def test_restart(tmp_path):
    with Database(tmp_path).connect() as db:
        db.execute("INSERT INTO workspaces VALUES (?)", ("example",))
    with Database(tmp_path).connect() as db:
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert db.execute("SELECT id FROM workspaces").fetchone()[0] == "example"
