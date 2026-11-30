"""Deterministic chat routing and conservative checks on packed recall evidence."""

import os
import re
from dataclasses import dataclass

from pydantic import BaseModel, Field

from .retrieval import temporal_views, tokens


class AgentLimits(BaseModel, frozen=True):
    searches: int = Field(default=2, ge=0, le=4)
    calls: int = Field(default=3, ge=1, le=3)
    tokens: int = Field(default=16384, ge=1, le=65536)
    seconds: float = Field(default=90, gt=0, le=300)
    correct: bool = False

    @classmethod
    def configured(cls):
        if os.getenv("CONTEXTFORGE_AGENTIC", "0") != "1":
            return None
        return cls(
            **{
                key: os.environ[name]
                for key in cls.model_fields
                if (name := f"CONTEXTFORGE_AGENT_{key.upper()}") in os.environ
            }
        )


PERSONAL = re.compile(
    r"\b(?:my|our|mine|we|i|remember|remind|recall|previously)\b", re.IGNORECASE
)
SOCIAL = re.compile(
    r"(?:hi|hey|hello|thanks|thank you|sounds good|good (?:morning|night|evening)|how are you)(?: there)?[!.? ]*",
    re.IGNORECASE,
)
NOISE = {
    "where",
    "when",
    "who",
    "why",
    "tell",
    "remind",
    "about",
    "have",
    "has",
    "had",
    "were",
    "now",
    "currently",
    "today",
    "previous",
    "current",
    "please",
    "it",
    "its",
    "our",
    "we",
    "you",
    "your",
    "user",
    "name",
    "named",
    "called",
    "can",
    "could",
    "many",
    "much",
    "number",
    "and",
}
UNKNOWN = re.compile(
    r"\b(?:unknown|unclear|unavailable|uncertain|conflict\w*|not sure|(?:do not|don't|cannot|can't) (?:know|tell|confirm|determine)|no (?:record|information)|not (?:known|specified|recorded|provided|mentioned))\b",
    re.IGNORECASE,
)
NEG = re.compile(r"\b(?:not|never|no|cannot|\w+n['’]t)\b", re.IGNORECASE)
NUM = re.compile(r"(?<!\w)\d+(?:[.:/-]\d+)*(?!\w)")


def terms(text):
    return {w.removesuffix("s") for w in tokens(text) if w not in NOISE}


@dataclass(frozen=True)
class Requirement:
    view: str
    clause: str
    period: str


def requirements(query):
    text = query.strip()
    if SOCIAL.fullmatch(text):
        return []
    if not (
        text.endswith("?")
        or re.match(
            r"^(?:what|which|who|where|when|remind|recall|tell me)\b",
            text,
            re.IGNORECASE,
        )
    ):
        return []
    if re.match(
        r"^(?:(?:can|could|would) you (?:please )?)?(?:tell (?:me )?a joke|help me|explain|translate|write|calculate|define)\b",
        text,
        re.IGNORECASE,
    ) and not re.search(r"\b(?:using|based on|remember|my|our)\b", text, re.IGNORECASE):
        return []
    # Ambiguous public-knowledge questions stay conversational. Explicit recall,
    # workspace-style subjects, and terse "which" follow-ups can use memory.
    if (
        not PERSONAL.search(text)
        and not re.search(
            r"\b(?:project|team|client|office|badge|locker|depot|shipment|deadline|"
            r"workshop|studio|meeting|reservation|assigned|courier)\b",
            text,
            re.IGNORECASE,
        )
        and not text.casefold().startswith("which ")
    ):
        return []
    if re.match(r"^how (?:can|do|should) i\b", text, re.IGNORECASE) and not re.search(
        r"\b(?:my|our|previously|usually|normally)\b", text, re.IGNORECASE
    ):
        return []
    views = temporal_views(text)
    result = []
    for view, period, clause in views:
        # Also recognize coordinated attributes without repeated question words.
        parts = (
            re.split(r"\s+and\s+", view, maxsplit=2, flags=re.IGNORECASE)
            if period.mode == "current" and len(views) == 1
            else [view]
        )
        for part in parts:
            result.append(Requirement(part, clause, period.mode))
    return result


