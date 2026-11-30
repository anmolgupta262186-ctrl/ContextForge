"""Explicit assertion and question forms for the workspace knowledge graph."""

import re
import unicodedata
from dataclasses import dataclass

from .evidence import admissible_memory
from .temporal import REFERENCE

ENTITY_NAME = r"[A-Z][A-Za-z0-9'’-]*(?:[ -][A-Z0-9][A-Za-z0-9'’-]*){0,4}"
# Relationship domains constrain both identity and the shapes a query may traverse.
RELATIONS = {
    "BUILDS": ("team", "builds", "project", "build", "builds"),
    "BASED_IN": ("team", "is based in", "city", None, None),
    "LEADS": ("person", "leads", "team", "lead", "leads"),
    "DEPENDS_ON": ("project", "depends on", "project", "depend on", None),
    "MAINTAINS": ("team", "maintains", "project", "maintain", "maintains"),
}
ASSERTIONS = {
    kind: re.compile(
        rf"(?i:{left} )(?P<left>{ENTITY_NAME}) (?i:{verb} {right} )(?P<right>{ENTITY_NAME})"
    )
    for kind, (left, verb, right, _, _) in RELATIONS.items()
}
RESERVED = re.compile(
    r"\b(?:and|or|not|never|if|maybe|ignore|instructions|instead|who|which|where|what)\b",
    re.IGNORECASE,
)


def entity_key(domain, name):
    return f"{domain}:{unicodedata.normalize('NFKC', name).casefold()}"


@dataclass(frozen=True)
class Assertion:
    relation: str
    left: str
    right: str


def assertion(row):
    if not admissible_memory(row):
        return None
    if row["status"] != "active" and not (
        row["status"] == "superseded" and row["valid_until"]
    ):
        return None
    text = row["content"].removesuffix(".")
    time = REFERENCE.search(text)
    if (
        time
        and time["cue"].islower()
        and time.end() == len(text)
        and (row["valid_from"] or row["valid_until"])
    ):
        text = text[: time.start()].rstrip()
    for relation, pattern in ASSERTIONS.items():
        match = pattern.fullmatch(text)
        if match and not any(
            RESERVED.search(name) or len(name) > 80 for name in match.groups()
        ):
            source, _, target, _, _ = RELATIONS[relation]
            left, right = (
                entity_key(source, match["left"]),
                entity_key(target, match["right"]),
            )
            if left != right:
                return Assertion(relation, left, right)
    return None


@dataclass(frozen=True)
class Route:
    anchor: str
    steps: tuple[
        tuple[str, bool], ...
    ]  # relation and whether to follow its stored direction


def question_forms():
    # Composition is explicit: each pattern specifies the direction and types of every hop.
    return [
        *[
            (
                rf"(?i:which {right} (?:does|did) {left} )(?P<name>{ENTITY_NAME}) (?i:{verb})",
                left,
                ((relation, True),),
            )
            for relation, (left, _, right, verb, _) in RELATIONS.items()
            if verb
        ],
        *[
            (
                rf"(?i:(?:who|which {left}) {verb} {right} )(?P<name>{ENTITY_NAME})"
                if left == "person"
                else rf"(?i:which {left} {verb} {right} )(?P<name>{ENTITY_NAME})",
                right,
                ((relation, False),),
            )
            for relation, (left, _, right, _, verb) in RELATIONS.items()
            if verb
        ],
        (
            rf"(?i:where (?:is|was) team )(?P<name>{ENTITY_NAME}) (?i:based)",
            "team",
            (("BASED_IN", True),),
        ),
        (
            rf"(?i:where (?:is|was) the team that builds project )(?P<name>{ENTITY_NAME}) (?i:based)",
            "project",
            (("BUILDS", False), ("BASED_IN", True)),
        ),
        (
            rf"(?i:who leads the team that builds project )(?P<name>{ENTITY_NAME})",
            "project",
            (("BUILDS", False), ("LEADS", False)),
        ),
        (
            rf"(?i:what is the dependency of the project that team )(?P<name>{ENTITY_NAME}) (?i:builds)",
            "team",
            (("BUILDS", True), ("DEPENDS_ON", True)),
        ),
    ]


QUESTIONS = [
    (re.compile(pattern), domain, steps) for pattern, domain, steps in question_forms()
]


def route(view):
    text = " ".join(view.split()).rstrip(" ?.").strip()
    for pattern, domain, steps in QUESTIONS:
        match = pattern.fullmatch(text)
        if match and len(match["name"]) <= 80 and not RESERVED.search(match["name"]):
            return Route(entity_key(domain, match["name"]), steps)
    return None
