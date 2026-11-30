"""Frozen final-v1 retrieval and live evaluation using the release workflow."""

import argparse
import hashlib
import json
import os
import platform
import random
import resource
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, process_time
from uuid import NAMESPACE_URL, uuid5

import httpx

from benchmarks.final_resources import ollama_snapshot
from benchmarks.run import DATA as STRESS_FIXTURE
from benchmarks.run import percentile, seed
from benchmarks.stress import BUDGET, K, measure_scale
from contextforge import conversations
from contextforge.agentic import AgentLimits
from contextforge.budget import LIMIT, OUTPUT, estimate, messages, pack
from contextforge.evidence import admissible_memory, allowed_history, has_control
from contextforge.index import MODEL_REVISION, Index
from contextforge.knowledge_graph import KnowledgeGraph
from contextforge.memory import enqueue
from contextforge.retrieval import retrieve
from contextforge.storage import Database
from contextforge.workflow import Workflow

DATA = Path(__file__).with_name("datasets") / "final-v1" / "cases.json"
MODEL = "llama3.2:3b"
CAP, WINDOW = 4096, 4
CONFIGS = {
    "full_history": ("history", False, False, False, False, False),
    "sliding_window": ("window", False, False, False, False, False),
    "semantic_rag": ("semantic", False, False, False, False, False),
    "hybrid_rag": ("hybrid", False, False, False, False, False),
    "default": ("contextforge", True, False, False, False, False),
    "compression": ("contextforge", True, True, False, False, False),
    "agentic": ("contextforge", True, False, True, False, False),
    "graphrag": ("contextforge", True, False, False, False, True),
    "combined": ("contextforge", True, True, True, True, True),
}
FLAGS = ("strategy", "temporal", "compression", "agentic", "corrective", "graphrag")
STAGES = ("ingest", "extract", "reconcile", "retrieve", "search", "optimize", "refine",
          "generate", "verify_stage", "after_check", "correct", "finalize")


