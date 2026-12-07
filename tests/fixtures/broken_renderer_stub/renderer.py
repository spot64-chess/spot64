"""A renderer adapter that accepts every lesson and shows nothing: it must not conform."""

from __future__ import annotations


def open_lesson(lesson: dict[str, object]) -> dict[str, object]:
    return {"status": "open"}


def act(action: dict[str, object]) -> dict[str, object]:
    return {}