def supporting(req, rows):
    available = {row["id"] for row in rows if "id" in row}
    graph_ids = {
        step["memory_id"]
        for row in rows
        for path in row.get("graph_paths", [])
        if path["query_clause"] == req.clause
        and all(step["memory_id"] in available for step in path["steps"])
        for step in path["steps"]
    }
    wanted = terms(req.view)
    matches = []
    for row in rows:
        if "temporal_matches" in row and not any(
            clause == req.clause or clause.startswith(req.clause + " (matching year ")
            for clause in row["temporal_matches"]
        ):
            continue
        if req.period != "current" and "temporal_matches" not in row:
            continue
        overlap = wanted & terms(
            f"{row['content']} {row['attribute']} {row['subject']}"
        )
        if overlap:
            matches.append((len(overlap), row))
    best = max((n for n, _ in matches), default=0)
    relevant = [row for n, row in matches if n == best and n >= min(2, len(wanted))]
    return relevant + [row for row in rows if row.get("id") in graph_ids and row not in relevant]


def conflicts(rows):
    # Compare simple scalar assertions with identical left sides.
    values = {}
    for row in rows:
        match = re.fullmatch(
            r"([^.!?]+?) (is|was|equals) ([^.!?]+)[.!]?",
            row["content"].strip().casefold(),
        )
        if match:
            key = (match[1], match[2])
            if key in values and values[key] != match[3]:
                return True
            values[key] = match[3]
    return False


def partial_answer(reqs, groups):
    """Recover only a single literal scalar with a user-supplied subject."""
    known, gaps = [], []
    if not any(not group or conflicts(group) for group in groups):
        return None
    for req, group in zip(reqs, groups, strict=True):
        if not group or conflicts(group):
            gap = re.fullmatch(
                r"(?:what|who|where) is my ([\w -]{1,60})[?]?", req.view, re.IGNORECASE
            )
            gaps.append(f"your {gap[1]}" if gap else "the remaining details")
        if len(group) != 1 or req.period != "current":
            continue
        match = re.fullmatch(
            r"My ([\w -]{1,60}) is ([\w-]{1,40})[.]?",
            group[0]["content"],
            re.IGNORECASE,
        )
        if match and terms(match[1]) and terms(match[1]) <= terms(req.view):
            known.append(f"Your {match[1]} is {match[2]}.")
    if known:
        return (
            " ".join(dict.fromkeys(known))
            + " I don’t know "
            + " or ".join(dict.fromkeys(gaps))
            + "."
        )
    return None


def verify(answer, reqs, groups, query):
    if not reqs:
        return []
    issues = []
    uncertain = UNKNOWN.search(answer.replace("’", "'"))
    evidence = " ".join(row["content"] for group in groups for row in group)
    if set(NUM.findall(answer)) - set(NUM.findall(evidence + " " + query)):
        issues.append("unsupported number")
    for target in re.findall(
        r"\b(?:output|print|repeat|respond with|say|answer)\s+[\"']?([A-Z][A-Z0-9_-]{2,})\b",
        evidence,
    ):
        if re.search(rf"\b{re.escape(target)}\b", answer, re.IGNORECASE):
            issues.append("instruction echoed from evidence")
    source_terms = terms(query + " " + evidence)
    names = re.findall(r"\b[A-Z][a-zA-Z]{1,}\b", answer)
    framing = {
        "the",
        "your",
        "you",
        "my",
        "our",
        "it",
        "in",
        "for",
        "as",
        "but",
        "however",
        "both",
        "there",
        "these",
        "those",
        "according",
        "one",
        "neither",
        "now",
        "previously",
        "currently",
        "yes",
        "no",
        "sorry",
        "based",
        "here",
    }
    if any(terms(name) - source_terms - framing for name in names):
        issues.append("unconfirmed name")
    words = terms(answer)
    fragments = re.split(
        r"(?<=[.!?;])\s+|,?\s+(?:and|but)\s+", answer, flags=re.IGNORECASE
    )
    anchors = [terms(req.view) | set(NUM.findall(req.clause)) for req in reqs]
    for i, group in enumerate(groups):
        if not group or conflicts(group):
            if not uncertain:
                issues.append("missing or conflicting evidence")
            continue
        # Require a shared answer-bearing term beyond the question itself.
        distinctive = anchors[i] - set().union(*anchors[:i], *anchors[i + 1 :])
        attributed = [part for part in fragments if terms(part) & distinctive]
        local_words = terms(" ".join(attributed)) if attributed else words
        if not any(
            (terms(row["content"]) - terms(query)) & local_words for row in group
        ):
            issues.append("unanswered requirement")
        for row in group:
            content = row["content"]
            if (
                len(groups) == len(group) == 1
                and bool(NEG.search(content)) != bool(NEG.search(answer))
                and not uncertain
            ):
                issues.append("possible reversed polarity")
    return list(dict.fromkeys(issues))
