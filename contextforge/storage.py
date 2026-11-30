import sqlite3
from collections import OrderedDict
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

from .evidence import has_control


class Database:
    def __init__(self, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "contextforge.sqlite"
        self.lexical_cache = OrderedDict()
        self.lexical_lock = Lock()
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            # sqlite3.executescript implicitly commits pending legacy transactions.
            # Explicit autocommit mode keeps the version read and all DDL under one lock.
            db.autocommit = True
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            migrations = (
                "schema.sql", "schema_v2.sql", "schema_v3.sql", "schema_v4.sql",
                "schema_v5.sql", "schema_v6.sql", "schema_v7.sql",
            )
            if version > len(migrations):
                raise RuntimeError("Database requires a newer ContextForge version")
            db.create_function("evidence_control", 1, has_control, deterministic=True)
            for filename in migrations[version:]:
                migration = Path(__file__).with_name(filename).read_text()
                db.executescript(migration)
            db.execute("COMMIT")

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
