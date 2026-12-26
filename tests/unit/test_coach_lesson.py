"""The coach says about real mistakes exactly what the original coach said.

`tests/fixtures/coach/lessons.json` was recorded with the original coach before it moved into
Spot64: 88 mistakes from rated games, one from each game, and four moves in three other known
positions. Each was searched twice, once with the lines the engine gave and once with short lines
completed to ten half-moves.
"""

import json
from pathlib import Path
from typing import Any

import chess
import pytest

from spot64.explanations.motifs.lesson import Lesson, Line, Motif, explain_move

LESSONS = Path(__file__).parents[1] / "fixtures/coach/lessons.json"
RECORDED: list[dict[str, Any]] = json.loads(LESSONS.read_text(encoding="utf-8"))


def _line(recorded: dict[str, Any] | None) -> Line | None:
    if recorded is None:
        return None
    moves = tuple(chess.Move.from_uci(uci) for uci in recorded["line"].split())
    return Line(moves, cp=recorded.get("cp"), mate=recorded.get("mate"))


def _explain(entry: dict[str, Any]) -> Lesson:
    best, reply = _line(entry["best"]), _line(entry["reply"])
    assert best is not None and reply is not None
    return explain_move(
        chess.Board(entry["fen"]),
        chess.Move.from_uci(entry["move"]),
        best=best,
        reply=reply,
        threat_best=_line(entry["threat_best"]),
        threat_played=_line(entry["threat_played"]),
    )


def _short(motifs: tuple[Motif, ...]) -> list[str]:
    return [f"{motif.number} {motif.squares}".strip() for motif in motifs]


def test_every_lesson_matches_the_original() -> None:
    assert len(RECORDED) == 184
    for entry in RECORDED:
        lesson = _explain(entry)
        assert lesson.text == entry["text"], entry["fen"]
        assert lesson.kind == entry["kind"], entry["fen"]
        assert _short(lesson.tactics) == entry["tactics"], entry["fen"]
        assert _short(lesson.given) == entry["given"], entry["fen"]
        assert _short(lesson.lost) == entry["lost"], entry["fen"]


def test_every_sentence_plays_on_the_board() -> None:
    """The moves behind a sentence are legal, and a sentence without moves only states the cost."""
    for entry in RECORDED:
        for sentence in _explain(entry).sentences:
            board = chess.Board(entry["fen"])
            for move in sentence.moves:
                assert move in board.legal_moves, (entry["fen"], sentence.text)
                board.push(move)
            assert sentence.moves or sentence.text.startswith("Cost: "), sentence.text


def test_a_line_without_a_score_is_refused() -> None:
    with pytest.raises(ValueError, match="needs a score"):
        _ = Line(()).score
