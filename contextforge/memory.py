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
    return " ".join(text.casefold().rstrip(" .!?").split())


def create(
    db, workspace, fact, source=None, explicit_update=False, semantic_matches=()
):
    normalized = normalized_content(fact.content)
    status = "active"
    rows = records(db, workspace) if source else records(db, workspace, "active")
    for row in rows:
        if (
            row["status"] != "superseded"
            and normalized == normalized_content(row["content"])
        ):
            return row
    near_versions = {
        (str(point.id), point.payload["version"])
        for point in semantic_matches
        if point.score >= 0.94
    }
    for row in rows:
        if row["status"] != "active":
            continue
        keyed = (
            fact.subject
            and fact.attribute
            and (fact.subject.casefold(), fact.attribute.casefold())
            == (row["subject"].casefold(), row["attribute"].casefold())
        )
        if keyed:
            if explicit_update:
                revise(db, row, "superseded")
                db.execute(
                    "UPDATE memories SET status='superseded',version=version+1,updated=? WHERE workspace=? AND id=?",
                    (now(), workspace, row["id"]),
                )
                enqueue(db, workspace, row["id"], row["version"] + 1)
            else:
                status = "review"
        elif (row["id"], row["version"]) in near_versions or (
            SequenceMatcher(None, normalized, normalized_content(row["content"])).ratio()
            > 0.94
        ):
            # Nearly identical values can be contradictory; preserve both for review.
            status = "review"
    memory = uid()
    stamp = now()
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
