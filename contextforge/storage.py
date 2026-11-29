import sqlite3
from contextlib import contextmanager
from pathlib import Path


class Database:
    def __init__(self, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "contextforge.sqlite"
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > 2:
                raise RuntimeError("Database requires a newer ContextForge version")
            if version == 0:
                schema = Path(__file__).with_name("schema.sql").read_text()
                db.executescript("BEGIN IMMEDIATE;\n" + schema + "\nCOMMIT;")
            if version < 2:
                migration = Path(__file__).with_name("schema_v2.sql").read_text()
                db.executescript("BEGIN IMMEDIATE;\n" + migration + "\nCOMMIT;")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            with db:
                yield db
        finally:
            db.close()
