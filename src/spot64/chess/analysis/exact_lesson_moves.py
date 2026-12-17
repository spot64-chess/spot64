"""Prefer the best result proved by the endgame tables, not the fastest line."""

from __future__ import annotations

import chess

from spot64.providers.engine.tablebase import ExactOutcome, NoExactResult, installed_tables

EXACT_MOVE_REASON = "Keeps the best result from the endgame tables"

_OUTCOME_RANK: dict[ExactOutcome, int] = {
    "loss": 0,
    "loss_but_claimable_draw": 1,
    "draw": 2,
    "win_but_claimable_draw": 3,
    "win": 4,
}


def exact_lesson_moves(board: chess.Board) -> list[chess.Move] | None:
    """All equally best moves, or None when the comparison cannot be proved."""
    tables = installed_tables()
    if isinstance(tables.probe(board), NoExactResult):
        return None
    best_rank = -1
    best_moves: list[chess.Move] = []
    for move, result in tables.probe_moves(board).items():
        if isinstance(result, NoExactResult):
            return None
        rank = _OUTCOME_RANK[result.outcome]
        if rank > best_rank:
            best_rank = rank
            best_moves.clear()
        if rank == best_rank:
            best_moves.append(move)
    return best_moves
