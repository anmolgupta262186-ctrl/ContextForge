import math
import re
from datetime import UTC, datetime
from heapq import nsmallest

from rank_bm25 import BM25Okapi

from .evidence import admissible_memory
from .graph_retrieval import graph_evidence
from .memory import public_record
from .temporal import (
    MONTH_ONLY,
    REFERENCE,
    VAGUE,
    eligible,
    month_matches,
    query_period,
    stamp,
)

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
    scope = searchable_status(strategy)
    for row in db.execute(
        f"""SELECT id,content,attribute FROM memories
           WHERE workspace=? AND {scope} AND (? IS NULL OR source IS NOT ?)
           ORDER BY created,id""",
        (workspace, excluded_source, excluded_source),
    ):
        words = tokens(row["content"])
        if strategy.startswith("contextforge"):
            words.extend(tokens(row["attribute"]))
        ids.append(row["id"])
        terms.append([vocabulary.setdefault(word, word) for word in words])
    return ids, BM25Okapi(terms) if any(terms) else None


def searchable_status(strategy):
    if strategy == "contextforge-history":
        return "(status='active' OR (status='superseded' AND valid_until IS NOT NULL))"
    return "status='active'"


def lexical_snapshot(database, db, workspace, strategy, source):
    # This lock also orders snapshot creation so older readers cannot refill the cache
    # after a newer reader. The caller keeps the SQLite snapshot for candidate reads.
    with database.lexical_lock:
        scope = searchable_status(strategy)
        if source is not None and db.execute(
            f"SELECT 1 FROM memories WHERE workspace=? AND source=? AND {scope} LIMIT 1",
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


EXPLICIT_CURRENT = re.compile(r"\b(?:now|current|currently|today|at present)\b", re.I)


def explicitly_current(query):
    return bool(QUESTION_START.match(query.strip()) and EXPLICIT_CURRENT.search(query))


TEMPORAL_JOIN = re.compile(
    r"\s+and\s+(?=(?:now|currently|today|previously|in|during|as of)\b)", re.I
)
TIME_WORDS = re.compile(r"\b(?:now|currently|today|previously|formerly|used to)\b", re.I)
ELLIPTICAL_RECALL = re.compile(
    r"(?:what about|what (?:do|did) i (?:prefer|like|use|want|study))\W*", re.I
)


def temporal_views(query):
    # Split independent questions before associating calendar constraints with each clause.
    clauses = query_views(query)[1:] or [query]
    parts = [child for clause in clauses for child in TEMPORAL_JOIN.split(clause, maxsplit=3)]
    views = []
    for part in parts[:4]:
        period = query_period(part)
        cleaned = TIME_WORDS.sub("", VAGUE.sub("", MONTH_ONLY.sub("", REFERENCE.sub("", part)))).strip()
        if views and (not tokens(cleaned) or ELLIPTICAL_RECALL.fullmatch(cleaned)):
            view = views[-1][0]
        else:
            view = cleaned or part
        views.append((view, period, part))
    return views


def collect_scores(
    database, index, workspace, query, source, strategy, clock, temporal, graph, graph_trace
):
    dense, lexical, fusion, matched, graph_paths = {}, {}, {}, {}, {}
    plans = temporal_views(query) if temporal and strategy == "contextforge" else []
    if graph is not None:
        graph_trace.update(status="skipped", queries=0, evidence_count=0, elapsed_ms=0)
    graph_plans = plans
    historical = any(period.mode != "current" for _, period, _ in plans)
    views = query_views(query) if strategy == "contextforge" else [query]
    with database.connect() as db:
        db.execute("BEGIN")
        dated_current = plans and db.execute(
            """SELECT 1 FROM memories WHERE workspace=? AND status='active'
               AND (valid_from IS NOT NULL OR valid_until IS NOT NULL)
               AND (valid_from>? OR valid_until<=?) LIMIT 1""",
            (workspace, clock, clock),
        ).fetchone()
        filters = None
        rows = {}
        corpus = "contextforge-history" if historical else strategy
        if historical or dated_current:
            if historical:
                views = [view for view, _, _ in plans]
            else:
                plans = [(view, plans[0][1], view) for view in views]
            scope = searchable_status(corpus)
            rows = {
                row["id"]: dict(row)
                for row in db.execute(
                    f"""SELECT * FROM memories WHERE workspace=? AND {scope}
                        AND (? IS NULL OR source IS NOT ?)""",
                    (workspace, source, source),
                )
            }
            filters = [
                {key for key, row in rows.items() if eligible(row, period, clock)}
                for _, period, _ in plans
            ]
            if not any(filters):
                return {}, dense, lexical, fusion, matched, graph_paths

        ids, bm25 = [], None
        if strategy != "semantic":
            ids, bm25 = lexical_snapshot(database, db, workspace, corpus, source)
            if not ids:
                return {}, dense, lexical, fusion, matched, graph_paths
        elif not db.execute(
            """SELECT 1 FROM memories WHERE workspace=? AND status='active'
               AND (? IS NULL OR source IS NOT ?) LIMIT 1""",
            (workspace, source, source),
        ).fetchone():
            return {}, dense, lexical, fusion, matched, graph_paths

        if filters is None:
            batches = index.search_many(workspace, views)
            rows = candidate_rows(db, workspace, source, {str(p.id) for batch in batches for p in batch})
        else:
            batches = index.search_periods(workspace, views, filters)
        for position, (view, points) in enumerate(zip(views, batches, strict=True)):
            allowed = None if filters is None else filters[position]
            words = tokens(view)
            lexical_view = {}
            if words and bm25 is not None:
                scores = bm25.get_scores(words)
                terms = set(words)
                lexical_view = {
                    key: float(score)
                    for key, score, frequencies in zip(ids, scores, bm25.doc_freqs, strict=True)
                    if (allowed is None or key in allowed) and not terms.isdisjoint(frequencies)
                }
            dense_view = {
                str(p.id): round(p.score, 6)
                for p in points
                if str(p.id) in rows and (allowed is None or str(p.id) in allowed)
                and (p.payload or {}).get("version") == rows[str(p.id)]["version"]
            }
            if historical:
                _, period, clause = plans[position]
                relevant = lexical_view.keys() | {key for key, score in dense_view.items() if score >= 0.35}
                if period.mode == "month":
                    years = {
                        year for key in relevant if admissible_memory(rows[key])
                        for year in month_matches(rows[key], period.month, clock)
                    }
                    if len(years) != 1:
                        continue
                    clause = f"{clause} (matching year {next(iter(years))})"
                for key in relevant:
                    matched.setdefault(key, []).append(clause)
                # Keep below-threshold historical evidence out of fusion for this clause.
                dense_view = {key: score for key, score in dense_view.items() if key in relevant}
            fused_view = {}
            for scores in (dense_view, lexical_view):
                top = nsmallest(30, scores, key=lambda key: (-scores[key], key))
                for rank, key in enumerate(top, 1):
                    fused_view[key] = fused_view.get(key, 0) + 1 / (60 + rank)
            best_scores(fusion, fused_view)
            best_scores(dense, dense_view)
            best_scores(lexical, lexical_view)
        if filters is None:
            rows.update(candidate_rows(db, workspace, source, fusion.keys() - rows.keys()))
        if graph is not None and graph_plans:
            graph_rows, graph_paths, graph_matches = graph_evidence(
                db, graph, workspace, graph_plans, source, clock, graph_trace
            )
            rows.update(graph_rows)
            # Prefer short paths and then diversify by memory ID. Apply one RRF vote per memory.
            ranked = sorted(graph_paths, key=lambda key: (
                min(len(path["steps"]) for path in graph_paths[key]), key,
            ))[:30]
            for rank, key in enumerate(ranked, 1):
                fusion[key] = fusion.get(key, 0) + 1 / (60 + rank)
                if historical:
                    labels = matched.setdefault(key, [])
                    labels.extend(clause for clause in graph_matches[key] if clause not in labels)
    return rows, dense, lexical, fusion, matched, graph_paths


def retrieve(
    database, index, workspace, query, source=None, clock=None, strategy="contextforge", *,
    temporal=True, graph=None, graph_trace=None,
):
    now = clock or datetime.now(UTC)
    instant = stamp(now)
    graph_trace = {} if graph_trace is None else graph_trace
    rows, dense, lexical, fusion, matched, graph_paths = collect_scores(
        database, index, workspace, query, source, strategy, instant, temporal, graph, graph_trace
    )
    if strategy in ("semantic", "hybrid"):
        pool = dense if strategy == "semantic" else fusion
        return [
            dict(rows[key], reason="candidate", score=pool[key])
            for key in sorted(pool, key=lambda k: (-pool[k], k))
        ]
    results = []
    for key, rrf in fusion.items():
        row = rows[key]
        relevance = min(1, rrf * 61 / 2)
        anchor = row["updated"]
        if temporal and row["valid_from"]:
            anchor = row["valid_from"]
        if key in matched and row["valid_until"]:
            # Historical evidence is ranked relative to its validity end.
            reference = min(now, datetime.fromisoformat(row["valid_until"]))
        else:
            reference = now
        anchor_time = datetime.fromisoformat(anchor)
        if anchor_time.tzinfo is None:
            anchor_time = anchor_time.replace(tzinfo=UTC)
        age = max(0, (reference - anchor_time).total_seconds() / 86400)
        recency = 2 ** (-age / (365 if row["kind"] == "preference" else 30))
        freq = min(1, math.log1p(row["frequency"]) / math.log(21))
        score = 0.5 * relevance + 0.25 * row["importance"] + 0.15 * recency + 0.1 * freq
        ranked = public_record(row, instant) if temporal else row
        if key in matched:
            ranked["temporal_matches"] = matched[key]
        if key in graph_paths:
            ranked["graph_paths"] = graph_paths[key]
        results.append(
            dict(
                ranked,
                relevance=relevance,
                recency=recency,
                frequency_score=freq,
                score=score,
                cosine=dense.get(key),
                bm25=lexical.get(key),
                rrf=rrf,
                reason="candidate"
                if key in graph_paths or key in lexical or dense.get(key, 0) >= 0.35
                else "irrelevant",
            )
        )
    return sorted(results, key=lambda r: (-r["score"], r["id"]))
