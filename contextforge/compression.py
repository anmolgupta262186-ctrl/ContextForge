"""Lossless removal of repeated passages from prompt evidence."""

import json
import re

# Require complete copies of the entire passage with the same whitespace separator.
# Inline repetition must end at punctuation. Blank lines can also delimit a passage.
REPEATED_PASSAGE = re.compile(r"(.+?)(\s+)\1(?:\2\1)*", re.DOTALL)
MIN_SOURCE_BYTES = 160
MIN_SAVED_BYTES = 32


def evidence_size(content):
    return len(json.dumps(content, ensure_ascii=False).encode())


def compress(content):
    """Return the original object unless an exact, worthwhile reduction is proven."""
    original_size = evidence_size(content)
    if original_size < MIN_SOURCE_BYTES:
        return content
    match = REPEATED_PASSAGE.fullmatch(content)
    if match is None:
        return content

    passage, separator = match.groups()
    if passage != passage.strip():
        return content
    if passage[-1] not in ".!?" and separator.count("\n") < 2:
        return content

    copies = (len(content) + len(separator)) // (len(passage) + len(separator))
    if copies < 2 or separator.join([passage] * copies) != content:
        return content
    saved = original_size - evidence_size(passage)
    if saved < MIN_SAVED_BYTES or saved * 5 < original_size:
        return content
    return passage
