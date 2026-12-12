from __future__ import annotations

import chess
from hypothesis import given

from spot64.learning.exercises.transfer import (
    mirror_and_swap_colours,
    mirror_move,
    verify_mirror_preserves_legal_moves,
)
from tests.property.profiles import property_settings
from tests.property.strategies import legal_board


@property_settings()
@given(legal_board())
def test_mirror_preserves_legal_move_relationships(board: chess.Board) -> None:
    transformed_board = chess.Board(mirror_and_swap_colours(board.fen()))
    expected_moves = {mirror_move(move) for move in board.legal_moves}

    assert transformed_board.is_valid()
    assert set(transformed_board.legal_moves) == expected_moves
    verify_mirror_preserves_legal_moves(board.fen())
