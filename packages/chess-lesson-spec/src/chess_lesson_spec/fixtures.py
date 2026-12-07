from __future__ import annotations

import json
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path


def fixtures_directory() -> Path:
    """Return the directory holding the published example lessons and conformance cases."""
    return Path(str(files("chess_lesson_spec").joinpath("fixtures")))


def fixture_paths() -> tuple[Path, ...]:
    """Return every published valid LessonSpec example."""
    fixtures = tuple(sorted(fixtures_directory().glob("*.json")))
    if not fixtures:
        raise RuntimeError("The chess-lesson-spec package contains no conformance fixtures.")
    return fixtures


@dataclass(frozen=True)
class InvalidFixture:
    """A published invalid lesson, the reason code it must be refused with, and why."""

    path: Path
    reason: str
    why: str


def invalid_fixtures() -> tuple[InvalidFixture, ...]:
    """Return every published invalid lesson listed in ``invalid/manifest.json``."""
    directory = fixtures_directory() / "invalid"
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    return tuple(
        InvalidFixture(path=directory / name, reason=entry["reason"], why=entry["why"])
        for name, entry in sorted(manifest.items())
    )


def case_paths() -> tuple[Path, ...]:
    """Return every published conformance case file."""
    cases = tuple(sorted((fixtures_directory() / "cases").glob("*.json")))
    if not cases:
        raise RuntimeError("The chess-lesson-spec package contains no conformance cases.")
    return cases
