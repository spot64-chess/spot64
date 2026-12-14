from __future__ import annotations

from typing import Any

import chess
import pytest

from spot64.chess.analysis.models import EngineAnalysis
from spot64.chess.analysis.orchestration import FastPassConfig, FastPassOrchestrator

# Fool's mate: 3.g4 is the blunder, 3...Qh4# the mating move.
MOVES = ["f3", "e5", "g4", "Qh4#"]


def _fens() -> list[str]:
    board = chess.Board()
    fens = [board.fen()]
    for move in MOVES:
        board.push_san(move)
        fens.append(board.fen())
    return fens


@pytest.mark.asyncio
@pytest.mark.parametrize("final", [[{}], []], ids=["line-without-score", "no-line"])
async def test_mating_move_is_not_a_swing_from_an_unknown_score(
    final: list[dict[str, Any]],
) -> None:
    # Scores from the side to move. Some engines send no score once the game
    # is over; that position's score is unknown, not 0.
    results = dict(
        zip(
            _fens(),
            [
                [{"score_cp": 0}],
                [{"score_cp": 50}],
                [{"score_cp": -60}],
                [{"score_mate": 1}],
                final,
            ],
            strict=True,
        )
    )

    class Adapter:
        async def analyze_position(
            self,
            fen: str,
            nodes: int | None = None,
            depth: int | None = None,
            time_ms: int | None = None,
            multipv: int = 1,
        ) -> EngineAnalysis:
            return EngineAnalysis(position_id=None, raw_result=results[fen])

    result = await FastPassOrchestrator(Adapter(), FastPassConfig(nodes=1000)).run_fast_pass(MOVES)

    assert [candidate.move_index for candidate in result.candidates] == [2]
    assert result.candidates[0].swing_cp == 9930
