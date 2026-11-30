from pathlib import Path
from threading import RLock

from qdrant_client import QdrantClient, models

from .memory import enqueue

COLLECTION = "memories"
MODEL_REVISION = "c9745ed1d9f207416be6d2e6f8de32d1f16199bf"


class Index:
    def __init__(self, directory, database, encoder=None):
        self.db = database
        self.lock = RLock()
        self.client = QdrantClient(path=str(Path(directory) / "vectors"))
        self.encoder = encoder
        if not self.client.collection_exists(COLLECTION):
            # Queue authoritative rows before creating the collection. A restart
            # after collection creation must still have the rebuild jobs.
            self.rebuild()
            self.client.create_collection(
                COLLECTION,
                vectors_config=models.VectorParams(
                    size=384, distance=models.Distance.COSINE
                ),
            )

    def embed(self, texts):
        with self.lock:
            if self.encoder is None:
                from sentence_transformers import SentenceTransformer

                self.encoder = SentenceTransformer(
                    str(Path(".local/models/minilm") / MODEL_REVISION),
                    device="cpu",
                    local_files_only=True,
                )
            return self.encoder.encode(
                texts, normalize_embeddings=True, show_progress_bar=False
            ).tolist()

    def rebuild(self):
        with self.db.connect() as db:
            for row in db.execute("SELECT workspace,id,version FROM memories"):
                enqueue(db, *row)

    def reconcile(self, batch=64, *, workspace=None, priority=None):
        with self.lock:
            while True:
                with self.db.connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    jobs = db.execute(
                        """SELECT j.*,m.content,m.status,m.valid_until
                        FROM index_jobs j LEFT JOIN memories m
                        ON m.workspace=j.workspace AND m.id=j.memory
                        WHERE (? IS NULL OR j.workspace=?)
                        ORDER BY (j.memory IS ?) DESC, (m.id IS NULL) DESC,j.rowid LIMIT ?""",
                        (workspace, workspace, priority, batch),
                    ).fetchall()
                    if not jobs:
                        return
                    searchable = [
                        j for j in jobs if j["status"] == "active"
                        or (j["status"] == "superseded" and j["valid_until"] is not None)
                    ]
                    if searchable:
                        vectors = self.embed([j["content"] for j in searchable])
                        points = [
                            models.PointStruct(
                                id=j["memory"],
                                vector=v,
                                payload={
                                    "workspace": j["workspace"],
                                    "version": j["version"],
                                    "active": j["status"] == "active",
                                },
                            )
                            for j, v in zip(searchable, vectors, strict=True)
                        ]
                        self.client.upsert(COLLECTION, points)
                    indexed = {j["memory"] for j in searchable}
                    removed = [j["memory"] for j in jobs if j["memory"] not in indexed]
                    if removed:
                        self.client.delete(COLLECTION, removed)
                    db.executemany(
                        "DELETE FROM index_jobs WHERE memory=? AND version=?",
                        [(j["memory"], j["version"]) for j in jobs],
                    )
                if workspace is not None:
                    return

    def sync_workspace(self, workspace, *, priority=None, deletion=False):
        """Replay one scoped batch, or just the requested tombstone for a deletion."""
        try:
            self.reconcile(batch=1 if deletion else 64, workspace=workspace, priority=priority)
        except Exception:
            # The SQLite write is already committed. Leave the outbox intact for replay.
            return False
        return True

    def search(self, workspace, query, limit=30):
        return self.search_many(workspace, [query], limit)[0]

    def search_many(self, workspace, queries, limit=30):
        active = models.FieldCondition(key="active", match=models.MatchValue(value=True))
        return self._search(workspace, queries, [active] * len(queries), limit)

    def search_periods(self, workspace, queries, eligible_ids, limit=30):
        active = models.FieldCondition(key="active", match=models.MatchValue(value=True))
        conditions = [
            active if ids is None else models.HasIdCondition(has_id=sorted(ids))
            for ids in eligible_ids
        ]
        return self._search(workspace, queries, conditions, limit)

    def _search(self, workspace, queries, conditions, limit):
        workspace_scope = models.FieldCondition(
            key="workspace", match=models.MatchValue(value=workspace)
        )
        with self.lock:
            results = self.client.query_batch_points(
                COLLECTION,
                requests=[
                    models.QueryRequest(
                        query=vector, filter=models.Filter(must=[workspace_scope, condition]),
                        limit=limit, with_payload=True,
                    )
                    for vector, condition in zip(self.embed(queries), conditions, strict=True)
                ],
            )
        return [result.points for result in results]
