"""What the coach says about real mistakes, and that the board shows it."""

from pathlib import Path
from typing import Any

import chess
import pytest

from benchmarks.coach_faults.stored import lines_from, read
from spot64.explanations.motifs.lesson import Lesson, Line, explain_move

VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
ROOT = Path(__file__).resolve().parents[2]
MISTAKES = read(ROOT / "benchmarks/coach_faults/tuning.json")


def _explain(entry: dict[str, Any]) -> Lesson:
    return explain_move(
        chess.Board(entry["fen"]),
        chess.Move.from_uci(entry["move"]),
        lines_from(entry["300000"]),
    )


def _lesson(site: str) -> Lesson:
    return _explain(next(entry for entry in MISTAKES if entry["site"].endswith(site)))


def _balance(board: chess.Board, player: chess.Color) -> int:
    return sum(
        value * (len(board.pieces(kind, player)) - len(board.pieces(kind, not player)))
        for kind, value in VALUE.items()
    )


def test_every_sentence_plays_on_the_board() -> None:
    """The moves behind a sentence are legal, and a sentence without moves only states the cost."""
    for entry in MISTAKES:
        for sentence in _explain(entry).sentences:
            board = chess.Board(entry["fen"])
            for move in sentence.moves:
                assert move in board.legal_moves, (entry["site"], sentence.text)
                board.push(move)
            assert sentence.moves or sentence.text.startswith("Cost: "), sentence.text


def test_the_moves_of_a_material_lesson_show_the_material_and_are_all_named() -> None:
    seen = 0
    for entry in MISTAKES:
        lesson = _explain(entry)
        reason = lesson.sentences[0]
        lost = " and you lose " in reason.text or " and your opponent makes " in reason.text
        won = " wins " in reason.text or " makes a queen: " in reason.text
        if not (lost or won):
            continue
        seen += 1
        root = chess.Board(entry["fen"])
        board = root.copy()
        for move in reason.moves:
            assert board.san(move) in reason.text, (entry["site"], reason.text)
            board.push(move)
        change = _balance(board, root.turn) - _balance(root, root.turn)
        assert change <= -1 if lost else change >= 1, (entry["site"], reason.text)
    assert seen > 100


def test_material_that_falls_late_in_the_line_is_the_reason() -> None:
    lesson = _lesson("ptzeqgcc")
    assert lesson.text == (
        "After Ne4, Nxe4 Bxe4 Rxe4 f3 Bxf3 Rxf3 and you lose a pawn. Better: h3. Cost: 2.3 pawns."
    )


def test_a_pawn_that_becomes_a_queen_is_not_called_a_lost_queen() -> None:
    assert _lesson("r2cy55jh").text.startswith(
        "After Nxb4, Bxb5 Nd5 a6 e5 a7 exd4 a8=Q and your opponent makes a queen. "
    )


def test_a_loss_that_the_best_move_has_too_is_not_the_reason() -> None:
    lesson = _lesson("fl7asfa0")
    assert lesson.kind == "positional"
    assert "you lose" not in lesson.text


def test_what_was_on_the_board_before_is_not_something_new() -> None:
    assert _lesson("fl7asfa0").text == (
        "After h3, the opponent still has more space on the kingside (h4 g5 f7). "
        "h4 takes that away. Cost: 1.1 pawns."
    )


def test_what_the_better_move_brings_is_not_something_kept() -> None:
    assert _lesson("8tay8u2x").text == (
        "Bxf3 gets you their freeing pawn break stopped (d3); Bh5 misses it. Cost: 1.5 pawns."
    )


def test_what_both_moves_lead_to_is_not_a_reason() -> None:
    # d4 doesn't take the opponent's control of e4 and d5 away.
    lesson = _lesson("qgh2jlf1")
    assert "Control of key central squares" not in {motif.name for motif in lesson.reasons}


def test_the_better_move_is_explained_by_what_it_does_itself() -> None:
    assert _lesson("s7p8h6ko").text == (
        "Nd4 gets you a knight outpost (d4): no enemy pawn can ever drive the knight away; "
        "Rb3 misses it. Cost: 2.2 pawns."
    )


def test_what_was_there_before_is_the_reason_only_if_nothing_changed() -> None:
    old = [lesson for entry in MISTAKES if (lesson := _explain(entry)).reasons[:1]]
    old = [lesson for lesson in old if lesson.reasons[0].before]
    assert old
    for lesson in old:
        assert all(motif.before for motif in lesson.reasons), lesson.text


def test_a_threat_is_something_that_the_next_move_wins() -> None:
    """After Nb4, Nxc2+ would win the queen two moves later. A lesson doesn't call that a threat."""
    assert _lesson("v1qe2gmv").threat_best == ""
    assert _lesson("evvfluof").text.startswith("Rxf6 threatens to win a pawn; h3 lets it go.")


@pytest.mark.parametrize(
    ("site", "text"),
    [
        (
            "86x20o1v",
            "Nd3 threatens mate in 2 and wins a rook: Nd3 Qc3 Qxd6. "
            "Nxg4 misses it. Cost: 4.0 pawns.",
        ),
        (
            "wkc0hzao",
            "Rb2 is fine. The engine prefers Rec1, but the difference is small.",
        ),
        ("4gx4mkad", "Bxf6 is the best move."),
    ],
)
def test_the_other_kinds_of_lesson(site: str, text: str) -> None:
    assert _lesson(site).text == text


def test_a_line_without_a_score_is_refused() -> None:
    with pytest.raises(ValueError, match="needs a score"):
        _ = Line(()).score
