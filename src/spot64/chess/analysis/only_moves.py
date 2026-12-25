"""Find only-moves: the best move of a position whose second-best move loses a lot.

Game analysis searches the position before every move a second time, at the
fast pass's node budget with MultiPV 2, through the job's batch adapter (the
batch pool, with its same-owner, same-engine reuse). The fast pass itself stays
at MultiPV 1: on Stockfish 18 at 10,000 nodes, MultiPV 2 changed the best move
in 42 of 174 positions of three real games, and the review's scores and bands
must not move. The second search is stored as its own ``EngineAnalysis`` row on
the source position, so export, import, Reset Progress and Delete Data carry it
like every other search, and no migration is needed.

The review (``spot64.api.game_review``) reads the gap at display time, as it
reads the bands. A position searched before this pass existed has no such row,
so its move's gap is unavailable (``None``), never zero.

The pass is best effort, like line scoring: a failed search leaves its position
without a gap, and the analysis goes on.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from spot64.chess.analysis.models import EngineAnalysis
from spot64.chess.analysis.review import REVIEW_NODES
from spot64.chess.boards import board_from
from spot64.providers.engine.uci import SEARCH_FAILURES, search_failure_reason
from spot64.providers.stockfish.adapter import EngineAdapter

logger = logging.getLogger(__name__)

ONLY_MOVE_MULTIPV = 2


def second_line_fens(initial_fen: str | None, moves: Sequence[str]) -> list[str]:
    """The distinct positions before each move that offer more than one legal move."""
    board = board_from(initial_fen)
    fens: dict[str, None] = {}
    for uci in moves:
        if board.legal_moves.count() > 1:
            fens.setdefault(board.fen())
        board.push_uci(uci)
    return list(fens)


async def search_second_lines(
    adapter: EngineAdapter,
    fens: Sequence[str],
    *,
    concurrency: int = 1,
    on_checked: Callable[[], None] | None = None,
) -> int:
    """Search each FEN at MultiPV 2; return how many searches failed.

    The results reach the caller through the adapter's call ledger
    (``BatchAnalysisAdapter.completed``), which the job stages with every other
    search. A failed search leaves its position without a gap.
    """
    gate = asyncio.Semaphore(max(1, concurrency))
    failures: list[str] = []

    async def search(fen: str) -> None:
        async with gate:
            try:
                await adapter.analyze_position(fen, nodes=REVIEW_NODES, multipv=ONLY_MOVE_MULTIPV)
            except SEARCH_FAILURES as error:
                # The pool has already discarded an engine that exited.
                failures.append(search_failure_reason(error))
            if on_checked is not None:
                on_checked()

    await asyncio.gather(*(search(fen) for fen in fens))
    if failures:
        logger.warning(
            "Only-move search left %d of %d positions without a gap: %s",
            len(failures),
            len(fens),
            ",".join(sorted(set(failures))),
        )
    return len(failures)


def is_second_line_search(analysis: EngineAnalysis) -> bool:
    config = analysis.config
    return config.get("multipv") == ONLY_MOVE_MULTIPV and config.get("nodes") == REVIEW_NODES


def second_line_searches(analyses: Iterable[EngineAnalysis]) -> dict[Any, EngineAnalysis]:
    """The earliest second-line search of each position, keyed by position id."""
    found: dict[Any, EngineAnalysis] = {}
    # Stored times come back from SQLite without a zone; compare them as naive.
    for analysis in sorted(
        analyses, key=lambda item: (item.created_at.replace(tzinfo=None), str(item.id))
    ):
        if is_second_line_search(analysis):
            found.setdefault(analysis.position_id, analysis)
    return found