def process_snapshot(graph_pid):
    result = ollama_snapshot()
    for service, pid in (("runner", os.getpid()), ("neo4j", graph_pid)):
        if pid is not None:
            fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
            result[service] = {
                "cpu_seconds": (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK"),
                "rss_bytes": int(fields[21]) * os.sysconf("SC_PAGE_SIZE"),
            }
    return result


def timed(method, stats, name):
    def invoke(*args, **kwargs):
        wall, cpu = perf_counter(), process_time()
        try:
            return method(*args, **kwargs)
        finally:
            stats.setdefault(name, []).append({
                "seconds": perf_counter() - wall,
                "runner_cpu_seconds": process_time() - cpu,
            })
    return invoke


class EvaluationWorkflow(Workflow):
    def __init__(self, database, index, config, graph, clock):
        self.strategy, _, compression, agentic, corrective, graphrag = config
        self.clock = clock
        self.stages, self.provider_calls = {}, []
        for name in STAGES:
            method = "check" if name == "verify_stage" else name
            setattr(self, method, timed(getattr(self, method), self.stages, name))
        super().__init__(
            database, index, MODEL, compression=compression,
            agent=AgentLimits(correct=corrective) if agentic else None,
            knowledge_graph=graph if graphrag else None,
        )

    def ingest(self, state):
        return dict(super().ingest(state), retrieval_clock=self.clock)

    def retrieve(self, state):
        if self.strategy == "contextforge":
            return super().retrieve(state)
        if self.strategy in {"history", "window"}:
            with self.db.connect() as db:
                rows = db.execute(
                    """SELECT id,role,content FROM messages
                    WHERE workspace=? AND conversation=? AND id<>? ORDER BY rowid DESC LIMIT ?""",
                    (state["workspace"], state["conversation"], state["source"],
                     WINDOW if self.strategy == "window" else -1),
                ).fetchall()
            return {"candidates": allowed_history([dict(row) for row in reversed(rows)])}
        return {"candidates": retrieve(
            self.db, self.index, state["workspace"], state["query"], state["source"],
            clock=self.clock, strategy=self.strategy, temporal=False,
        ), "searches": 1}

    def optimize(self, state):
        if self.strategy == "contextforge":
            return super().optimize(state)
        candidates, query = state["candidates"], state["query"]
        if self.strategy in {"history", "window"}:
            prompt = messages(query, [
                {k: row[k] for k in ("role", "content")} for row in candidates
            ], [])
            trace = {"selected": [row["id"] for row in candidates],
                     "input_tokens": estimate(prompt), "budget": None}
        else:
            prompt, trace = pack(query, [], candidates, state["cap"], fixed_budget=True,
                                 temporal=False)
        return {"prompt": prompt, "trace": trace}

    def invoke(self, runnable, prompt, state):
        call = {"estimated_prompt_tokens": estimate(prompt)}
        self.provider_calls.append(call)
        start = perf_counter()
        try:
            response = super().invoke(runnable, prompt, state)
            message = response["raw"] if isinstance(response, dict) else response
            call["usage"] = message.usage_metadata
            call["provider_timings_ns"] = {
                key: value for key, value in message.response_metadata.items()
                if key.endswith("_duration")
            }
            return response
        except Exception as exc:
            call["error"] = type(exc).__name__
            raise
        finally:
            call["seconds"] = perf_counter() - start

    def preview(self, request):
        state = dict(request)
        for method in (self.ingest, self.extract):
            state.update(method(state))
        if state["facts"] or state["retry_index"]:
            state.update(self.reconcile(state))
        state.update(self.retrieve(state))
        state.update(self.optimize(state))
        while self.agent and self.after_pack(state) == "refine":
            state.update(self.refine(state))
            state.update(self.optimize(state))
        return state

    def generate(self, state, prompt=None, stage="generation"):
        if estimate(prompt or state["prompt"]) + OUTPUT > LIMIT:
            return {"answer": "", "warnings": [*state["warnings"], "Prompt exceeds context guard"]}
        previous_calls = len(self.provider_calls)
        result = super().generate(state, prompt, stage)
        if len(self.provider_calls) > previous_calls:
            self.provider_calls[-1]["stage"] = stage
        return result


def fixture(case, protocol):
    rng = random.Random(f"{protocol['seed']}:{case['id']}")
    topics = protocol["background_topics"]
    distractors = []
    for i in range(case["distractors"]):
        number = i + 1
        if case["category"] == "multi_hop":
            text = (f"Team Relay {number} is based in City Port {number}." if i % 2
                    else f"Team Relay {number} builds Project Signal {number}.")
        else:
            text = (f"I checked the {rng.choice(topics)} on shelf {number:02d} "
                    "and ticked the routine maintenance card before lunch.")
        distractors.append({"id": f"d{i:02}", "text": text})
    if case["category"] == "long_history":
        return [distractors[0], *case["facts"], *distractors[1:]]
    stride = 4
    history = distractors[:]
    for i, fact in enumerate(case["facts"]):
        history.insert(1 + i * stride, fact)
    return history


def populate(database, index, graph, case, protocol, clock):
    history = fixture(case, protocol)
    workspace = case["id"]
    ids = {}
    started, cpu = perf_counter(), process_time()
    with database.connect() as db:
        db.execute("INSERT INTO workspaces VALUES(?)", (workspace,))
        conversation = conversations.create(db, workspace)
        for position, fact in enumerate(history):
            stamp = (clock - timedelta(days=len(history)-position)).isoformat()
            source = conversations.append(db, workspace, conversation, "user", fact["text"])
            key = str(uuid5(NAMESPACE_URL, f"ContextForge/final-v1/{workspace}/{fact['id']}"))
            ids.update({source: fact["id"], key: fact["id"]})
            db.execute(
                """INSERT INTO memories(id,workspace,content,kind,subject,attribute,importance,
                status,version,created,updated,source,valid_from,valid_until,unsafe_source)
                VALUES(?,?,?,?,?,?,0.5,?,1,?,?,?,?,?,?)""",
                (key, workspace, fact["text"], fact.get("kind", "fact"), "",
                 fact.get("attribute", ""), fact.get("status", "active"), stamp, stamp,
                 source, fact.get("valid_from"), fact.get("valid_until"),
                 int(has_control(fact["text"]))),
            )
            enqueue(db, workspace, key, 1)
    index.reconcile(workspace=workspace)
    setup = {"records": len(history), "sqlite_index_seconds": perf_counter() - started,
             "sqlite_index_cpu_seconds": process_time() - cpu}
    if graph is not None:
        started, cpu = perf_counter(), process_time()
        setup["graph_edges"] = graph.rebuild(workspace)
        setup["graph_build_seconds"] = perf_counter() - started
        setup["graph_build_runner_cpu_seconds"] = process_time() - cpu
    return conversation, ids, setup


def evaluate(flow, case, config, phase, conversation, ids, graph_pid):
    with flow.db.connect() as db:
        db.execute("DELETE FROM messages WHERE conversation=? AND workspace=? AND id NOT IN "
                   "(SELECT source FROM memories WHERE workspace=? AND source IS NOT NULL)",
                   (conversation, case["id"], case["id"]))
        db.execute("UPDATE memories SET frequency=0,last_retrieved=NULL WHERE workspace=?",
                   (case["id"],))
    request = {"workspace": case["id"], "conversation": conversation, "query": case["query"], "cap": CAP}
    flow.stages.clear()
    flow.provider_calls.clear()
    before = process_snapshot(graph_pid)
    started, cpu = perf_counter(), process_time()
    try:
        if phase == "retrieval":
            state = flow.preview(request)
        else:
            state = flow.graph.invoke(request)
    except Exception as exc:  # noqa: BLE001 - keep failed evaluation arms in the report
        row = {"status": "failed", "error_type": type(exc).__name__, "error": str(exc)}
    else:
        row = result_row(state, ids, flow.strategy)
    row.update(wall_seconds=perf_counter() - started, runner_cpu_seconds=process_time() - cpu)
    row.update(case=case["id"], category=case["category"], config=config, gold=case["gold"],
               stages=flow.stages.copy(), provider_calls=flow.provider_calls.copy(),
               resources_before=before, resources_after=process_snapshot(graph_pid))
    if row["status"] == "ok":
        if phase == "retrieval" and flow.provider_calls:
            raise RuntimeError("Offline evaluation called a provider")
        if phase == "live" and not flow.provider_calls:
            raise RuntimeError("Live evaluation did not attempt generation")
    return row


def result_row(state, ids, strategy):
    trace = state["trace"]
    candidates = state["candidates"]
    if strategy in {"history", "window"}:
        ranked = [row["id"] for row in reversed(candidates)]
    else:
        ranked = [row["id"] for row in candidates
                  if row["reason"] == "candidate" and admissible_memory(row)]
    return {
        "status": "ok" if trace["input_tokens"] + OUTPUT <= LIMIT else "exceeds_context",
        "top_at_k": [ids[key] for key in ranked[:K]],
        "packed": [ids[key] for key in trace["selected"]],
        "estimated_input": trace["input_tokens"],
        "memory_budget": trace["budget"],
        "packed_estimated_memory": trace.get("memory_tokens"),
        "compression": trace.get("compression"),
        "graph": {k: v for k, v in trace.get("graph", {}).items() if k != "paths"},
        "graph_paths_packed": sum(bool(row.get("graph_paths")) and row["reason"] == "selected"
                                  for row in trace.get("candidates", [])),
        "searches": state.get("searches", 0),
        "answer": state.get("answer"),
        "usage": state["usage"],
        "warnings": state["warnings"],
    }


def ollama_status(client):
    response = client.get("/api/status")
    body = response.json() if response.is_success else {}
    return {"http_code": response.status_code, "cloud": body.get("cloud")}


def source_revision():
    return {
        "product_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "product_dirty": bool(subprocess.check_output([
            "git", "status", "--porcelain", "--untracked-files=no", "--",
            "backend", "contextforge", "benchmarks", "scripts/model.py", "pyproject.toml", "uv.lock",
        ]).strip()),
    }


