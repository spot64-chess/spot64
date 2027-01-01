"""The recorded mistakes of the coach's tuning set and three checked by hand, for its tests."""

from pathlib import Path
from typing import Any

import chess

from benchmarks.coach_faults.stored import lines_from, read
from spot64.explanations.motifs.explain import explain_move
from spot64.explanations.motifs.lesson import Lesson

ROOT = Path(__file__).resolve().parents[2]
MISTAKES = read(ROOT / "benchmarks/coach_faults/tuning.json")
CHECKED = read(ROOT / "tests/fixtures/coach/checked_lessons.json")


def explain(entry: dict[str, Any]) -> Lesson:
    return explain_move(
        chess.Board(entry["fen"]),
        chess.Move.from_uci(entry["move"]),
        lines_from(entry["300000"]),
    )


def entry_of(game: str) -> dict[str, Any]:
    return next(entry for entry in (*MISTAKES, *CHECKED) if entry["site"].endswith(game))


def lesson_of(game: str) -> Lesson:
    return explain(entry_of(game))
