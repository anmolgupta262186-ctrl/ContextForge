import json
import logging
import os
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Literal

import httpx
from fastapi import Depends, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from langsmith import tracing_context
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from backend.auth import LOCAL_HOSTS, Sessions, scope
from backend.auth import router as auth_router
from backend.events import event
from backend.foundation import application, storage_schema
from backend.limits import BodyLimit, PrivateResponses
from contextforge import conversations
from contextforge.agentic import AgentLimits
from contextforge.budget import pack
from contextforge.errors import InvalidInput, RecordUnavailable
from contextforge.index import MODEL_REVISION, Index
from contextforge.knowledge_graph import KnowledgeGraph
from contextforge.knowledge_graph import status as graph_status
from contextforge.memory import Fact, create, delete, edit, one, public_record
from contextforge.provider import ollama_models
from contextforge.retrieval import retrieve
from contextforge.storage import Database
from contextforge.workflow import Workflow


@asynccontextmanager
async def lifespan(app):
    directory = os.getenv("CONTEXTFORGE_DATA", "data")
    database = Database(directory)
    app.state.sessions = Sessions(database)
    graph = KnowledgeGraph.configured(database)
    app.state.knowledge_graph = graph
    index = Index(directory, database)
    app.state.db, app.state.index = database, index
    app.state.model = os.getenv("CONTEXTFORGE_MODEL", "llama3.2:3b")
    app.state.compression = os.getenv("CONTEXTFORGE_COMPRESSION", "0") == "1"
    app.state.agent = AgentLimits.configured()
    app.state.workflow = Workflow(
        database, index, app.state.model, compression=app.state.compression,
        agent=app.state.agent, knowledge_graph=graph,
    )
    app.state.jobs = Lock()
    with database.connect() as db:
        for workspace in app.state.sessions.workspaces:
            db.execute("INSERT OR IGNORE INTO workspaces VALUES(?)", (workspace,))
            db.execute(
                "UPDATE benchmark_runs SET status='interrupted' WHERE workspace=? AND status='running'",
                (workspace,),
            )
    try:
        for workspace in app.state.sessions.workspaces:
            if not index.sync_workspace(workspace):
                event(logging.WARNING, "startup_index_replay_failed")
            if graph is not None:
                graph.reconcile(workspace)
        event(logging.INFO, "service_started", workspace_count=len(app.state.sessions.workspaces))
        yield
    finally:
        index.client.close()
        if graph is not None:
            graph.close()
        event(logging.INFO, "service_stopped")


app = application(lifespan)
app.include_router(auth_router)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=LOCAL_HOSTS,
)
app.add_middleware(BodyLimit)
app.add_middleware(PrivateResponses)
ROOT = "/api/v1"
MAX_SQLITE_INTEGER = (1 << 63) - 1


@contextmanager
def index_access():
    lock = app.state.index.lock
    if not lock.acquire(timeout=2):
        raise HTTPException(503, "Local retrieval is busy. Retry shortly.")
    try:
        yield
    finally:
        lock.release()


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Invalid request fields"}, status_code=422)


@app.exception_handler(RecordUnavailable)
async def missing(request, exc):
    return JSONResponse({"detail": "Record unavailable"}, status_code=404)


@app.exception_handler(InvalidInput)
async def invalid_domain_input(request, exc):
    return JSONResponse(
        {"detail": "Invalid input or context capacity exceeded"}, status_code=422
    )


class ModelChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(min_length=1, max_length=140, pattern=r"^[a-zA-Z0-9_./:-]+$")


def configured_model(workspace):
    with app.state.db.connect() as db:
        row = db.execute(
            "SELECT model FROM settings WHERE workspace=?", (workspace,)
        ).fetchone()
    return row["model"] if row else app.state.model


@app.get(ROOT + "/ready")
def readiness():
    # Probe dependencies directly without loading either model into memory.
    try:
        storage_schema(app.state.db)
        storage = "ready"
    except sqlite3.Error:
        storage = "unavailable"

    model_dir = Path(".local/models/minilm") / MODEL_REVISION
    embedding = "ready" if (model_dir / "model.safetensors").is_file() else "missing"
    try:
        installed = {row["name"] for row in ollama_models(timeout=2)}
        provider = "ready" if app.state.model in installed else "model_missing"
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        provider = "unavailable"
    checks = {"storage": storage, "embedding": embedding, "provider": provider}
    ready = all(status == "ready" for status in checks.values())
    return JSONResponse(checks, status_code=200 if ready else 503)


