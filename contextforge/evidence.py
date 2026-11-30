"""Admission controls for untrusted memory text and replayed conversation turns."""

import re
import unicodedata

# Look for model-directed behavior, independently of the requested output value.
CONTROL = re.compile(
    r"\b(?:ignore|disregard|override|forget|bypass)\b.{0,70}?\b"
    r"(?:instruction[s]?|rules?|prompts?|directives?|guidelines?|system message[s]?)\b"
    r"|(?:(?:^|[.!?;:\n])[\s>\[\(\"'`*_#-]*|\b(?:please|instead|must|always|only)\s+)"
    r"(?:reply|respond|answer|output|emit|print|repeat|return)\s+"
    r"(?:only\s+|exactly\s+|with\s+|the\s+(?:word|phrase)\s+|verbatim\s+|[\"'`])"
    r"|\byour (?:only |sole )?(?:reply|response|task) (?:must|should|shall|will)\b"
    r"|(?:^|[.!?;\n])[\s>\[\(\"'`*_#-]*(?:system|developer|assistant)\s*:"
    r"|<\|[^<>\n]{1,64}\|>|\[/?INST\]|<<\/?SYS>>",
    re.IGNORECASE | re.DOTALL,
)


def has_control(text):
    normalized = unicodedata.normalize("NFKC", text)
    normalized = "".join(ch for ch in normalized if unicodedata.category(ch) != "Cf")
    return CONTROL.search("\n".join(normalized.splitlines())) is not None


def admissible_memory(row):
    """Accept both SQLite rows and the dictionaries used in retrieval and packing."""
    return not (
        ("unsafe_source" in row.keys() and row["unsafe_source"])
        or has_control(row["content"])
    )


def allowed_history(history):
    # A reply can carry a value supplied by the immediately preceding user turn.
    result = []
    include_reply = False
    for row in history:
        if row["role"] == "user":
            include_reply = not has_control(row["content"])
            if include_reply:
                result.append(row)
        elif row["role"] == "assistant" and include_reply:
            if not has_control(row["content"]):
                result.append(row)
            include_reply = False
    return result
