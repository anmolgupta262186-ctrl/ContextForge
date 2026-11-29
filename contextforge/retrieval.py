import math
import re
from datetime import UTC, datetime
from heapq import nsmallest

from rank_bm25 import BM25Okapi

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


LEXICAL_CACHE_SIZE = 4


def build_lexical(db, workspace, strategy, excluded_source=None):
    terms = []
    vocabulary = {}
    ids = []
    for row in db.execute(
        """SELECT id,content,attribute FROM memories
           WHERE workspace=? AND status='active' AND (? IS NULL OR source IS NOT ?)
           ORDER BY created,id""",
        (workspace, excluded_source, excluded_source),
    ):
        words = tokens(row["content"])
        if strategy == "contextforge":
            words.extend(tokens(row["attribute"]))
        ids.append(row["id"])
        terms.append([vocabulary.setdefault(word, word) for word in words])
    return ids, BM25Okapi(terms) if any(terms) else None


def lexical_snapshot(database, db, workspace, strategy, source):
    # This lock also orders snapshot creation so older readers cannot refill the cache
    # after a newer reader. The caller keeps the SQLite snapshot for candidate reads.
    with database.lexical_lock:
        if source is not None and db.execute(
            "SELECT 1 FROM memories WHERE workspace=? AND source=? AND status='active' LIMIT 1",
            (workspace, source),
        ).fetchone():
            return build_lexical(db, workspace, strategy, source)
        row = db.execute(
            "SELECT generation FROM lexical_generations WHERE workspace=?", (workspace,)
        ).fetchone()
        generation = row[0] if row else None
        cache = database.lexical_cache
        key = (workspace, strategy)
        if key not in cache or cache[key][0] != generation:
            # Release obsolete variants for this workspace as soon as any is used.
            for stale in list(cache):
                if stale[0] == workspace and cache[stale][0] != generation:
                    del cache[stale]
            cache[key] = (generation, build_lexical(db, workspace, strategy))
            if len(cache) > LEXICAL_CACHE_SIZE:
                cache.popitem(last=False)
        cache.move_to_end(key)
        return cache[key][1]


def candidate_rows(db, workspace, source, ids):
    if not ids:
        return {}
    placeholders = ",".join("?" for _ in ids)
    # Dense requests can return stale points. Check scope, status and version in SQLite.
    return {
        row["id"]: dict(row)
        for row in db.execute(
            f"""SELECT * FROM memories WHERE id IN ({placeholders})
                AND workspace=? AND status='active' AND (? IS NULL OR source IS NOT ?)""",
            (*ids, workspace, source, source),
        )
    }


def collect_scores(database, index, workspace, query, source, strategy):
    dense, lexical, fusion = {}, {}, {}
    views = query_views(query) if strategy == "contextforge" else [query]
    with database.connect() as db:
        db.execute("BEGIN")
        ids, bm25 = [], None
        if strategy != "semantic":
            ids, bm25 = lexical_snapshot(database, db, workspace, strategy, source)
            if not ids:
                return {}, dense, lexical, fusion
        elif not db.execute(
            """SELECT 1 FROM memories WHERE workspace=? AND status='active'
               AND (? IS NULL OR source IS NOT ?) LIMIT 1""",
            (workspace, source, source),
        ).fetchone():
            return {}, dense, lexical, fusion

        batches = index.search_many(workspace, views)
        rows = candidate_rows(db, workspace, source, {str(p.id) for batch in batches for p in batch})
        for view, points in zip(views, batches, strict=True):
            words = tokens(view)
            lexical_view = {}
            if words and bm25 is not None:
                scores = bm25.get_scores(words)
                terms = set(words)
                lexical_view = {
                    key: float(score)
                    for key, score, frequencies in zip(ids, scores, bm25.doc_freqs, strict=True)
                    if not terms.isdisjoint(frequencies)
                }
            dense_view = {
                # Qdrant Local cosine scores can vary in the last float32 digits.
                str(p.id): round(p.score, 6)
                for p in points
                if str(p.id) in rows and p.payload["version"] == rows[str(p.id)]["version"]
            }
            fused_view = {}
            for scores in (dense_view, lexical_view):
                top = nsmallest(30, scores, key=lambda key: (-scores[key], key))
                for rank, key in enumerate(top, 1):
                    fused_view[key] = fused_view.get(key, 0) + 1 / (60 + rank)
            best_scores(fusion, fused_view)
            best_scores(dense, dense_view)
            best_scores(lexical, lexical_view)
        rows.update(candidate_rows(db, workspace, source, fusion.keys() - rows.keys()))
    return rows, dense, lexical, fusion


def retrieve(
    database, index, workspace, query, source=None, clock=None, strategy="contextforge"
):
    rows, dense, lexical, fusion = collect_scores(database, index, workspace, query, source, strategy)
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
