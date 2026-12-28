"""The searches behind a coach lesson."""

from dataclasses import replace

import chess
import pytest

from benchmarks.coach_faults.stored import lines_from
from spot64.chess.analysis.models import EngineLine
from spot64.explanations.motifs.lesson import explain_move
from spot64.explanations.motifs.lines import Line, after, threat_board
from spot64.explanations.motifs.search import LINE_LENGTH, _read, scored, search_lines
from tests.unit.coach_mistakes import entry_of, explain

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
        moves, at = list[chess.Move](), board.copy()
        while len(moves) < self.length and not at.is_game_over():
            moves.append(min(at.legal_moves, key=chess.Move.uci))
            at.push(moves[-1])
        return Line(tuple(moves), cp=300 + len(self.searches))


async def _no_choices(board: chess.Board, nodes: int) -> tuple[Line, ...]:
    return ()


async def test_short_lines_are_searched_on_from_their_end() -> None:
    engine = _Engine()
    board = chess.Board(FEN)
    lines = await search_lines(engine, _no_choices, board, chess.Move.from_uci("f3e5"), 300)
    # Each line needs four searches of three half-moves to reach ten. The moves before and after
    # get all the positions, and what one side threatens a third of them.
    assert LINE_LENGTH == 10
    nodes = [nodes for _, nodes in engine.searches]
    assert nodes[:8] == [300] * 8 and len(nodes) % 4 == 0
    assert set(nodes[8:]) == {100}
    played = after(board, (chess.Move.from_uci("f3e5"),))
    starts = [fen for fen, _ in engine.searches[::4]]
    assert starts[:2] == [board.fen(), played.fen()]
    # The score is the one of the search from the start of the line.
    assert (lines.best.cp, lines.reply.cp) == (301, 305)
    assert len(lines.best.moves) == len(lines.reply.moves) == 12
    assert board.fen() == FEN


async def test_a_long_line_is_searched_once() -> None:
    engine = _Engine(length=LINE_LENGTH)
    await search_lines(engine, _no_choices, chess.Board(FEN), chess.Move.from_uci("f3e5"), 300)
    starts = [fen for fen, _ in engine.searches]
    assert len(set(starts)) == len(starts)


@pytest.mark.parametrize(
    ("game", "searches"),
    [
        ("4gx4mkad", 2),  # the best move
        # A lost bishop: what was threatened before the move and after the reply, and the lines
        # after two other answers.
        ("scss3c5n", 6),
        ("r5urywfn", 8),  # a missed win: the lines after two other defences, and the threats
        ("evvfluof", 6),  # the best move threatens something; does the played one?
        ("xrzn2h4d", 6),  # the reply threatens something; does the reply to the best move?
        ("4op0p4eh", 5),  # neither
    ],
)
async def test_a_lesson_searches_only_what_it_can_use(game: str, searches: int) -> None:
    entry = entry_of(game)
    recorded = lines_from(entry["300000"])
    board, played = chess.Board(entry["fen"]), chess.Move.from_uci(entry["move"])
    good, bad = recorded.best.moves, (played, *recorded.reply.moves)
    known = {board.fen(): recorded.best, after(board, bad[:1]).fen(): recorded.reply}
    for moves, line in (
        (good[:1], recorded.threat_best),
        (bad[:1], recorded.threat_played),
        (good[:2], recorded.answer_best),
        (bad[:2], recorded.answer_played),
        ((), recorded.before),
    ):
        passed = threat_board(after(board, moves))
        if passed is not None and line is not None:
            known[passed.fen()] = line
    others = recorded.defences[1:]
    for line in others:
        known[after(board, line[:2]).fen()] = Line(line[2:], cp=0)
    escapes = recorded.escapes[1:]
    for line in escapes:
        known[after(board, line[:3]).fen()] = Line(line[3:], cp=0)
    searched = []

    async def search(at: chess.Board, nodes: int) -> Line:
        searched.append(at.fen())
        return known[at.fen()]

    async def several(at: chess.Board, nodes: int) -> tuple[Line, ...]:
        if at.fen() == after(board, bad[:2]).fen():
            return tuple(Line(line[2:], cp=0) for line in (bad, *escapes))
        assert at.fen() == after(board, good[:1]).fen()
        return tuple(Line(line[1:], cp=0) for line in (good, *others))

    lines = await search_lines(search, several, board, played, 300)
    assert len(searched) == searches
    told = replace(lines, choices=recorded.choices, offers=recorded.offers)
    assert explain_move(board, played, told) == explain(entry)


