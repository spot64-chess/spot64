"""Which facts a lesson rests on, for real mistakes."""

# The motif rules carry no type hints.
# mypy: disable-error-code="no-untyped-call"

from collections.abc import Sequence

import chess
import pytest

from benchmarks.coach_faults.count import FOLDER
from benchmarks.coach_faults.stored import lines_from, read
from spot64.explanations.motifs.explain import explain_move
from spot64.explanations.motifs.lesson import (
    Lesson,
    find_reasons,
    good_others,
)
from spot64.explanations.motifs.lines import FORCED_MATE, GOOD, Line, Lines, after
from spot64.explanations.motifs.motif_rules import View
from spot64.explanations.motifs.threats import Threat, read_threat
from tests.unit.coach_mistakes import MISTAKES, entry_of, explain, lesson_of


def test_material_that_falls_late_in_the_line_is_the_reason() -> None:
    lesson = lesson_of("svgpbjpp")
    assert lesson.kind == "tactical"
    assert len(lesson.lost) == 7


def test_a_loss_that_the_best_move_has_too_is_not_the_reason() -> None:
    assert lesson_of("fl7asfa0").kind == "positional"


def test_what_both_moves_lead_to_is_not_a_reason() -> None:
    # d4 doesn't take the opponent's control of e4 and d5 away.
    reasons = lesson_of("qgh2jlf1").reasons
    assert "Control of key central squares" not in {motif.name for motif in reasons}


def _threatened(threat: Threat | None) -> tuple[int, str, str] | None:
    """The piece and the square that a threat goes for, and what it wins."""
    if threat is None or threat.target is None:
        return None
    piece, square = threat.target
    return piece, chess.square_name(square), threat.won


def _best_threat(game: str) -> Threat | None:
    """What the best move threatens, whether or not the lesson gives it as the reason."""
    entry = entry_of(game)
    lines = lines_from(entry["300000"])
    return read_threat(after(chess.Board(entry["fen"]), lines.best.moves[:1]), lines.threat_best)


def test_a_threat_is_something_that_the_next_move_wins() -> None:
    """After Nb4, Nxc2+ wins a pawn at once, and the queen two moves later. Only the pawn counts."""
    assert _threatened(_best_threat("v1qe2gmv")) == (chess.PAWN, "c2", "a pawn")


def test_a_threat_counts_when_the_capture_is_taken_back() -> None:
    """A pawn on f4 attacks a protected knight."""
    assert _threatened(_best_threat("hr4bnpwm")) == (chess.KNIGHT, "g3", "a knight for a pawn")
    # A bishop that takes a protected bishop wins nothing: that is an even trade.
    assert _best_threat("8tay8u2x") is None


def test_a_threat_counts_the_trades_until_they_stop() -> None:
    """Nd5 threatens Bxg5. White takes the knight on d5 first, so the pieces look even at once."""
    assert _threatened(_best_threat("a9qyi70u")) == (chess.BISHOP, "g5", "a knight")


def test_the_reply_can_attack_a_piece_with_a_free_move() -> None:
    """After Bg4 a pawn attacks the bishop, which goes straight back. After O-O nothing is
    attacked."""
    lesson = lesson_of("jblgpsx2")
    assert lesson.why == "answer"
    assert _threatened(lesson.answer) == (chess.BISHOP, "g4", "a bishop")


def test_a_theme_is_the_reason_only_if_nothing_concrete_is() -> None:
    """A theme is on the board after one of the two moves and at the end of its line, not after the
    other one, and every other good move changes it too."""
    themes = 0
    for entry in (*MISTAKES, *read(FOLDER / "check.json")):
        lesson = find_reasons(
            chess.Board(entry["fen"]),
            chess.Move.from_uci(entry["move"]),
            lines_from(entry["300000"]),
        )
        if not lesson.reasons:
            continue
        themes += 1
        assert explain(entry).why is None  # a lesson doesn't give it: it has no habit
        assert lesson.kind == "positional" and not lesson.threat and not lesson.answer
        choices = lines_from(entry["300000"]).choices
        good = [
            line.moves
            for line in choices
            if line.moves[0] not in (lesson.played, lesson.best)
            and choices[0].win - line.win <= GOOD
        ]
        for reason in lesson.reasons:
            side = lesson.root.turn if reason.yours else not lesson.root.turn
            own, other = lesson.played_line, lesson.best_line
            if reason.yours:
                own, other = other, own

            def there(moves: Sequence[chess.Move]) -> bool:
                hits = View(after(lesson.root, moves)).hits()
                return (reason.number, side) in {(hit.number, hit.side) for hit in hits}

            assert there(own[:2]) and there(own[:10]), entry["site"]
            assert not there(other[:2]) and not there(other[:10]), entry["site"]
            assert good and all(there(moves[:2]) == reason.yours for moves in good), entry["site"]
    assert themes >= 3


