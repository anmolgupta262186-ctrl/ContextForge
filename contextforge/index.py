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
            self.client.create_collection(
                COLLECTION,
                vectors_config=models.VectorParams(
                    size=384, distance=models.Distance.COSINE
                ),
            )
            self.rebuild()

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

    def reconcile(self, batch=64):
        with self.lock:
            while True:
                with self.db.connect() as db:
                    jobs = db.execute(
                        """SELECT j.*,m.content,m.status FROM index_jobs j LEFT JOIN memories m
                        ON m.workspace=j.workspace AND m.id=j.memory ORDER BY j.rowid LIMIT ?""",
                        (batch,),
                    ).fetchall()
                    if not jobs:
                        return
                    active = [j for j in jobs if j["status"] == "active"]
                    if active:
                        vectors = self.embed([j["content"] for j in active])
                        points = [
                            models.PointStruct(
                                id=j["memory"],
                                vector=v,
                                payload={
                                    "workspace": j["workspace"],
                                    "version": j["version"],
                                    "active": True,
                                },
                            )
                            for j, v in zip(active, vectors, strict=True)
                        ]
                        self.client.upsert(COLLECTION, points)
                    removed = [j["memory"] for j in jobs if j["status"] != "active"]
                    if removed:
                        self.client.delete(COLLECTION, removed)
                    db.executemany(
                        "DELETE FROM index_jobs WHERE memory=? AND version=?",
                        [(j["memory"], j["version"]) for j in jobs],
                    )

    def search(self, workspace, query, limit=30):
        with self.lock:
            condition = models.FieldCondition(
                key="workspace", match=models.MatchValue(value=workspace)
            )
            return self.client.query_points(
                COLLECTION,
                query=self.embed([query])[0],
                query_filter=models.Filter(must=[condition]),
                limit=limit,
            ).points
