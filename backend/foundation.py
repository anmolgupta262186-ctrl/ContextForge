import os
import sqlite3
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from contextforge.storage import Database


@asynccontextmanager
async def database_lifespan(app):
    app.state.db = Database(os.getenv("CONTEXTFORGE_DATA", "data"))
    yield


def storage_schema(database):
    with database.connect() as db:
        db.execute("SELECT 1 FROM workspaces LIMIT 1").fetchone()
        return db.execute("PRAGMA user_version").fetchone()[0]


def application(lifespan=database_lifespan):
    app = FastAPI(title="ContextForge", lifespan=lifespan)

    @app.get("/api/v1/health")
    def health(request: Request):
        try:
            version = storage_schema(request.app.state.db)
        except sqlite3.Error:
            return JSONResponse({"storage": "unavailable"}, status_code=503)
        return {
            "storage": "ready",
            "schema": version,
            "provider": "Ollama",
            "configured_model": os.getenv("CONTEXTFORGE_MODEL", "llama3.2:3b"),
        }

    return app
