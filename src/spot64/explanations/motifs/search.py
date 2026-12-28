"""Search the lines a coach lesson needs, the same way every time.

The saved game review is too shallow for this: it searches 10,000 positions for each move, and
its lines often stop before the point is made. So each lesson searches again: a fixed number of
positions, a new game before each search, and on from the end of a line that is too short to show
what it wins. The same move with the same engine on one thread then gives the same lesson.
"""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace

import chess

from spot64.chess.analysis.models import EngineLine
from spot64.chess.analysis.orchestration import stockfish_cp
from spot64.explanations.motifs.lesson import PLIES, Lesson, explain_move, kind_of
from spot64.explanations.motifs.lines import FORCED_MATE, Line, Lines, after, threat_board
from spot64.explanations.motifs.threats import read_threat
from spot64.providers.engine.uci import AnalysisLineLimitError, SingleLineEngineError
from spot64.providers.stockfish.pool import EnginePoolManager, PooledStockfishAdapter

NODES = 300_000  # before and after the move; a threat gets a third of it
LINE_LENGTH = 10  # half-moves
CHOICES = 8  # first moves that one search compares
CLOSE = 0.06  # of the best one, for a move to be scored by a search of its own
SCORED = 5  # such moves, the best one included
DEFENDS = 0.05  # of the opponent's best reply, for another one to count as a defence
DEFENCES = 2  # such replies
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


async def search_lines(
    search: Search, several: Choices, board: chess.Board, played: chess.Move, nodes: int
) -> Lines:
    """The lines for a lesson, and no search that can't change it."""
    best = await _line(search, board, nodes)
    reply = await _line(search, after(board, (played,)), nodes)
    kind = kind_of(board, played, best, reply)
    defences: tuple[tuple[chess.Move, ...], ...] = ()
    if kind == "missed tactic" and best.score < FORCED_MATE:
        defences = await _defences(search, several, board, best, nodes // 3)
        kind = kind_of(board, played, best, reply, defences)

    async def threat(*moves: chess.Move) -> Line | None:
        passed = threat_board(after(board, moves))
        return None if passed is None else await _line(search, passed, nodes // 3)

    if kind in ("fine", "missed tactic"):
        return Lines(best, reply, defences=defences)
    good, bad = best.moves[:PLIES], (played, *reply.moves[: PLIES - 1])
    if kind == "tactical":
        answer = await threat(*bad)
        told = read_threat(after(board, bad), answer)
        # Only a threat of mate comes before the lost material, so only then the best line matters.
        same = await threat(*good) if told and told.mate else None
        return Lines(best, reply, answer_best=same, answer_played=answer, before=await threat())
    # What the second line of a pair says counts only if the first one is a threat.
    threat_best, answer_played = await threat(good[0]), await threat(*bad)
    threat_played = answer_best = None
    if read_threat(after(board, good[:1]), threat_best):
        threat_played = await threat(played)
    if read_threat(after(board, bad), answer_played):
        answer_best = await threat(*good)
    return Lines(
        best,
        reply,
        threat_best,
        threat_played,
        answer_best,
        answer_played,
        await threat(),
        defences=defences,
    )


async def _defences(
    search: Search, several: Choices, board: chess.Board, best: Line, nodes: int
) -> tuple[tuple[chess.Move, ...], ...]:
    """The best line, and those after up to two other good replies to the best move."""
    there = after(board, best.moves[:1])
    if there.is_game_over():
        return (best.moves,)
    found = await several(there, nodes)
    top = max((line.win for line in found), default=0.0)
    lines = [best.moves]
    for line in found:
        if line.moves[0] != best.moves[1] and top - line.win <= DEFENDS and len(lines) <= DEFENCES:
            start = (best.moves[0], line.moves[0])
            lines.append((*start, *(await _line(search, after(board, start), nodes)).moves))
    return tuple(lines)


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


async def scored(
    search: Search, board: chess.Board, found: Sequence[Line], nodes: int
) -> tuple[Line, ...]:
    """The moves of ``found`` that are close to its best one, each scored by its own search.

    One search that compares many moves spends little on each, and its scores were up to 8 points
    off where these are 2.
    """
    top = max((line.win for line in found), default=0.0)
    close = [line.moves[0] for line in found if top - line.win <= CLOSE][:SCORED]
    lines = []
    for move in close:
        board.push(move)
        if board.is_game_over():
            line = Line((move,), mate=1) if board.is_checkmate() else Line((move,), cp=0)
        else:
            reply = await search(board, nodes)
            line = Line(
                (move, *reply.moves),
                cp=None if reply.cp is None else -reply.cp,
                # Mated in 2 for the opponent is a mate in 3 with this move.
                mate=None
                if reply.mate is None
                else 1 - reply.mate
                if reply.mate <= 0
                else -reply.mate,
            )
        board.pop()
        lines.append(line)
    return tuple(sorted(lines, key=lambda line: -line.score))


async def lesson_lines(
    engine: PooledStockfishAdapter, board: chess.Board, played: chess.Move, nodes: int = NODES
) -> Lines:
    """Every line behind a lesson, searched as the app searches them."""
    search, several = fresh_search(engine), fresh_choices(engine)
    lines = await search_lines(search, several, board, played, nodes)
    if kind_of(board, played, lines.best, lines.reply) == "fine":
        return lines
    found = await several(board, nodes // 3)
    return replace(lines, choices=await scored(search, board.copy(), found, nodes // 3))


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
