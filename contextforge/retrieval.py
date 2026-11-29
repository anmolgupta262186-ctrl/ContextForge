import math
import re
from datetime import UTC, datetime

from rank_bm25 import BM25Okapi

from .memory import records

STOP = set(
    "a an the is are am was to my me of in for what which how i do does did with on and or".split()
)
QUESTION_START = re.compile(
    r"^(?:what|which|who|where|when|why|how|can|could|would|do|tell me|remind me)\b",
    re.IGNORECASE,
)
QUESTION_JOIN = re.compile(
    r"\s+and\s+(?=(?:what|which|who|where|when|why|how|my|current)\b)",
    re.IGNORECASE,
)


def tokens(text):
    return [w for w in re.findall(r"\w+", text.casefold()) if w not in STOP]


def query_views(query):
    parts = re.split(r"(?<=\?)\s+", query.strip(), maxsplit=3)
    if len(parts) == 1 and QUESTION_START.match(parts[0]):
        parts = QUESTION_JOIN.split(parts[0], maxsplit=3)
    return [query, *(part for part in parts if len(parts) > 1 and tokens(part))]


def best_scores(target, scores):
    for key, score in scores.items():
        target[key] = max(target.get(key, score), score)


def retrieve(
    database, index, workspace, query, source=None, clock=None, strategy="contextforge"
):
    with database.connect() as db:
        rows = {
            r["id"]: r
            for r in records(db, workspace, "active")
            if source is None or r["source"] != source
        }
    if not rows:
        return []
    corpus = {}
    if strategy != "semantic":
        for key, row in rows.items():
            terms = tokens(row["content"])
            if strategy == "contextforge":
                # The relationship can be queried without naming its value.
                terms.extend(tokens(row["attribute"]))
            corpus[key] = terms
    bm25 = BM25Okapi(list(corpus.values())) if any(corpus.values()) else None
    dense, lexical, fusion = {}, {}, {}
    views = query_views(query) if strategy == "contextforge" else [query]
    for view, points in zip(views, index.search_many(workspace, views), strict=True):
        words = tokens(view)
        lexical_view = {}
        if words and bm25 is not None:
            scores = bm25.get_scores(words)
            terms = set(words)
            lexical_view = {
                k: float(score)
                for k, score in zip(corpus, scores)
                if terms.intersection(corpus[k])
            }
        dense_view = {
            # Qdrant Local cosine scores vary in the last float32 digits across calls.
            str(p.id): round(p.score, 6)
            for p in points
            if str(p.id) in rows and p.payload["version"] == rows[str(p.id)]["version"]
        }
        fused_view = {}
        for scores in (dense_view, lexical_view):
            for rank, key in enumerate(
                sorted(scores, key=lambda k: (-scores[k], k))[:30], 1
            ):
                fused_view[key] = fused_view.get(key, 0) + 1 / (60 + rank)
        # Take each memory's best intent instead of rewarding repeated appearances.
        best_scores(fusion, fused_view)
        best_scores(dense, dense_view)
        best_scores(lexical, lexical_view)
    if strategy in ("semantic", "hybrid"):
        pool = dense if strategy == "semantic" else fusion
        return [
            dict(rows[key], reason="candidate", score=pool[key])
            for key in sorted(pool, key=lambda k: (-pool[k], k))
        ]
    results = []
    now = clock or datetime.now(UTC)
    for key, rrf in fusion.items():
        row = rows[key]
        relevance = rrf * 61 / 2
        age = max(
            0,
            (
                now - datetime.fromisoformat(row["updated"])
            ).total_seconds()
            / 86400,
        )
        recency = 2 ** (-age / (365 if row["kind"] == "preference" else 30))
        freq = min(1, math.log1p(row["frequency"]) / math.log(21))
        score = 0.5 * relevance + 0.25 * row["importance"] + 0.15 * recency + 0.1 * freq
        results.append(
            dict(
                row,
                relevance=relevance,
                recency=recency,
                frequency_score=freq,
                score=score,
                cosine=dense.get(key),
                bm25=lexical.get(key),
                rrf=rrf,
                reason="candidate"
                if key in lexical or dense.get(key, 0) >= 0.35
                else "irrelevant",
            )
        )
    return sorted(results, key=lambda r: (-r["score"], r["id"]))
