"""Scoped SQL operations. All index mutations enter the outbox in the same transaction."""

import json
from datetime import UTC, datetime
from difflib import SequenceMatcher
from typing import Literal
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from .errors import RecordUnavailable
from .evidence import admissible_memory, has_control
from .temporal import fact_timing, stamp, state


def now():
    return stamp(datetime.now(UTC))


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
    valid_from: AwareDatetime | None = None
    valid_until: AwareDatetime | None = None

    @model_validator(mode="after")
    def validate_period(self):
        if self.valid_from and self.valid_until and self.valid_from >= self.valid_until:
            raise ValueError("Validity end must follow validity start")
        return self


def public_record(row, clock=None):
    return dict(row, temporal_state=state(row, clock or now()))


def bounds(fact):
    return tuple(stamp(value) if value is not None else None
                 for value in (fact.valid_from, fact.valid_until))


def overlaps(start, end, row, recorded):
    # A retrospective bounded claim can coexist with a later undated observation.
    # The observation timestamp is only a conflict check, never a stored boundary.
    if end and not row["valid_from"] and not row["valid_until"] and end <= row["created"]:
        return False
    if not start and not end and row["valid_until"] and row["valid_until"] <= recorded:
        return False
    return not (
        (end and row["valid_from"] and end <= row["valid_from"])
        or (start and row["valid_until"] and start >= row["valid_until"])
    )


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
        raise RecordUnavailable("Memory unavailable")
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
            """SELECT content FROM memories WHERE workspace=? AND unsafe_source=0
               AND status IN ('active','review')""",
            (workspace,),
        )
        if (text := normalized_content(row["content"])) in normalized_texts
    }


def create(
    db, workspace, fact, source=None, explicit_update=False, semantic_matches=()
):
    recorded = now()
    admissible = not has_control(fact.content)
    if source:
        message = db.execute(
            "SELECT created,content FROM messages WHERE workspace=? AND id=? AND role='user'",
            (workspace, source),
        ).fetchone()
        if message is None:
            raise RecordUnavailable("Source unavailable")
        if has_control(message["content"]):
            raise ValueError("Instruction-like source is ineligible for extraction")
        if not admissible:
            raise ValueError("Instruction-like fact is ineligible for extraction")
        recorded = stamp(datetime.fromisoformat(message["created"]))
    start, end, note, transition = fact_timing(fact.content, recorded)
    if explicit_update and not source and note is None and not start and not end:
        start, transition = recorded, True
    if {"valid_from", "valid_until"} & fact.model_fields_set:
        start, end = bounds(fact)
        if start or end:
            note = None
        transition = transition and start is not None
    normalized = normalized_content(fact.content)
    status = "review" if note else "active"
    rows = [
        (dict(row), normalized_content(row["content"]))
        for row in db.execute(
            """SELECT * FROM memories WHERE workspace=? AND (
                status IN ('active','review') OR valid_until IS NOT NULL
            ) ORDER BY created,id""",
            (workspace,),
        )
        if overlaps(start, end, row, recorded) and admissible_memory(row) == admissible
    ]
    for row, text in rows:
        if normalized != text:
            continue
        same_period = (start, end, note) == (
            row["valid_from"], row["valid_until"], row["temporal_note"]
        )
        same_current_transition = (
            transition and start == recorded and end is None
            and state(row, recorded) == "active" and row["valid_until"] is None
        )
        if same_period or same_current_transition:
            return row
    if callable(semantic_matches):
        semantic_matches = semantic_matches() if rows and status == "active" else ()
    near_versions = {
        (str(point.id), point.payload["version"])
        for point in semantic_matches
        if point.score >= 0.94
    }
    replaced = []
    for row, text in rows:
        if row["status"] == "review" or normalized == text:
            continue
        keyed = (
            fact.subject
            and fact.attribute
            and (fact.subject.casefold(), fact.attribute.casefold())
            == (row["subject"].casefold(), row["attribute"].casefold())
        )
        if keyed:
            previous_observation = row["valid_from"] or stamp(datetime.fromisoformat(row["created"]))
            if (transition and start and start <= recorded and start > previous_observation
                    and row["status"] == "active" and (source is None or source != row["source"])):
                replaced.append(row)
            else:
                status = "review"
                note = note or "overlapping values"
        elif (row["id"], row["version"]) in near_versions or near_text(normalized, text):
            status = "review"
            note = note or "possible conflicting value"

    memory = uid()
    created = now()
    if status == "active" and len(replaced) == 1:
        row = replaced[0]
        revise(db, row, "superseded")
        db.execute(
            """UPDATE memories SET status='superseded',valid_until=?,version=version+1,updated=?
               WHERE workspace=? AND id=?""",
            (start, created, workspace, row["id"]),
        )
        enqueue(db, workspace, row["id"], row["version"] + 1)
    elif replaced:
        status = "review"
        note = note or "multiple possible predecessors"
    db.execute(
        """INSERT INTO memories(id,workspace,content,kind,subject,attribute,importance,
                                status,version,source,created,updated,valid_from,valid_until,temporal_note)
           VALUES(?,?,?,?,?,?,?,?,1,?,?,?,?,?,?)""",
        (
            memory, workspace, fact.content, fact.kind, fact.subject, fact.attribute,
            fact.importance, status, source, created, created, start, end, note,
        ),
    )
    enqueue(db, workspace, memory, 1)
    return one(db, workspace, memory)


def edit(db, workspace, memory, fact):
    row = one(db, workspace, memory)
    start, end = bounds(fact)
    if not ({"valid_from", "valid_until"} & fact.model_fields_set):
        start, end = row["valid_from"], row["valid_until"]
    revise(db, row, "manual edit")
    db.execute(
        """UPDATE memories SET content=?,kind=?,subject=?,attribute=?,importance=?,valid_from=?,valid_until=?,updated=?,version=version+1
                  WHERE workspace=? AND id=?""",
        (
            fact.content,
            fact.kind,
            fact.subject,
            fact.attribute,
            fact.importance,
            start,
            end,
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
