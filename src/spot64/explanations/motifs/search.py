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
from spot64.explanations.motifs.change import looks_like_blunder
from spot64.explanations.motifs.explain import explain_move
from spot64.explanations.motifs.lesson import PLIES, Lesson, kind_of
from spot64.explanations.motifs.lines import (
    FORCED_MATE,
    GOOD,
    MISTAKE,
    OPEN,
    Line,
    Lines,
    after,
    changes_a_mate,
    decided,
    threat_board,
)
from spot64.explanations.motifs.threats import read_threat
from spot64.providers.engine.uci import AnalysisLineLimitError, SingleLineEngineError
from spot64.providers.stockfish.pool import EnginePoolManager, PooledStockfishAdapter

NODES = 300_000  # before and after the move; a threat gets a third of it
LINE_LENGTH = 10  # half-moves
CONTINUED = 3  # times fewer positions for a search that only completes a line
CHOICES = 8  # first moves that one search compares
CLOSE = 0.06  # of the best one, for a move to be scored by a search of its own
SCORED = 5  # such moves, the best one included
RIVALS = 2  # other good moves, searched as long as the best one and the played one
UNSURE = 0.03  # of the chance to win: this close to the limit, both moves are searched again
LONGER = 3  # times as long
DEFENDS = 0.05  # of the best answer, for another one to count as a defence
DEFENCES = 2  # such answers
# Wall deadline for one lesson. Reaching it is an error, never a shorter search.
DEADLINE_S = 60.0


class LessonTooSlowError(Exception):
    """The engine was free, but this computer didn't finish the searches by the deadline."""


type Search = Callable[[chess.Board, int], Awaitable[Line]]
# The first few moves of one search, best first.
type Choices = Callable[[chess.Board, int], Awaitable[tuple[Line, ...]]]


