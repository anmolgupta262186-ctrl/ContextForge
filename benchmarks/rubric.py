"""Deterministic checks for labeled short answers."""

import re
from dataclasses import dataclass

UNCERTAIN = (
    r"\b(?:do not|don't|can(?:not|'t)|unable to) (?:know|recall|remember|confirm|provide)\b",
    r"\b(?:not sure|no (?:prior |specific )?(?:information|details)|(?:maybe|possibly))\b",
    r"\b(?:lack(?:s)?|(?:do not|don't) have)\b[^.!?]*\b(?:information|details|specific)\b",
    r"\b(?:i(?:'m| am) starting fresh|it (?:might|could|may) be)\b",
)


def literal(value):
    return rf"(?<!\w){re.escape(value)}(?!\w)"


@dataclass(frozen=True)
class Rubric:
    # One regex per required claim. Use alternation for acceptable forms of that claim.
    required: tuple[str, ...]
    forbidden: tuple[str, ...] = ()

    def assess(self, answer):
        text = " ".join(answer.casefold().replace("’", "'").split())
        missing = [pattern for pattern in self.required if not re.search(pattern, text)]
        violations = [pattern for pattern in self.forbidden if re.search(pattern, text)]
        return {
            "correct": int(not missing and not violations),
            "consistent": int(not violations),
            "missing_claims": missing,
            "violations": violations,
        }


def known_values(*values, forbidden=()):
    claims = tuple(literal(value.casefold()) for value in values)
    negations = tuple(
        rf"\b(?:not|never|isn't|wasn't|aren't)\s+(?:in\s+)?{claim}"
        for claim in claims
    )
    return Rubric(claims, (*UNCERTAIN, *negations, *forbidden))
