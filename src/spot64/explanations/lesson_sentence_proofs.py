"""Saved lesson sentence boundaries and witnesses, independent of LessonSpec."""

from __future__ import annotations

import re
from collections.abc import Iterator

from spot64.explanations.sentence_evidence import SentenceEvidence

# Each separator consumes exactly the space that joined_sentence_text restores.
# Move numbers are not a sentence ending, nor are decimal points (no space).
_BOUNDARY = re.compile(r"(?<=[.!?]) ")
_MOVE_NUMBER = re.compile(r"(?:^|\s)\d+\.(?:\.\.)?$")
_SAN_START = re.compile(r"(?:[KQRBN][a-h1-8]?x?[a-h][1-8]|(?:[a-h]x)?[a-h][1-8]|O-O)\b")


def sentence_ranges(text: str) -> Iterator[tuple[int, int]]:
    start = 0
    for gap in _BOUNDARY.finditer(text):
        if gap.end() == len(text):
            break
        if _SAN_START.match(text, gap.end()) and _MOVE_NUMBER.search(text, start, gap.start()):
            continue
        yield start, gap.start()
        start = gap.end()
    if text:
        yield start, len(text)


def unavailable_sentences(text: str) -> list[SentenceEvidence]:
    return [
        SentenceEvidence(text=text[start:end], kind="unavailable", moves=[])
        for start, end in sentence_ranges(text)
    ]
