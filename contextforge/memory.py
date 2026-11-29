"""Scoped SQL operations. All index mutations enter the outbox in the same transaction."""

import json
from datetime import UTC, datetime
from difflib import SequenceMatcher
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


def now():
    return datetime.now(UTC).isoformat()


def uid():
    return str(uuid4())


MemoryKind = Literal["fact", "preference", "project", "episode"]


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    content: str = Field(min_length=1, max_length=1500)
    kind: MemoryKind = "fact"
    subject: str = Field(default="", max_length=100)
    attribute: str = Field(default="", max_length=100)
    importance: float = Field(default=0.5, ge=0, le=1)


def records(db, workspace, status=None):
    sql = "SELECT * FROM memories WHERE workspace=?"
    params = [workspace]
    if status:
        sql += " AND status=?"
        params.append(status)
    return [dict(r) for r in db.execute(sql + " ORDER BY created,id", params)]


def one(db, workspace, memory):
    row = db.execute(
        "SELECT * FROM memories WHERE workspace=? AND id=?", (workspace, memory)
    ).fetchone()
    if row is None:
        raise KeyError("Memory unavailable")
    return dict(row)


def enqueue(db, workspace, memory, version):
    db.execute(
        "INSERT OR REPLACE INTO index_jobs(memory,workspace,version) VALUES(?,?,?)",
        (memory, workspace, version),
    )


def revise(db, row, reason):
    db.execute(
        "INSERT INTO revisions(workspace,memory,snapshot,reason,created) VALUES(?,?,?,?,?)",
        (row["workspace"], row["id"], json.dumps(row), reason, now()),
    )


def normalized_content(text):
    return " ".join(text.casefold().split()).rstrip(" .!?")


def near_text(left, right):
    matcher = SequenceMatcher(None, left, right)
    # Both quick ratios upper-bound the full score and can rule out a match.
    return (
        matcher.real_quick_ratio() > 0.94
        and matcher.quick_ratio() > 0.94
        and matcher.ratio() > 0.94
    )


def exact_content(db, workspace, normalized_texts):
    return {
        text
        for row in db.execute(
            "SELECT content FROM memories WHERE workspace=? AND status IN ('active','review')",
            (workspace,),
        )
        if (text := normalized_content(row["content"])) in normalized_texts
    }


def create(
    db, workspace, fact, source=None, explicit_update=False, semantic_matches=()
):
    normalized = normalized_content(fact.content)
    status = "active"
    with_review = "('active','review')" if source else "('active')"
    rows = [
        (dict(row), normalized_content(row["content"]))
        for row in db.execute(
            f"SELECT * FROM memories WHERE workspace=? AND status IN {with_review} ORDER BY created,id",
            (workspace,),
        )
    ]
    for row, text in rows:
        if normalized == text:
            return row
    if callable(semantic_matches):
        semantic_matches = semantic_matches() if rows else ()
    near_versions = {
        (str(point.id), point.payload["version"])
        for point in semantic_matches
        if point.score >= 0.94
    }
    replaced = []
    for row, text in rows:
        if row["status"] != "active":
            continue
        keyed = (
            fact.subject
            and fact.attribute
            and (fact.subject.casefold(), fact.attribute.casefold())
            == (row["subject"].casefold(), row["attribute"].casefold())
        )
        if keyed:
            if explicit_update and (source is None or source != row["source"]):
                replaced.append(row)
            else:
                status = "review"
        elif (row["id"], row["version"]) in near_versions or near_text(normalized, text):
            # Nearly identical values can be contradictory; preserve both for review.
            status = "review"
    memory = uid()
    stamp = now()
    if status == "active" and len(replaced) == 1:
        row = replaced[0]
        revise(db, row, "superseded")
        db.execute(
            "UPDATE memories SET status='superseded',version=version+1,updated=? WHERE workspace=? AND id=?",
            (stamp, workspace, row["id"]),
        )
        enqueue(db, workspace, row["id"], row["version"] + 1)
    elif replaced:
        status = "review"
    db.execute(
        """INSERT INTO memories(id,workspace,content,kind,subject,attribute,importance,status,version,source,created,updated)
                  VALUES(?,?,?,?,?,?,?,?,1,?,?,?)""",
        (
            memory,
            workspace,
            fact.content,
            fact.kind,
            fact.subject,
            fact.attribute,
            fact.importance,
            status,
            source,
            stamp,
            stamp,
        ),
    )
    enqueue(db, workspace, memory, 1)
    return one(db, workspace, memory)


def edit(db, workspace, memory, fact):
    row = one(db, workspace, memory)
    revise(db, row, "manual edit")
    db.execute(
        """UPDATE memories SET content=?,kind=?,subject=?,attribute=?,importance=?,updated=?,version=version+1
                  WHERE workspace=? AND id=?""",
        (
            fact.content,
            fact.kind,
            fact.subject,
            fact.attribute,
            fact.importance,
            now(),
            workspace,
            memory,
        ),
    )
    enqueue(db, workspace, memory, row["version"] + 1)
    return one(db, workspace, memory)


def delete(db, workspace, memory):
    row = one(db, workspace, memory)
    db.execute("DELETE FROM memories WHERE workspace=? AND id=?", (workspace, memory))
    enqueue(db, workspace, memory, row["version"] + 1)