async def _line(search: Search, board: chess.Board, nodes: int) -> Line:
    """A line of at least ``LINE_LENGTH`` half-moves that ends quietly, unless the game ends."""
    if board.is_game_over():
        return Line((), mate=0) if board.is_checkmate() else Line((), cp=0)
    line = await search(board, nodes)
    if not line.moves:
        raise ValueError("The engine gave no move")
    moves, end = list(line.moves), board.copy()
    for move in line.moves:
        end.push(move)
    while not _complete(board, moves) and not end.is_game_over():
        more = (await search(end, nodes // CONTINUED)).moves
        if not more:
            raise ValueError("The engine gave no move")
        for move in more:
            end.push(move)
        moves += more
    return replace(line, moves=tuple(moves))


def _complete(board: chess.Board, moves: Sequence[chess.Move]) -> bool:
    """Whether the line is long enough and doesn't stop in the middle of an exchange."""
    if len(moves) < LINE_LENGTH:
        return False
    at = after(board, moves[: LINE_LENGTH - 1])
    for move in moves[LINE_LENGTH - 1 :]:
        if not at.is_capture(move):
            return True
        at.push(move)
    return False


async def search_lines(
    search: Search,
    several: Choices,
    board: chess.Board,
    played: chess.Move,
    best: Line,
    reply: Line,
    nodes: int,
) -> Lines:
    """The lines for a lesson, and no search that can't change it."""
    kind = kind_of(board, played, best, reply)
    defences: tuple[tuple[chess.Move, ...], ...] = ()
    escapes: tuple[tuple[chess.Move, ...], ...] = ()
    if kind == "tactical" and -reply.score > -FORCED_MATE and reply.moves:
        line = (played, *reply.moves)
        escapes = await _answers(search, several, board, line, PLIES, nodes // 3)
        kind = kind_of(board, played, best, reply, escapes=escapes)
    if kind == "missed tactic" and best.score < FORCED_MATE:
        defences = await _answers(search, several, board, best.moves, 1, nodes // 3)
        kind = kind_of(board, played, best, reply, defences, escapes)

    async def threat(*moves: chess.Move) -> Line | None:
        passed = threat_board(after(board, moves))
        return None if passed is None else await _line(search, passed, nodes // 3)

    # A win can turn out not to be the reason, once the other good moves are known. A mate can't.
    if kind == "fine" or (kind == "missed tactic" and best.score >= FORCED_MATE):
        return Lines(best, reply, defences=defences, escapes=escapes)
    good, bad = best.moves[:PLIES], (played, *reply.moves[: PLIES - 1])
    if kind == "tactical":
        answer = await threat(*bad)
        told = read_threat(after(board, bad), answer)
        # Only a threat of mate comes before the lost material, so only then the best line matters.
        same = await threat(*good) if told and told.mate else None
        return Lines(
            best,
            reply,
            answer_best=same,
            answer_played=answer,
            before=await threat(),
            escapes=escapes,
        )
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
        escapes=escapes,
    )


async def _answers(
    search: Search,
    several: Choices,
    board: chess.Board,
    main: tuple[chess.Move, ...],
    plies: int,
    nodes: int,
) -> tuple[tuple[chess.Move, ...], ...]:
    """The line, and those with up to two other good moves after its first `plies` moves."""
    there = after(board, main[:plies])
    if there.is_game_over():
        return (main,)
    found = await several(there, nodes)
    top = max((line.win for line in found), default=0.0)
    lines = [main]
    for line in found:
        if line.moves[0] != main[plies] and top - line.win <= DEFENDS and len(lines) <= DEFENCES:
            start = (*main[:plies], line.moves[0])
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
    lines = [await _scored(search, board, move, nodes) for move in close]
    return tuple(sorted(lines, key=lambda line: -line.score))


async def _scored(
    search: Search, root: chess.Board, move: chess.Move, nodes: int, *, own: bool = True
) -> Line:
    """The line of one move, scored by a search of the board after it.

    The score is for the side that makes the move, or for the other side when it isn't `own`.
    """
    board = after(root, (move,))
    if board.is_game_over():
        if not board.is_checkmate():
            return Line((move,), cp=0)
        return Line((move,), mate=1 if own else 0)
    reply = await search(board, nodes)
    if not own:
        return replace(reply, moves=(move, *reply.moves))
    # Mated in 2 for the opponent is a mate in 3 with this move.
    mate = reply.mate and -reply.mate
    if reply.mate is not None and reply.mate <= 0:
        mate = 1 - reply.mate
    return Line((move, *reply.moves), cp=None if reply.cp is None else -reply.cp, mate=mate)


async def lesson_lines(
    engine: PooledStockfishAdapter, board: chess.Board, played: chess.Move, nodes: int = NODES
) -> Lines:
    """Every line behind a lesson, searched as the app searches them."""
    search, several = fresh_search(engine), fresh_choices(engine)

    async def whole(at: chess.Board, positions: int) -> Line:
        return await _line(search, at, positions)

    async def move(first: chess.Move, positions: int) -> Line:
        return await _scored(whole, board, first, positions)

    best = await whole(board, nodes)
    reply = await whole(after(board, (played,)), nodes)
    if best.moves[0] == played or not _may_be_mistake(best, reply) or _over(best, reply):
        return Lines(best, reply)
    choices = await scored(search, board, await several(board, nodes // 3), nodes // 3)
    top = max((line.win for line in choices), default=0.0)
    rivals = [
        line.moves[0]
        for line in choices
        if line.moves[0] not in (played, best.moves[0]) and top - line.win <= GOOD
    ][:RIVALS]
    compared = [await move(first, nodes) for first in (best.moves[0], *rivals)]
    compared.sort(key=lambda line: -line.score)
    best = compared[0]
    if abs(best.win - (1 - reply.win) - MISTAKE) < UNSURE:
        best = await move(best.moves[0], nodes * LONGER)
        reply = await whole(after(board, (played,)), nodes * LONGER)
    lines = await search_lines(search, several, board, played, best, reply, nodes)
    lines = replace(lines, choices=choices, offers=tuple(compared[1:]))
    if kind_of(board, played, best, reply) == "fine" or not reply.moves:
        return lines
    good = [best, *(line for line in lines.offers if best.win - line.win <= GOOD)]
    return replace(
        lines,
        skipped=await _skipped(search, board, reply.moves[0], nodes // 3),
        replays=await _replays(search, board, good, reply.moves[0], nodes // 3),
        tempting=await _tempting(search, board, good, nodes // 3),
    )


def _over(best: Line, reply: Line) -> bool:
    """Whether the game was decided, also if a rival scores a little better than the best move."""
    found = decided(best, reply)
    return found == "won" or (found == "lost" and best.win < OPEN[0] - UNSURE)


def _may_be_mistake(best: Line, reply: Line) -> bool:
    return best.win - (1 - reply.win) > MISTAKE - UNSURE or changes_a_mate(best, reply)


async def _skipped(
    search: Search, board: chess.Board, reply: chess.Move, nodes: int
) -> Line | None:
    """The player's line after passing, and after the same reply of the opponent."""
    passed = threat_board(board)
    if passed is None or not passed.is_legal(reply):
        return None
    return await _scored(search, passed, reply, nodes, own=False)


async def _replays(
    search: Search, board: chess.Board, good: Sequence[Line], reply: chess.Move, nodes: int
) -> tuple[Line, ...]:
    found = []
    for line in good:
        there = after(board, line.moves[:1])
        # A reply that takes another piece, or moves another one, isn't the same any more.
        if there.is_legal(reply) and there.piece_at(reply.from_square) == board.piece_at(
            reply.from_square
        ):
            told = await _scored(search, there, reply, nodes, own=False)
            found.append(replace(told, moves=(line.moves[0], *told.moves)))
    return tuple(found)


async def _tempting(
    search: Search, board: chess.Board, good: Sequence[Line], nodes: int
) -> tuple[Line, ...]:
    found = []
    for line in good:
        capture = looks_like_blunder(board, line.moves[0])
        if capture:
            there = after(board, line.moves[:1])
            told = await _scored(search, there, capture, nodes, own=False)
            found.append(replace(told, moves=(line.moves[0], *told.moves)))
    return tuple(found)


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
