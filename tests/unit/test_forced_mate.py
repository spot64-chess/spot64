"""A mate counts as forced only when every legal defence was played out."""

from __future__ import annotations

import chess
import chess.variant
import pytest

from spot64.chess.analysis.forced_mate import (
    MateLimits,
    MateVerdict,
    check_forced_mate,
)

# 1. Ra7 and any king move, then Rb8#: two rooks against a lone king.
_LADDER = "7k/8/8/8/8/8/R7/1R4K1 w - - 0 1"
_LADDER_LINE = ["a2a7", "h8g8", "b1b8"]


def test_mate_in_one_is_read_from_the_board() -> None:
    fen = "6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1"
    assert check_forced_mate(chess.Board(fen), ["a1a8"], 1) == MateVerdict.PROVED
    assert check_forced_mate(chess.Board(fen), ["a1a7"], 1) == MateVerdict.REFUTED


def test_every_defence_has_to_lose() -> None:
    board = chess.Board(_LADDER)
    assert check_forced_mate(board, _LADDER_LINE, 2) == MateVerdict.PROVED
    assert board.fen() == _LADDER and not board.move_stack


def test_a_line_that_ends_in_mate_can_miss_a_defence() -> None:
    # 1. Ra7 Rh3 2. Rb8# is mate, but 1... Rc8 holds.
    board = chess.Board("7k/8/8/8/8/2r5/R7/1R4K1 w - - 0 1")
    line = ["a2a7", "c3h3", "b1b8"]
    replay = board.copy()
    for uci in line:
        replay.push_uci(uci)
    assert replay.is_checkmate()
    assert check_forced_mate(board, line, 2) == MateVerdict.REFUTED


def test_a_cooperative_mate_is_refuted() -> None:
    # Fool's mate from White's side: Black mates only if White helps.
    board = chess.Board()
    board.push_san("f3")
    line = ["e7e5", "g2g4", "d8h4"]
    replay = board.copy()
    for uci in line:
        replay.push_uci(uci)
    assert replay.is_checkmate()
    assert check_forced_mate(board, line, 2) == MateVerdict.REFUTED


def test_the_bound_is_not_stretched() -> None:
    assert check_forced_mate(chess.Board(_LADDER), _LADDER_LINE, 1) == MateVerdict.REFUTED
    for within in (0, 4):
        assert check_forced_mate(chess.Board(_LADDER), _LADDER_LINE, within) == MateVerdict.UNKNOWN


def test_a_cut_off_line_still_gets_the_full_check() -> None:
    assert check_forced_mate(chess.Board(_LADDER), _LADDER_LINE[:1], 2) == MateVerdict.PROVED
    # Here it names a move that doesn't mate in time, so no moves are taken on trust.
    assert check_forced_mate(chess.Board(_LADDER), ["g1g2"], 2) == MateVerdict.REFUTED


def test_an_unfinished_check_is_unknown() -> None:
    board = chess.Board(_LADDER)
    few = MateLimits(positions=2)
    assert check_forced_mate(board, _LADDER_LINE, 2, limits=few) == MateVerdict.UNKNOWN
    ticks = iter([0.0, 0.5, 1.0, 5.0])
    late = MateLimits(seconds=2.0)
    assert (
        check_forced_mate(board, _LADDER_LINE, 2, limits=late, clock=lambda: next(ticks))
        == MateVerdict.UNKNOWN
    )
    # The third search step hit the deadline, and the caller's board is untouched.
    assert next(ticks, None) is None
    assert board.fen() == _LADDER


@pytest.mark.parametrize(
    ("board", "line"),
    [
        (chess.Board(_LADDER), ["a7a8"]),
        (chess.Board(_LADDER), ["a2a7", "a7a8"]),
        (chess.Board(_LADDER), ["0000"]),
        (chess.Board(_LADDER), ["nonsense"]),
        (chess.Board(_LADDER), []),
        (chess.Board("8/8/8/8/8/8/R7/1R4K1 w - - 0 1"), ["a2a7"]),
        (chess.Board(_LADDER, chess960=True), _LADDER_LINE),
        (chess.variant.ThreeCheckBoard(), ["e2e4"]),
    ],
)
def test_another_position_or_variant_is_unknown(board: chess.Board, line: list[str]) -> None:
    assert check_forced_mate(board, line, 2) == MateVerdict.UNKNOWN


def test_a_stalemating_defence_is_not_mate() -> None:
    # 1. Qb6 leaves Black without a move.
    fen = "k7/8/8/1Q6/8/8/8/1K6 w - - 0 1"
    assert check_forced_mate(chess.Board(fen), ["b5b6"], 2) == MateVerdict.REFUTED


@pytest.mark.parametrize(
    ("clock", "verdict"),
    [
        (0, MateVerdict.PROVED),
        # Between these, only the game's moves can rule out a repetition.
        (98, MateVerdict.UNKNOWN),
        # 1. Ra7 completes the hundredth ply, so Black can claim a draw.
        (99, MateVerdict.REFUTED),
    ],
)
def test_the_fifty_move_rule_can_save_the_defender(clock: int, verdict: MateVerdict) -> None:
    board = chess.Board(_LADDER.replace(" 0 1", f" {clock} 80"))
    assert check_forced_mate(board, _LADDER_LINE, 2) == verdict


def _shuffled(times: int) -> chess.Board:
    """White to play Ra7, after both sides moved back and forth ``times`` times."""
    board = chess.Board("6k1/R7/8/8/8/8/8/1R4K1 b - - 0 1")
    for move in ("Kh8", "Ra2", "Kg8", "Ra7") * times + ("Kh8", "Ra2", "Kg8"):
        board.push_san(move)
    return board


def test_a_possible_repetition_needs_the_game() -> None:
    line = ["a2a7", "g8f8", "b1b8"]
    assert check_forced_mate(_shuffled(0), line, 2) == MateVerdict.PROVED
    repeated = _shuffled(1)
    # The same board, but Ra7 now repeats a position a third time and Black can claim a draw.
    assert repeated.board_fen() == _shuffled(0).board_fen()
    assert check_forced_mate(repeated, line, 2) == MateVerdict.REFUTED
    # Without the game's moves nobody can tell.
    assert check_forced_mate(chess.Board(repeated.fen()), line, 2) == MateVerdict.UNKNOWN


def test_mate_on_the_board_comes_before_any_draw_claim() -> None:
    board = chess.Board("6k1/5ppp/8/8/8/8/8/R5K1 w - - 99 120")
    assert check_forced_mate(board, ["a1a8"], 1) == MateVerdict.PROVED
