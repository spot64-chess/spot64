"""Every transfer-test position must have one best move, proved by the endgame tables."""

from __future__ import annotations

import chess
import pytest

from spot64.chess.analysis.exact_lesson_moves import exact_lesson_moves
from spot64.content.transfer_catalog import (
    TRANSFER_POSITION_CATALOG,
    WITHDRAWN_TRANSFER_POSITIONS,
)
from spot64.providers.engine.tablebase import NoExactResult, installed_tables


def _problem(fen: str, solution_uci: str) -> str | None:
    """Why a position cannot be a transfer test, or None when the tables prove it can."""
    board = chess.Board(fen)
    result = installed_tables().probe(board)
    best = exact_lesson_moves(board)
    if isinstance(result, NoExactResult) or best is None:
        # An engine search is not proof: it scored a second move in transfer-pin-002 at
        # +4.88 although that move only draws.
        return "no exact result"
    if result.outcome == "loss":
        return "lost for the side to move"
    if chess.Move.from_uci(solution_uci) not in best:
        return "the expected move is not best"
    if len(best) > 1:
        return "another move is equally good"
    return None


def test_every_catalogue_position_has_one_proved_best_move() -> None:
    problems = {
        definition.id: problem
        for definition in TRANSFER_POSITION_CATALOG
        if (problem := _problem(definition.fen, definition.solution_uci)) is not None
    }
    assert problems == {}


@pytest.mark.parametrize(
    ("fen", "solution_uci", "problem"),
    [
        ("8/8/1KP5/3r4/8/8/8/k7 w - - 0 1", "c6c7", None),
        ("8/8/8/8/8/2k5/7q/K7 w - - 0 1", "a1b1", "lost for the side to move"),
        ("8/8/1KP5/3r4/8/8/8/k7 w - - 0 1", "b6b7", "the expected move is not best"),
        ("4k3/8/4K3/4P3/8/8/8/8 w - - 0 1", "e6d6", "another move is equally good"),
        ("4k3/8/2n5/1B6/8/8/P7/7K w - - 0 1", "b5c6", "no exact result"),
    ],
)
def test_unsound_positions_are_refused(fen: str, solution_uci: str, problem: str | None) -> None:
    assert _problem(fen, solution_uci) == problem


def test_withdrawn_positions_stay_out_of_the_catalogue() -> None:
    withdrawn = {definition.id for definition in WITHDRAWN_TRANSFER_POSITIONS}
    assert withdrawn.isdisjoint(definition.id for definition in TRANSFER_POSITION_CATALOG)
