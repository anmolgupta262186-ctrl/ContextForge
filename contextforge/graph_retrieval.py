"""Convert bounded Neo4j paths into authoritative SQLite evidence."""

from time import monotonic

from .graph_rules import assertion, route
from .temporal import eligible


def supported_path(path, rows, period, clock):
    starts, ends = [], []
    for edge in path:
        row = rows.get(edge.memory)
        if not row or row["version"] != edge.version or row["source"] != edge.source:
            return False
        fact = assertion(row)
        if (
            not fact
            or not eligible(row, period, clock)
            or fact.relation != edge.relation
        ):
            return False
        keys = (fact.left, fact.right) if edge.forward else (fact.right, fact.left)
        if keys != (edge.source_key, edge.target_key):
            return False
        if row["valid_from"]:
            starts.append(row["valid_from"])
        if row["valid_until"]:
            ends.append(row["valid_until"])
    if period.mode == "current":
        return True
    # A historical chain must have been true concurrently somewhere inside the query period.
    if period.start:
        starts.append(period.start)
    ends.append(min(period.end or clock, clock))
    return bool(starts and max(starts) < min(ends))


def graph_evidence(db, graph, workspace, plans, source, clock, metrics):
    started = monotonic()
    evidence, rows, matched = {}, {}, {}
    attempts = 0
    unavailable = False
    for view, period, clause in plans:
        if period.mode not in {"current", "dated"} or (request := route(view)) is None:
            continue
        attempts += 1
        paths = graph.paths(workspace, request, period, clock, source)
        if paths is None:
            unavailable = True
            evidence, rows, matched = {}, {}, {}
            break
        ids = sorted({edge.memory for path in paths for edge in path} - rows.keys())
        if ids:
            placeholders = ",".join("?" for _ in ids)
            rows.update(
                (row["id"], dict(row))
                for row in db.execute(
                    f"""SELECT * FROM memories WHERE workspace=? AND id IN ({placeholders})
                        AND (? IS NULL OR source IS NOT ?)""",
                    (workspace, *ids, source, source),
                )
            )
        for path in paths:
            if not supported_path(path, rows, period, clock):
                continue
            explanation = {
                "reason": "Explicit relationship match"
                if len(path) == 1
                else "Source for a linked relationship path",
                "query_clause": clause,
                "steps": [edge.trace() for edge in path],
            }
            for edge in path:
                reasons = evidence.setdefault(edge.memory, [])
                if explanation not in reasons and len(reasons) < 4:
                    reasons.append(explanation)
                if clause not in matched.setdefault(edge.memory, []):
                    matched[edge.memory].append(clause)
    metrics.update(
        status="unavailable"
        if unavailable
        else "used"
        if evidence
        else "no_matches"
        if attempts
        else "skipped",
        queries=attempts,
        evidence_count=len(evidence),
        elapsed_ms=(monotonic() - started) * 1000,
    )
    return {key: rows[key] for key in evidence}, evidence, matched