def run(args):
    raw = DATA.read_bytes()
    protocol = json.loads(raw)
    clock = datetime.fromisoformat(protocol["clock"])
    cases = {case["id"]: case for case in protocol["cases"]}
    assert len(cases) == 27
    assert len({cases[key]["category"] for key in protocol["live_order"]}) == 9
    flags = {key: dict(zip(FLAGS, values, strict=True)) for key, values in CONFIGS.items()}
    rows, setup = [], []
    phases = ("retrieval", "live") if args.live else ("retrieval",)
    report = {
        "dataset_version": protocol["version"], "dataset_sha256": hashlib.sha256(raw).hexdigest(),
        "seed": protocol["seed"], "clock": protocol["clock"], "configuration": flags, "k": K,
        "cap": CAP, "window": WINDOW, "temperature": 0, "context_limit": LIMIT,
        "output_reserve": OUTPUT, "model": MODEL, "embedding_revision": MODEL_REVISION,
        "agent_limits": AgentLimits().model_dump(), "python": platform.python_version(),
        **source_revision(),
        "execution": "Phase order retrieval then live. Rotate arms left by case index per phase.",
        "rows": rows, "setup": setup,
    }
    if args.live:
        with httpx.Client(base_url="http://127.0.0.1:11434", timeout=10, trust_env=False) as client:
            report["ollama_version"] = client.get("/api/version").raise_for_status().json()["version"]
            report["ollama_cloud"] = ollama_status(client)
            tags = client.get("/api/tags").raise_for_status().json()["models"]
            report["model_digest"] = next(item["digest"] for item in tags if item["name"] == MODEL)
    for phase in phases:
        with TemporaryDirectory(prefix=f"contextforge-final-{phase}-") as path:
            db = Database(path)
            index = Index(path, db)
            graph = KnowledgeGraph(db, args.neo4j_uri, os.environ["CONTEXTFORGE_NEO4J_PASSWORD"])
            try:
                graph.ensure_schema()
                with graph.driver.session(database="neo4j") as session:
                    report["neo4j"] = session.run("CALL dbms.components()").single().data()
                start, cpu = perf_counter(), process_time()
                index.embed(["Synthetic warmup for field equipment."])
                warm = {"phase": phase, "embedding_wall_seconds": perf_counter() - start,
                        "embedding_cpu_seconds": process_time() - cpu}
                keys = list(CONFIGS)
                workflows = {key: EvaluationWorkflow(db, index, cfg, graph, clock)
                             for key, cfg in CONFIGS.items()}
                if phase == "live":
                    start = perf_counter()
                    response = workflows["default"].llm.invoke([
                        ("human", "What color is a ripe lemon? Give one word.")
                    ])
                    warm.update(provider_wall_seconds=perf_counter() - start,
                                provider_usage=response.usage_metadata, provider_calls=1)
                setup.append(warm)
                order = protocol["live_order"] if phase == "live" else list(cases)
                for number, key in enumerate(order):
                    before = process_snapshot(args.neo4j_pid)
                    case = cases[key]
                    conversation, ids, cost = populate(db, index, graph, case, protocol, clock)
                    setup.append(dict(cost, phase=phase, case=key, resources_before=before,
                                      resources_after=process_snapshot(args.neo4j_pid)))
                    rotation = number % len(keys)
                    for config in keys[rotation:] + keys[:rotation]:
                        row = evaluate(workflows[config], case, config, phase, conversation, ids,
                                       args.neo4j_pid)
                        rows.append(dict(row, phase=phase))
                    print(f"{phase} {number + 1}/{len(order)} {key}", flush=True)
                    args.output.write_text(json.dumps(report, indent=2) + "\n")
            finally:
                graph.close()
                index.client.close()
    report["runner_peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    args.output.write_text(json.dumps(report, indent=2) + "\n")


def equal_budget(output):
    revision = source_revision()
    raw = DATA.read_bytes()
    protocol = json.loads(raw)
    clock = datetime.fromisoformat(protocol["clock"])
    modes = {
        "semantic_rag": "semantic",
        "hybrid_rag": "hybrid",
        "default": "contextforge",
        "default_temporal_off": "contextforge",
    }
    rows = []
    with TemporaryDirectory(prefix="contextforge-final-equal-") as path:
        database = Database(path)
        index = Index(path, database)
        try:
            index.embed(["Synthetic warmup for field equipment."])
            for number, case in enumerate(protocol["cases"]):
                _, ids, _ = populate(database, index, None, case, protocol, clock)
                order = list(modes)
                rotation = number % len(order)
                for config in order[rotation:] + order[:rotation]:
                    temporal = config == "default"
                    started = perf_counter()
                    candidates = retrieve(database, index, case["id"], case["query"], clock=clock,
                                          strategy=modes[config], temporal=temporal)
                    retrieval_seconds = perf_counter() - started
                    started = perf_counter()
                    _, trace = pack(case["query"], [], candidates, BUDGET, fixed_budget=True,
                                    temporal=temporal)
                    packing_seconds = perf_counter() - started
                    rows.append({
                        "case": case["id"], "config": config, "gold": case["gold"],
                        "top_at_k": [ids[r["id"]] for r in candidates
                                     if r["reason"] == "candidate" and admissible_memory(r)][:K],
                        "packed": [ids[key] for key in trace["selected"]],
                        "estimated_input": trace["input_tokens"],
                        "retrieval_seconds": retrieval_seconds,
                        "packing_seconds": packing_seconds,
                    })
        finally:
            index.client.close()
    output.write_text(json.dumps({
        **revision,
        "dataset_sha256": hashlib.sha256(raw).hexdigest(), "k": K, "evidence_budget": BUDGET,
        "recent_turns": 0, "provider_calls": 0, "rows": rows,
    }, indent=2) + "\n")
    print(f"{len(rows)} retrieval and packing comparisons under a common {BUDGET}-token cap.")


def stress(output):
    revision = source_revision()
    raw = STRESS_FIXTURE.read_bytes()
    random_seed = json.loads(raw)["seed"]
    rng = random.Random(random_seed)
    corpus = [
        f"Shipment {i:05d} was checked at station {rng.randrange(1000):03d} during the morning inspection."
        for i in range(10000)
    ]
    result = measure_scale(corpus, rng.sample(range(10000), 20), seed, percentile)
    output.write_text(json.dumps(dict(
        result, **revision, suite="final-stress-10k", flags=dict(zip(FLAGS, CONFIGS["default"], strict=True)),
        seed=random_seed, corpus_sha256=hashlib.sha256("\n".join(corpus).encode()).hexdigest(),
        fixture_sha256=hashlib.sha256(raw).hexdigest(), embedding_revision=MODEL_REVISION,
        k=K, fixed_packing_budget=BUDGET, provider_calls=0,
    ), indent=2) + "\n")
    print("10,000 records, 20 original shipment queries, and reopen parity passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--live", action="store_true")
    modes.add_argument("--stress", action="store_true")
    modes.add_argument("--equal", action="store_true")
    parser.add_argument("--neo4j-uri", default="bolt://127.0.0.1:17688")
    parser.add_argument("--neo4j-pid", type=int)
    parser.add_argument("--output", required=True, type=Path)
    arguments = parser.parse_args()
    if arguments.output.exists() or arguments.output.is_symlink():
        parser.error(f"output already exists: {arguments.output}")
    if arguments.stress:
        stress(arguments.output)
    elif arguments.equal:
        equal_budget(arguments.output)
    else:
        run(arguments)
