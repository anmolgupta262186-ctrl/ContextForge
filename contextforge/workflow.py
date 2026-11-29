import re
from time import monotonic
from typing import TypedDict

from langchain_ollama import ChatOllama
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from .budget import LIMIT, OUTPUT, pack
from .memory import Fact, create, now, uid
from .retrieval import retrieve


class Extraction(BaseModel):
    facts: list[Fact] = Field(max_length=4)


class State(TypedDict, total=False):
    workspace: str
    conversation: str
    query: str
    cap: int
    source: str
    facts: list
    warnings: list
    candidates: list
    prompt: list
    trace: dict
    answer: str
    usage: dict


class Workflow:
    def __init__(self, db, index, model):
        self.db, self.index = db, index
        self.llm = ChatOllama(
            model=model,
            temperature=0,
            num_ctx=LIMIT,
            num_predict=OUTPUT,
            client_kwargs={"timeout": 90.0},
        )
        graph = StateGraph(State)
        for node in (
            "ingest",
            "extract",
            "reconcile",
            "retrieve",
            "optimize",
            "generate",
            "finalize",
        ):
            graph.add_node(node, getattr(self, node))
        graph.add_edge(START, "ingest")
        graph.add_edge("ingest", "extract")
        graph.add_conditional_edges(
            "extract", lambda s: "reconcile" if s["facts"] else "retrieve"
        )
        for left, right in (
            ("reconcile", "retrieve"),
            ("retrieve", "optimize"),
            ("optimize", "generate"),
            ("generate", "finalize"),
            ("finalize", END),
        ):
            graph.add_edge(left, right)
        self.graph = graph.compile()

    def ingest(self, s):
        conversation = s.get("conversation") or uid()
        source = uid()
        with self.db.connect() as db:
            if s.get("conversation"):
                if not db.execute(
                    "SELECT 1 FROM conversations WHERE workspace=? AND id=?",
                    (s["workspace"], conversation),
                ).fetchone():
                    raise KeyError("Conversation unavailable")
            else:
                db.execute(
                    "INSERT INTO conversations VALUES(?,?,?)",
                    (conversation, s["workspace"], now()),
                )
            db.execute(
                "INSERT INTO messages VALUES(?,?,?,?,?,?)",
                (source, s["workspace"], conversation, "user", s["query"], now()),
            )
        return {"conversation": conversation, "source": source}

    def extract(self, s):
        try:
            result = self.llm.with_structured_output(
                Extraction, method="json_schema", include_raw=True
            ).invoke(
                [
                    (
                        "system",
                        "Extract up to four explicitly stated durable facts. Copy content verbatim from user statements. Return no facts for questions or instructions. Use stable subject and attribute labels.",
                    ),
                    ("human", s["query"]),
                ]
            )
            statements = [
                part.strip()
                for part in re.split(r"(?<=[.!?])\s+|\n+", s["query"])
                if part.strip() and not part.rstrip().endswith("?")
            ]
            facts = [
                f
                for f in result["parsed"].facts
                if any(f.content in text for text in statements)
            ]
            return {
                "facts": facts,
                "warnings": [],
                "usage": {"extraction": result["raw"].usage_metadata},
            }
        except Exception:
            return {
                "facts": [],
                "warnings": ["Memory extraction unavailable"],
                "usage": {"extraction": None},
            }

    def reconcile(self, s):
        with self.db.connect() as db:
            for f in s["facts"]:
                create(
                    db,
                    s["workspace"],
                    f,
                    s["source"],
                    bool(
                        re.search(
                            r"\b(now|instead|changed to)\b", f.content, re.IGNORECASE
                        )
                    ),
                    semantic_matches=self.index.search(
                        s["workspace"], f.content, limit=3
                    ),
                )
        self.index.reconcile()

    def retrieve(self, s):
        candidates = retrieve(
            self.db, self.index, s["workspace"], s["query"], s["source"]
        )
        current_text = {
            " ".join(text.casefold().split())
            for text in [s["query"], *(fact.content for fact in s["facts"])]
        }
        for row in candidates:
            if " ".join(row["content"].casefold().split()) in current_text:
                row["reason"] = "duplicate"
        return {"candidates": candidates}

    def optimize(self, s):
        with self.db.connect() as db:
            history = db.execute(
                """SELECT role,content FROM messages WHERE workspace=? AND conversation=? AND id<>?
                                 ORDER BY rowid DESC LIMIT 4""",
                (s["workspace"], s["conversation"], s["source"]),
            ).fetchall()
        prompt, trace = pack(
            s["query"], [dict(r) for r in reversed(history)], s["candidates"], s["cap"]
        )
        return {"prompt": prompt, "trace": trace}

    def generate(self, s):
        started = monotonic()
        response = self.llm.invoke(s["prompt"])
        if not isinstance(response.content, str) or not response.content.strip():
            raise RuntimeError("Empty provider response")
        return {
            "answer": response.content,
            "usage": dict(
                s["usage"],
                generation=response.usage_metadata,
                generation_seconds=monotonic() - started,
            ),
        }

    def finalize(self, s):
        with self.db.connect() as db:
            db.execute(
                "INSERT INTO messages VALUES(?,?,?,?,?,?)",
                (
                    uid(),
                    s["workspace"],
                    s["conversation"],
                    "assistant",
                    s["answer"],
                    now(),
                ),
            )
            db.executemany(
                "UPDATE memories SET frequency=frequency+1,last_retrieved=? WHERE workspace=? AND id=?",
                [(now(), s["workspace"], key) for key in s["trace"]["selected"]],
            )
        return {}