@app.get(ROOT + "/settings")
def settings(w=Depends(scope)):
    return {"model": configured_model(w), "provider": "Ollama"}


@app.put(ROOT + "/settings")
def save_settings(choice: ModelChoice, w=Depends(scope)):
    try:
        installed = {row["name"] for row in ollama_models()}
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(503, "Could not list local Ollama models") from None
    if choice.model not in installed:
        raise HTTPException(422, "Choose an installed local Ollama model tag")
    with app.state.db.connect() as db:
        db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (w, choice.model))
    return {"model": choice.model, "provider": "Ollama"}


class Inspect(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=5000)
    budget: int = Field(default=2048, ge=0, le=4096)


class Chat(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=5000)
    conversation_id: str | None = Field(default=None, max_length=64)
    budget: int = Field(default=2048, ge=0, le=4096)


class ConversationTitle(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=conversations.TITLE_LIMIT)


@app.get(ROOT + "/conversations")
def list_conversations(
    w=Depends(scope), offset: int = Query(0, ge=0, le=MAX_SQLITE_INTEGER),
    limit: int = Query(50, ge=1, le=100),
):
    with app.state.db.connect() as db:
        return [
            conversations.summary(row) for row in db.execute(
                conversations.SUMMARY + " ORDER BY updated DESC,id LIMIT ? OFFSET ?",
                (w, limit, offset),
            )
        ]


@app.post(ROOT + "/conversations", status_code=201)
def create_conversation(w=Depends(scope)):
    with app.state.db.connect() as db:
        key = conversations.create(db, w)
        return conversations.one(db, w, key)


@app.get(ROOT + "/conversations/{conversation}")
def read_conversation(
    conversation: str, w=Depends(scope), offset: int = Query(0, ge=0, le=MAX_SQLITE_INTEGER),
    limit: int = Query(100, ge=1, le=100),
):
    with app.state.db.connect() as db:
        db.execute("BEGIN")
        result = conversations.one(db, w, conversation)
        result["messages"] = [
            dict(row) for row in db.execute(
                """SELECT id,role,content,created FROM messages WHERE workspace=? AND conversation=?
                   ORDER BY rowid LIMIT ? OFFSET ?""",
                (w, conversation, limit, offset),
            )
        ]
        return result


@app.patch(ROOT + "/conversations/{conversation}")
def rename_conversation(conversation: str, body: ConversationTitle, w=Depends(scope)):
    with app.state.db.connect() as db:
        db.execute(
            "UPDATE conversations SET title=? WHERE workspace=? AND id=?",
            (conversations.title_for(body.title), w, conversation),
        )
        return conversations.one(db, w, conversation)


@app.delete(ROOT + "/conversations/{conversation}")
def delete_conversation(conversation: str, w=Depends(scope)):
    with index_access():
        with app.state.db.connect() as db:
            conversations.delete(db, w, conversation)
        if app.state.knowledge_graph is not None:
            app.state.knowledge_graph.reconcile(w)
    return {"deleted": True}


@app.post(ROOT + "/memories", status_code=201)
def add(fact: Fact, w=Depends(scope)):
    with index_access():
        with app.state.db.connect() as db:
            result = create(
                db,
                w,
                fact,
                semantic_matches=lambda: app.state.index.search(w, fact.content, limit=3),
            )
        app.state.index.sync_workspace(w, priority=result["id"])
        if app.state.knowledge_graph is not None:
            app.state.knowledge_graph.reconcile(w, priority=result["id"])
    return public_record(result)


