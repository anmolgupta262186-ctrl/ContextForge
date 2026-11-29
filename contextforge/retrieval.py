import math
import re
from datetime import UTC, datetime

from rank_bm25 import BM25Okapi

from .memory import records

STOP = set(
    "a an the is are am was to my me of in for what which how i do does did with on and or".split()
)


def tokens(text):
    return [w for w in re.findall(r"\w+", text.casefold()) if w not in STOP]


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
    corpus = (
        {k: tokens(r["content"]) for k, r in rows.items()}
        if strategy != "semantic"
        else {}
    )
    words = tokens(query)
    lexical = {}
    if words and any(corpus.values()):
        scores = BM25Okapi(list(corpus.values())).get_scores(words)
        lexical = {
            k: float(score)
            for k, score in zip(corpus, scores)
            if set(words).intersection(corpus[k])
        }
    dense = {
        # Qdrant Local cosine scores vary in the last float32 digits across calls.
        str(p.id): round(p.score, 6)
        for p in index.search(workspace, query)
        if str(p.id) in rows and p.payload["version"] == rows[str(p.id)]["version"]
    }
    fusion = {}
    for scores in (dense, lexical):
        for rank, key in enumerate(
            sorted(scores, key=lambda k: (-scores[k], k))[:30], 1
        ):
            fusion[key] = fusion.get(key, 0) + 1 / (60 + rank)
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
