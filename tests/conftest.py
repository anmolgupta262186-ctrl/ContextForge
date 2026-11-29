import hashlib
import re

import numpy as np
import pytest

from contextforge.index import Index
from contextforge.storage import Database


class FixtureEncoder:
    def encode(self, texts, **kwargs):
        vectors = np.zeros((len(texts), 384))
        for i, text in enumerate(texts):
            for word in re.findall(r"\w+", text.lower()):
                slot = int.from_bytes(hashlib.sha256(word.encode()).digest()[:2]) % 384
                vectors[i, slot] += 1
        return vectors


@pytest.fixture
def store(tmp_path):
    db = Database(tmp_path)
    with db.connect() as conn:
        conn.executemany("INSERT INTO workspaces VALUES(?)", [("alice",), ("bob",)])
    index = Index(tmp_path, db, FixtureEncoder())
    yield db, index
    index.client.close()