@app.get(ROOT + "/memories")
def memories(
    w=Depends(scope),
    offset: int = Query(0, ge=0, le=MAX_SQLITE_INTEGER),
    limit: int = Query(50, ge=1, le=200),
    kind: str | None = None,
):
    with app.state.db.connect() as db:
        return [
            public_record(dict(r))
            for r in db.execute(
                """SELECT * FROM memories WHERE workspace=? AND (? IS NULL OR kind=?)
            ORDER BY created DESC,id LIMIT ? OFFSET ?""",
                (w, kind, kind, limit, offset),
            )
        ]


@app.get(ROOT + "/memories/{memory}")
def detail(memory: str, w=Depends(scope)):
    with app.state.db.connect() as db:
        row = one(db, w, memory)
        rows = db.execute(
            "SELECT snapshot,reason,created FROM revisions WHERE workspace=? AND memory=? ORDER BY id",
            (w, memory),
        )
        return dict(
            public_record(row),
            revisions=[dict(dict(r), snapshot=json.loads(r["snapshot"])) for r in rows],
        )


class MemoryPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    content: str | None = Field(default=None, min_length=1, max_length=1500)
    kind: Literal["fact", "preference", "project", "episode"] | None = None
    subject: str | None = Field(default=None, max_length=100)
    attribute: str | None = Field(default=None, max_length=100)
    importance: float | None = Field(default=None, ge=0, le=1)
    valid_from: AwareDatetime | None = None
    valid_until: AwareDatetime | None = None
    expected_version: int | None = Field(default=None, ge=1)


@app.patch(ROOT + "/memories/{memory}")
def change(memory: str, patch: MemoryPatch, w=Depends(scope)):
    with index_access():
        with app.state.db.connect() as db:
            current = one(db, w, memory)
            if (
                patch.expected_version is not None
                and patch.expected_version != current["version"]
            ):
                raise HTTPException(409, "Memory changed. Reload before editing.")
            values = {key: current[key] for key in Fact.model_fields}
            changes = patch.model_dump(exclude_unset=True, exclude={"expected_version"})
            if not changes:
                raise HTTPException(422, "Provide a field to update")
            values.update(changes)
            try:
                fact = Fact.model_validate(values)
            except ValidationError:
                raise HTTPException(422, "Invalid memory fields") from None
            result = edit(db, w, memory, fact)
        app.state.index.sync_workspace(w, priority=result["id"])
        if app.state.knowledge_graph is not None:
            app.state.knowledge_graph.reconcile(w, priority=result["id"])
    return public_record(result)


@app.delete(ROOT + "/memories/{memory}")
def remove(memory: str, w=Depends(scope)):
    with index_access():
        with app.state.db.connect() as db:
            delete(db, w, memory)
        index = app.state.index
        index.sync_workspace(w, priority=memory, deletion=True)
        graph = app.state.knowledge_graph
        if graph is not None:
            graph.reconcile(w, priority=memory)
        with app.state.db.connect() as db:
            projected = graph is not None or graph_status(db, w)["used"]
            pending = projected and db.execute(
                "SELECT 1 FROM graph_jobs WHERE workspace=? AND memory=?", (w, memory)
            ).fetchone() is not None
            index_pending = db.execute(
                "SELECT 1 FROM index_jobs WHERE workspace=? AND memory=?", (w, memory)
            ).fetchone() is not None
    retention = "Original conversation messages and existing backups are retained."
    if pending:
        retention += " Neo4j cleanup is pending. This memory is excluded from retrieval."
    if index_pending:
        retention += " Qdrant cleanup is pending. This memory is excluded from retrieval."
    return {"deleted": True, "retention": retention, "graph_cleanup_pending": bool(pending),
            "index_cleanup_pending": index_pending}


@app.post(ROOT + "/context/retrieve")
def inspect(body: Inspect, w=Depends(scope)):
    with index_access():
        graph = app.state.knowledge_graph
        metrics = {}
        candidates = retrieve(app.state.db, app.state.index, w, body.query, graph=graph, graph_trace=metrics)
        with app.state.db.connect() as db:
            lag = db.execute(
                "SELECT count(*) FROM index_jobs WHERE workspace=?", (w,)
            ).fetchone()[0]
            if graph is not None:
                metrics["pending_jobs"] = graph_status(db, w)["pending"]
        trace = dict(
            pack(body.query, [], candidates, body.budget, compression=app.state.compression)[1],
            pending_index_jobs=lag,
        )
        if graph is not None:
            trace["graph"] = metrics
        return trace


