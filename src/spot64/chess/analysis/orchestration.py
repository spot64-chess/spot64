import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import chess

from spot64.chess.analysis.models import EngineAnalysis
from spot64.chess.boards import board_from
from spot64.providers.stockfish.adapter import EngineAdapter

EvaluationCallback = Callable[[int, EngineAnalysis], None]


async def _analyze_positions(
    adapter: EngineAdapter,
    fens: list[str],
    *,
    nodes: int,
    multipv: int = 1,
    concurrency: int,
    on_evaluated: EvaluationCallback | None = None,
) -> list[EngineAnalysis]:
    if concurrency < 1:
        raise ValueError("Analysis concurrency must be at least 1")
    pending = iter(enumerate(fens))
    results: dict[int, EngineAnalysis] = {}

    async def worker() -> None:
        for index, fen in pending:
            result = await adapter.analyze_position(fen, nodes=nodes, multipv=multipv)
            results[index] = result
            if on_evaluated is not None:
                on_evaluated(index, result)

    workers = [asyncio.create_task(worker()) for _ in range(min(concurrency, len(fens)))]
    try:
        await asyncio.gather(*workers)
    except BaseException:
        # A failed/cancelled pass must return every checked-out engine before its caller exits.
        for task in workers:
            task.cancel()
        await asyncio.gather(*workers, return_exceptions=True)
        raise
    return [results[index] for index in range(len(fens))]


def stockfish_cp(score_cp: float, line: Mapping[str, Any]) -> float:
    """``score_cp`` from ``line`` in Stockfish's centipawns.

    ``score_scale`` is the engine's centipawns per Stockfish centipawn, stored
    on a line only when it is not 1. Win probability and every centipawn
    threshold are fitted to Stockfish, so they compare this value; stored and
    recorded scores stay the engine's own. Mate scores are never scaled.
    """
    return score_cp / float(line.get("score_scale", 1.0))


def white_cp(
    analysis: EngineAnalysis, board: chess.Board, *, stockfish_scale: bool = False
) -> float | None:
    """The best line's score from White's view, a mate as ±(10000 − 10·n).

    Stored scores are from the side to move. Some engines send no score once
    the game is over; a finished position then scores from its result, as
    the engine's ``mate 0`` or ``cp 0`` would: checkmate as mated, a draw as 0.
    ``None`` when an unfinished position has no score: an unknown score is
    never read as an equal position.

    With ``stockfish_scale``, a centipawn score is divided by its line's
    ``score_scale`` (the engine's centipawns per Stockfish centipawn), as win
    probability does; mates and finished positions are already on that scale.
    """
    best = analysis.raw_result[0] if analysis.raw_result else {}
    cp: float
    if best.get("score_mate") is not None:
        mate = int(best["score_mate"])
        cp = 10000 - abs(mate) * 10 if mate > 0 else -10000 + abs(mate) * 10
    elif best.get("score_cp") is not None:
        cp = int(best["score_cp"])
        if stockfish_scale:
            cp = stockfish_cp(cp, best)
    elif (outcome := board.outcome()) is not None:
        cp = 0 if outcome.winner is None else 10000 if outcome.winner == board.turn else -10000
    else:
        return None
    return float(cp if board.turn == chess.WHITE else -cp)


@dataclass
class FastPassConfig:
    nodes: int = 100000
    swing_threshold_cp: int = 150  # 1.5 pawns
    concurrency: int = 1
    on_evaluated: EvaluationCallback | None = None


@dataclass
class CandidatePosition:
    fen: str
    move_index: int
    before_analysis: EngineAnalysis
    after_analysis: EngineAnalysis
    # The mover's loss in the engine's own centipawns, like its stored scores.
    swing_cp: int
    # The same loss in Stockfish's centipawns, which every threshold compares.
    stockfish_swing_cp: int


@dataclass
class FastPassResult:
    candidates: list[CandidatePosition]
    evaluations: list[EngineAnalysis]


class FastPassOrchestrator:
    def __init__(self, adapter: EngineAdapter, config: FastPassConfig = FastPassConfig()):
        self.adapter = adapter
        self.config = config

    async def run_fast_pass(
        self, pgn_moves: list[str], initial_fen: str | None = None
    ) -> FastPassResult:
        """
        Runs a fast pass over a sequence of moves to flag candidate critical positions.
        """
        board = board_from(initial_fen)

        fens = [board.fen()]
        for move_str in pgn_moves:
            board.push_san(move_str)
            fens.append(board.fen())
        evaluations = await _analyze_positions(
            self.adapter,
            fens,
            nodes=self.config.nodes,
            concurrency=self.config.concurrency,
            on_evaluated=self.config.on_evaluated,
        )

        candidates = []
        board = board_from(initial_fen)

        for i, move_str in enumerate(pgn_moves):
            before_eval = evaluations[i]
            after_eval = evaluations[i + 1]

            is_white_before = board.turn == chess.WHITE
            cp_before = white_cp(before_eval, board)
            stockfish_before = white_cp(before_eval, board, stockfish_scale=True)

            board.push_san(move_str)

            cp_after = white_cp(after_eval, board)
            stockfish_after = white_cp(after_eval, board, stockfish_scale=True)
            if (
                cp_before is None
                or cp_after is None
                or stockfish_before is None
                or stockfish_after is None
            ):
                # No swing can be measured against an unknown score.
                continue

            # If White moved, a negative swing is bad for White.
            # If Black moved, a positive swing is bad for Black.
            sign = 1 if is_white_before else -1
            # The swing is recorded in the engine's own centipawns, like its
            # stored scores; the threshold is in Stockfish's, which the
            # Lichess-fitted policy uses (#426).
            player_swing = sign * (cp_after - cp_before)
            stockfish_swing = sign * (stockfish_after - stockfish_before)

            if stockfish_swing < -self.config.swing_threshold_cp:
                candidates.append(
                    CandidatePosition(
                        fen=board.fen(),  # Position after the mistake
                        move_index=i,
                        before_analysis=before_eval,
                        after_analysis=after_eval,
                        swing_cp=int(-player_swing),
                        # Truncated like swing_cp: a loss of at least N whole
                        # centipawns stays at least N.
                        stockfish_swing_cp=int(-stockfish_swing),
                    )
                )

        return FastPassResult(candidates=candidates, evaluations=evaluations)


@dataclass
class FocusedPassConfig:
    nodes: int = 1000000
    multipv: int = 4
    concurrency: int = 1
    on_evaluated: EvaluationCallback | None = None


class FocusedPassOrchestrator:
    def __init__(self, adapter: EngineAdapter, config: FocusedPassConfig = FocusedPassConfig()):
        self.adapter = adapter
        self.config = config

    async def run_focused_pass(self, candidates: list[CandidatePosition]) -> list[EngineAnalysis]:
        """
        Runs a focused pass over a list of candidate positions to get deep MultiPV analysis.
        """
        return await _analyze_positions(
            self.adapter,
            [candidate.fen for candidate in candidates],
            nodes=self.config.nodes,
            multipv=self.config.multipv,
            concurrency=self.config.concurrency,
            on_evaluated=self.config.on_evaluated,
        )