def test_a_tactic_is_named_only_if_it_hits_a_piece_that_falls() -> None:
    """A fork or a pin marks a piece that falls later, an unprotected piece falls at once."""
    seen = 0
    for entry in MISTAKES:
        lesson = explain(entry)
        line, start = (lesson.lost, 1) if lesson.kind == "tactical" else (lesson.won, 0)
        board, taken = lesson.root.copy(), {True: set[str](), False: set[str]()}
        came_from: dict[int, int] = {}
        for ply, move in enumerate(line):
            if ply == start:
                came_from.clear()
            if ply >= start and (ply - start) % 2 == 0 and board.is_capture(move):
                square = came_from.get(move.to_square, move.to_square)
                taken[ply == start].add(chess.square_name(square))
            came_from[move.to_square] = came_from.pop(move.from_square, move.from_square)
            board.push(move)
        for tactic in lesson.tactics:
            seen += 1
            marked = set(tactic.squares.split())
            assert taken[tactic.number in (1, 2)] & marked, (entry["site"], tactic)
    assert seen > 50


def _start(*choices: tuple[str, int], played: str = "a2a3") -> Lesson:
    def line(uci: str, cp: int) -> Line:
        return Line((chess.Move.from_uci(uci),), cp=cp)

    return explain_move(
        chess.Board(),
        chess.Move.from_uci(played),
        Lines(
            line("e2e4", 40),
            line("e7e5", 30),
            choices=tuple(line(*choice) for choice in choices),
            offers=tuple(line(*choice) for choice in choices[1:]),
        ),
    )


def test_a_lesson_offers_only_moves_that_are_about_as_good() -> None:
    lesson = _start(("e2e4", 40), ("d2d4", 10), ("g2g4", 5))
    assert [line[0].uci() for line in lesson.others] == ["d2d4"]
    assert _start().others == ()
    # The played move is no advice, even when the first moves of the search hold it.
    best, other = (Line((chess.Move.from_uci(uci),), cp=40) for uci in ("e2e4", "d2d4"))
    lines = Lines(best, best, choices=(best, other))
    assert good_others(lines, chess.Move.from_uci("a2a3")) == (other.moves,)
    assert good_others(lines, chess.Move.from_uci("d2d4")) == ()


def test_only_a_real_drop_in_the_chance_to_win_is_a_mistake() -> None:
    # Ng4 saves the knight and is almost as good as dxe4. Pushing the e pawn gives up more.
    assert lesson_of("lxd52sl9").kind == "fine"
    assert lesson_of("hr4bnpwm").kind == "positional"

    def kind(best: Line, reply: Line) -> str:
        lines = Lines(best, reply)
        return explain_move(chess.Board(), chess.Move.from_uci("a2a3"), lines).kind

    best, reply = (chess.Move.from_uci("e2e4"),), (chess.Move.from_uci("e7e5"),)
    # The same two pawns count in an open game and hardly at all in a won one.
    assert kind(Line(best, cp=100), Line(reply, cp=100)) != "fine"
    assert kind(Line(best, cp=1200), Line(reply, cp=-1000)) == "fine"
    # A mate always gets a lesson, unless both moves lead to one.
    assert kind(Line(best, mate=2), Line(reply, cp=-1200)) == "missed tactic"
    assert kind(Line(best, cp=-1200), Line(reply, mate=2)) == "tactical"
    assert kind(Line(best, mate=2), Line(reply, mate=-4)) == "fine"
    assert kind(Line(best, mate=-6), Line(reply, mate=2)) == "fine"


def test_a_missed_mate_comes_before_a_lost_piece() -> None:
    """Re8 mates at once, and after h3 the bishop takes the rook on e1."""
    board = chess.Board("6k1/5ppp/8/8/8/2b5/5PPP/4R1K1 w - - 0 1")
    mate, h3, takes = (chess.Move.from_uci(uci) for uci in ("e1e8", "h2h3", "c3e1"))
    lines = Lines(Line((mate,), mate=1), Line((takes,), cp=600), before=Line((takes,), cp=600))
    lesson = explain_move(board, h3, lines)
    assert lesson.kind == "missed tactic" and lesson.left is None


def test_a_line_without_a_score_is_refused() -> None:
    with pytest.raises(ValueError, match="needs a score"):
        _ = Line(()).score
    with pytest.raises(ValueError, match="needs a score"):
        _ = Line(()).win


def test_the_sets_hold_no_mate_that_a_lesson_would_miss() -> None:
    assert all(
        lesson.kind in ("tactical", "missed tactic", "fine")
        for entry in MISTAKES
        if (lesson := explain(entry)).score_best >= FORCED_MATE
        or lesson.score_played <= -FORCED_MATE
    )