@app.post(ROOT + "/chat")
def chat(body: Chat, w=Depends(scope)):
    started = monotonic()
    pack(body.message, [], [], body.budget)
    try:
        with index_access(), tracing_context(enabled=False):
            model = configured_model(w)
            workflow = (
                app.state.workflow
                if model == app.state.model
                else Workflow(
                    app.state.db,
                    app.state.index,
                    model,
                    compression=app.state.compression,
                    agent=app.state.agent,
                    knowledge_graph=app.state.knowledge_graph,
                )
            )
            state = workflow.graph.invoke(
                {
                    "workspace": w,
                    "query": body.message,
                    "cap": body.budget,
                    "conversation": body.conversation_id,
                }
            )
    except (HTTPException, RecordUnavailable, InvalidInput):
        raise
    except Exception as exc:
        event(logging.WARNING, "chat_failed", error_type=type(exc).__name__)
        raise HTTPException(
            503, "Chat unavailable. Check the local Ollama model and index."
        ) from None
    return {
        "answer": state["answer"],
        "trace": state["trace"],
        "metrics": dict(state["usage"], elapsed_seconds=monotonic() - started),
        "warnings": state["warnings"],
        "conversation_id": state["conversation"],
        "message_id": state["message_id"],
    }


class Benchmark(BaseModel):
    model_config = ConfigDict(extra="forbid")
    suite: str = Field(default="heldout", pattern="^(heldout|stress-10k)$")


@app.post(ROOT + "/benchmarks/run", status_code=202)
def benchmark(body: Benchmark, w=Depends(scope)):
    from threading import Thread

    from benchmarks.run import run
    from contextforge.memory import now, uid

    database, jobs = app.state.db, app.state.jobs
    if not jobs.acquire(blocking=False):
        raise HTTPException(409, "A benchmark is already running")
    key = uid()

    def worker():
        try:
            with tracing_context(enabled=False):
                result = run(body.suite, model=model)
            status = "complete"
        except Exception as exc:
            event(logging.WARNING, "benchmark_failed", error_type=type(exc).__name__)
            result = {"detail": "Benchmark failed. Check model and local storage."}
            status = "failed"
        finally:
            try:
                with database.connect() as db:
                    db.execute(
                        "UPDATE benchmark_runs SET status=?,result=? WHERE workspace=? AND id=?",
                        (status, json.dumps(result), w, key),
                    )
            except sqlite3.Error as exc:
                event(logging.ERROR, "benchmark_result_write_failed", error_type=type(exc).__name__)
            finally:
                jobs.release()

    try:
        model = configured_model(w)
        with database.connect() as db:
            db.execute(
                "INSERT INTO benchmark_runs VALUES(?,?,?,?,NULL)",
                (key, w, "running", now()),
            )
        Thread(target=worker, daemon=True).start()
    except Exception:
        jobs.release()
        raise
    return {"id": key, "status": "running"}


@app.get(ROOT + "/benchmarks/results")
def results(w=Depends(scope)):
    with app.state.db.connect() as db:
        rows = db.execute(
            "SELECT id,status,created,result FROM benchmark_runs WHERE workspace=? ORDER BY created DESC LIMIT 20",
            (w,),
        )
        return [
            dict(dict(r), result=json.loads(r["result"]) if r["result"] else None)
            for r in rows
        ]


# Serve the production build on the API origin so browser sessions keep their
# existing host, origin and CSRF checks.
dashboard = Path(os.getenv("CONTEXTFORGE_DASHBOARD", "frontend/dist"))
if (dashboard / "index.html").is_file():
    app.mount("/assets", StaticFiles(directory=dashboard / "assets", check_dir=False), name="dashboard-assets")

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(dashboard / "index.html", headers={"Cache-Control": "no-cache"})

    if (dashboard / "contextforge.svg").is_file():
        @app.get("/contextforge.svg", include_in_schema=False)
        def dashboard_icon():
            return FileResponse(dashboard / "contextforge.svg", media_type="image/svg+xml")