async def test_a_good_move_needs_only_its_own_lines() -> None:
    board = chess.Board(FEN)
    engine = _Engine(length=LINE_LENGTH)
    best = min(board.legal_moves, key=chess.Move.uci)
    lines = await search_lines(engine, _no_choices, board, best, 300)
    assert len(engine.searches) == 2
    assert explain_move(board, best, lines).kind == "fine"


async def test_a_move_that_ends_the_game_is_not_searched() -> None:
    """1.f3 e5 2.g4 Qh4#: the mate is the engine's best move too, and nothing follows it."""
    board = chess.Board("rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq g3 0 2")
    mate = chess.Move.from_uci("d8h4")
    searched: list[str] = []

    async def search(at: chess.Board, nodes: int) -> Line:
        searched.append(at.fen())
        return Line((mate,), mate=1)

    lines = await search_lines(search, _no_choices, board, mate, 300)
    assert searched == [board.fen()]
    assert explain_move(board, mate, lines).kind == "fine"


async def test_each_good_move_is_scored_by_its_own_search() -> None:
    """One search of many moves puts them close together. Alone, the second one is far behind."""
    board = chess.Board()
    e4, d4, a4, h4 = (chess.Move.from_uci(uci) for uci in ("e2e4", "d2d4", "a2a4", "h2h4"))
    found = [Line((e4,), cp=40), Line((d4,), cp=30), Line((a4,), cp=20), Line((h4,), cp=-90)]
    after_it = {"e2e4": 40, "d2d4": -50, "a2a4": 60}
    searched = []

    async def search(at: chess.Board, nodes: int) -> Line:
        searched.append((at.peek().uci(), nodes))
        return Line((chess.Move.from_uci("a7a6"),), cp=-after_it[at.peek().uci()])

    lines = await scored(search, board, found, 100)
    assert searched == [("e2e4", 100), ("d2d4", 100), ("a2a4", 100)]  # h4 is too far behind
    assert [(line.moves[0], line.cp) for line in lines] == [(a4, 60), (e4, 40), (d4, -50)]
    assert board == chess.Board()


async def test_the_score_of_a_mate_is_the_players() -> None:
    board = chess.Board("6k1/5ppp/8/8/8/8/5PPP/1Q2R1K1 w - - 0 1")
    mates, waits = chess.Move.from_uci("e1e8"), chess.Move.from_uci("h2h3")

    async def search(at: chess.Board, nodes: int) -> Line:
        return Line((chess.Move.from_uci("h7h6"),), mate=-1)

    lines = await scored(search, board, [Line((mates,), mate=1), Line((waits,), mate=2)], 100)
    assert [(line.moves[0], line.mate) for line in lines] == [(mates, 1), (waits, 2)]


def test_a_score_is_read_on_stockfishs_scale() -> None:
    """The chance to win is fitted to Stockfish's centipawns, and an engine can count in others."""
    assert _read(EngineLine(pv=["e2e4"], score_cp=300, score_scale=2.0)).cp == 150
    assert _read(EngineLine(pv=["e2e4"], score_cp=300)).cp == 300


async def test_an_engine_without_a_move_is_an_error() -> None:
    async def search(at: chess.Board, nodes: int) -> Line:
        return Line((), cp=0)

    with pytest.raises(ValueError, match="no move"):
        await search_lines(search, _no_choices, chess.Board(FEN), chess.Move.from_uci("f3e5"), 300)
