"""Search the lines a coach lesson needs, the same way every time.

The saved game review is too shallow for this: it searches 10,000 positions for each move, and
its lines often stop before the point is made. So each lesson searches again: a fixed number of
positions, a new game before each search, and on from the end of a line that is too short to show
what it wins. The same move with the same engine on one thread then gives the same lesson.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import replace

import chess

from spot64.chess.analysis.models import EngineLine
from spot64.chess.analysis.orchestration import stockfish_cp
from spot64.explanations.motifs.lesson import Lesson, Line, Lines, explain_move, threat_board
from spot64.providers.engine.uci import AnalysisLineLimitError, SingleLineEngineError
from spot64.providers.stockfish.pool import EnginePoolManager, PooledStockfishAdapter

NODES = 300_000  # before and after the move; a threat gets a third of it
LINE_LENGTH = 10  # half-moves
CHOICES = 3  # moves that a lesson offers, the best one included
# Wall deadline for one lesson. Reaching it is an error, never a shorter search.
DEADLINE_S = 60.0


class LessonTooSlowError(Exception):
    """The engine was free, but this computer didn't finish the searches by the deadline."""


type Search = Callable[[chess.Board, int], Awaitable[Line]]
# The first few moves of one search, best first.
type Choices = Callable[[chess.Board, int], Awaitable[tuple[Line, ...]]]


async def _line(search: Search, board: chess.Board, nodes: int) -> Line:
    """A line of at least ``LINE_LENGTH`` half-moves, unless the game ends first."""
    if board.is_game_over():
        return Line((), mate=0) if board.is_checkmate() else Line((), cp=0)
    line = await search(board, nodes)
    if not line.moves:
        raise ValueError("The engine gave no move")
    moves, end = list(line.moves), board.copy()
    for move in line.moves:
        end.push(move)
    while len(moves) < LINE_LENGTH and not end.is_game_over():
        more = (await search(end, nodes)).moves
        if not more:
            raise ValueError("The engine gave no move")
        for move in more:
            end.push(move)
        moves += more
    return replace(line, moves=tuple(moves))


async def _threat(search: Search, board: chess.Board, move: chess.Move, nodes: int) -> Line | None:
    after = board.copy()
    after.push(move)
    passed = threat_board(after)
    return None if passed is None else await _line(search, passed, nodes)


async def search_lines(search: Search, board: chess.Board, played: chess.Move, nodes: int) -> Lines:
    after = board.copy()
    after.push(played)
    best = await _line(search, board, nodes)
    reply = await _line(search, after, nodes)
    is_best = best.moves[0] == played
    return Lines(
        best,
        reply,
        threat_best=await _threat(search, board, best.moves[0], nodes // 3),
        threat_played=None if is_best else await _threat(search, board, played, nodes // 3),
    )


def _read(line: EngineLine) -> Line:
    moves = tuple(chess.Move.from_uci(uci) for uci in line.pv)
    cp = line.score_cp
    if cp is not None:
        cp = round(stockfish_cp(cp, line.model_dump(exclude_none=True)))
    return Line(moves, cp=cp, mate=line.score_mate)


def fresh_search(engine: PooledStockfishAdapter) -> Search:
    """Each search starts a new game, so nothing from the one before it can change it."""

    async def search(board: chess.Board, nodes: int) -> Line:
        await engine.reset()
        (found, *_) = (await engine.analyze_position(board, nodes=nodes)).lines()
        return _read(found)

    return search


def fresh_choices(engine: PooledStockfishAdapter) -> Choices:
    """As many of the first moves as the engine can search, up to ``CHOICES``.

    An engine that gives one line has no choices, and the lesson offers only the best move.
    """

    async def several(board: chess.Board, nodes: int, count: int) -> tuple[Line, ...]:
        await engine.reset()
        found = await engine.analyze_position(board, nodes=nodes, multipv=count)
        return tuple(_read(line) for line in found.lines() if line.pv)

    async def choices(board: chess.Board, nodes: int) -> tuple[Line, ...]:
        try:
            return await several(board, nodes, CHOICES)
        except AnalysisLineLimitError as limit:
            return await several(board, nodes, limit.maximum) if limit.maximum > 1 else ()
        except SingleLineEngineError:
            return ()

    return choices


async def lesson_lines(
    engine: PooledStockfishAdapter, board: chess.Board, played: chess.Move
) -> Lines:
    """Every line behind a lesson, searched as the app searches them."""
    lines = await search_lines(fresh_search(engine), board, played, NODES)
    return replace(lines, choices=await fresh_choices(engine)(board, NODES))


async def coach_lesson(manager: EnginePoolManager, fen: str, played: chess.Move) -> Lesson:
    """The lesson for ``played``; ``TimeoutError`` means that the engines are busy."""
    deadline = asyncio.get_running_loop().time() + DEADLINE_S
    board = chess.Board(fen)
    searching = False
    try:
        async with manager.on_demand_engine(deadline) as engine:
            searching = True
            lines = await lesson_lines(engine, board, played)
    except TimeoutError:
        if searching:
            raise LessonTooSlowError from None
        raise
    return explain_move(board, played, lines)
