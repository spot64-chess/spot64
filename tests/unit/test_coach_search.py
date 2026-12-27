"""The searches behind a coach lesson."""

import chess
import pytest

from spot64.chess.analysis.models import EngineLine
from spot64.explanations.motifs.lesson import Line, explain_move
from spot64.explanations.motifs.search import LINE_LENGTH, _read, search_lines

pytestmark = pytest.mark.anyio

# From #311: White takes the pawn on e5 and loses a piece to 4...Qg5.
FEN = "r1bqkbnr/pppp1ppp/8/4p3/2BnP3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"


class _Engine:
    """Gives the first legal moves by name, a few at a time, and remembers every search."""

    def __init__(self, length: int = 3) -> None:
        self.length = length
        self.searches: list[tuple[str, int]] = []

    async def __call__(self, board: chess.Board, nodes: int) -> Line:
        self.searches.append((board.fen(), nodes))
        moves, at = [], board.copy()
        while len(moves) < self.length and not at.is_game_over():
            moves.append(min(at.legal_moves, key=chess.Move.uci))
            at.push(moves[-1])
        return Line(tuple(moves), cp=len(self.searches))


async def test_short_lines_are_searched_on_from_their_end() -> None:
    engine = _Engine()
    board = chess.Board(FEN)
    lines = await search_lines(engine, board, chess.Move.from_uci("f3e5"), 300)
    # Each of the four lines needs four searches of three half-moves to reach ten.
    assert LINE_LENGTH == 10
    assert [nodes for _, nodes in engine.searches] == [300] * 8 + [100] * 8
    after = board.copy()
    after.push_uci("f3e5")
    starts = [fen for fen, _ in engine.searches[::4]]
    assert starts[:2] == [board.fen(), after.fen()]
    # The score is the one of the search from the start of the line.
    assert (lines.best.cp, lines.reply.cp) == (1, 5)
    assert len(lines.best.moves) == len(lines.reply.moves) == 12
    assert board.fen() == FEN


async def test_a_long_line_is_searched_once() -> None:
    engine = _Engine(length=LINE_LENGTH)
    await search_lines(engine, chess.Board(FEN), chess.Move.from_uci("f3e5"), 300)
    assert len(engine.searches) == 4


async def test_a_move_that_ends_the_game_is_not_searched() -> None:
    """1.f3 e5 2.g4 Qh4#: the mate is the engine's best move too, and nothing follows it."""
    board = chess.Board("rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq g3 0 2")
    mate = chess.Move.from_uci("d8h4")
    searched: list[str] = []

    async def search(at: chess.Board, nodes: int) -> Line:
        searched.append(at.fen())
        return Line((mate,), mate=1)

    lines = await search_lines(search, board, mate, 300)
    assert searched == [board.fen()]
    assert explain_move(board, mate, lines).kind == "fine"


def test_a_score_is_read_on_stockfishs_scale() -> None:
    """The chance to win is fitted to Stockfish's centipawns, and an engine can count in others."""
    assert _read(EngineLine(pv=["e2e4"], score_cp=300, score_scale=2.0)).cp == 150
    assert _read(EngineLine(pv=["e2e4"], score_cp=300)).cp == 300


async def test_an_engine_without_a_move_is_an_error() -> None:
    async def search(at: chess.Board, nodes: int) -> Line:
        return Line((), cp=0)

    with pytest.raises(ValueError, match="no move"):
        await search_lines(search, chess.Board(FEN), chess.Move.from_uci("f3e5"), 300)
