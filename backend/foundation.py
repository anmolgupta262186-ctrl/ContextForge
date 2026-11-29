import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from contextforge.storage import Database


@asynccontextmanager
async def database_lifespan(app):
    app.state.db = Database(os.getenv("CONTEXTFORGE_DATA", "data"))
    yield


def application(lifespan=database_lifespan):
    app = FastAPI(title="ContextForge", lifespan=lifespan)

    @app.get("/api/v1/health")
    def health(request: Request):
        with request.app.state.db.connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
        return {
            "storage": "ready",
            "schema": version,
            "provider": "Ollama",
            "configured_model": os.getenv("CONTEXTFORGE_MODEL", "llama3.2:3b"),
        }

    return app
