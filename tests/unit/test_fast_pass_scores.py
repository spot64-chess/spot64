from __future__ import annotations

from typing import Any

import chess
import pytest

from spot64.chess.analysis.models import EngineAnalysis
from spot64.chess.analysis.orchestration import (
    CandidatePosition,
    FastPassConfig,
    FastPassOrchestrator,
)

# Some engines send no score once the game is over: a line without a score,
# or no line at all.
UNSCORED = pytest.mark.parametrize("final", [[{}], []], ids=["line-without-score", "no-line"])


async def _candidates(
    moves: list[str], scores: list[list[dict[str, Any]]], initial_fen: str | None = None
) -> list[CandidatePosition]:
    """Fast-pass candidates with ``scores`` (from the side to move) for each position."""
    board = chess.Board(initial_fen) if initial_fen else chess.Board()
    fens = [board.fen()]
    for move in moves:
        board.push_san(move)
        fens.append(board.fen())
    results = dict(zip(fens, scores, strict=True))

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

    orchestrator = FastPassOrchestrator(Adapter(), FastPassConfig(nodes=1000))
    return (await orchestrator.run_fast_pass(moves, initial_fen)).candidates


@pytest.mark.asyncio
@UNSCORED
async def test_a_mating_move_is_not_a_mistake(final: list[dict[str, Any]]) -> None:
    # Fool's mate: 3.g4 is the blunder, 3...Qh4# the mating move.
    scores = [[{"score_cp": 0}], [{"score_cp": 50}], [{"score_cp": -60}], [{"score_mate": 1}]]
    candidates = await _candidates(["f3", "e5", "g4", "Qh4#"], [*scores, final])
    assert [(candidate.move_index, candidate.swing_cp) for candidate in candidates] == [(2, 9930)]


@pytest.mark.asyncio
@UNSCORED
async def test_a_stalemating_move_from_a_won_position_is_a_mistake(
    final: list[dict[str, Any]],
) -> None:
    # A queen up, White stalemates with Qf7: the finished position is a draw.
    candidates = await _candidates(
        ["Qf7"], [[{"score_cp": 1500}], final], initial_fen="7k/8/4Q1K1/8/8/8/8/8 w - - 0 1"
    )
    assert [(candidate.move_index, candidate.swing_cp) for candidate in candidates] == [(0, 1500)]


@pytest.mark.asyncio
@pytest.mark.parametrize(("loss", "flagged"), [(200, False), (400, True)])
async def test_a_swing_is_measured_on_stockfish_s_scale(loss: int, flagged: bool) -> None:
    # An engine whose centipawns are twice Stockfish's (score_scale 2): losing
    # 200 of them is 100 on Stockfish's scale, under the 150 cp threshold (#426).
    # The recorded swing stays in the engine's own centipawns; the candidate
    # also carries it in Stockfish's, which the later thresholds compare (#430).
    scores = [[{"score_cp": 0, "score_scale": 2.0}], [{"score_cp": loss, "score_scale": 2.0}]]
    candidates = await _candidates(["e4"], scores)
    assert [
        (candidate.move_index, candidate.swing_cp, candidate.stockfish_swing_cp)
        for candidate in candidates
    ] == ([(0, loss, loss // 2)] if flagged else [])


@pytest.mark.asyncio
@UNSCORED
async def test_an_unfinished_position_without_a_score_is_skipped(
    final: list[dict[str, Any]],
) -> None:
    # Unknown is not even: the drop to an unscored position is never measured.
    candidates = await _candidates(["e4"], [[{"score_cp": 900}], final])
    assert candidates == []
