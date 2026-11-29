"""Run from the repository root with python -m scripts.foundation."""

import asyncio
import resource
import sqlite3
import tempfile
import time
from pathlib import Path

import httpx
import torch
from langchain_ollama import ChatOllama
from pydantic import BaseModel
from qdrant_client import QdrantClient, models
from sentence_transformers import SentenceTransformer

from backend.foundation import application
from scripts.model import REV


class Check(BaseModel):
    ready: bool


async def probe():
    app = application()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://local"
        ) as client:
            response = await client.get("/api/v1/health")
            response.raise_for_status()
            assert response.json()["storage"] == "ready"


if __name__ == "__main__":
    assert torch.version.cuda is None
    with tempfile.TemporaryDirectory() as tmp:
        import os

        os.environ["CONTEXTFORGE_DATA"] = tmp
        asyncio.run(probe())
        vector = SentenceTransformer(
            str(Path(".local/models/minilm") / REV), device="cpu"
        ).encode("Foundation check")
        assert vector.shape == (384,)
        index = str(Path(tmp) / "vectors")
        client = QdrantClient(path=index)
        try:
            client.create_collection(
                "memories",
                vectors_config=models.VectorParams(
                    size=384, distance=models.Distance.COSINE
                ),
            )
            client.upsert(
                "memories", [models.PointStruct(id=1, vector=vector.tolist())]
            )
        finally:
            client.close()
        client = QdrantClient(path=index)
        try:
            assert client.count("memories").count == 1
        finally:
            client.close()
    started = time.monotonic()
    llm = ChatOllama(
        model="llama3.2:3b",
        temperature=0,
        num_ctx=1024,
        num_predict=32,
        client_kwargs={"timeout": 60},
    )
    result = llm.with_structured_output(Check, method="json_schema").invoke(
        "Set ready to true."
    )
    assert result.ready
    print(
        f"Ollama {time.monotonic() - started:.2f}s; SQLite {sqlite3.sqlite_version}; peak process RSS {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss} KiB"
    )
