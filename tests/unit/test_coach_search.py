"""The searches behind a coach lesson."""

from dataclasses import replace
from typing import cast

import chess
import pytest

from benchmarks.coach_faults.stored import lines_from
from spot64.chess.analysis.models import EngineLine
from spot64.explanations.motifs import search as searches
from spot64.explanations.motifs.explain import explain_move
from spot64.explanations.motifs.lines import Line, Lines, after, threat_board
from spot64.explanations.motifs.search import (
    LINE_LENGTH,
    LONGER,
    _line,
    _read,
    lesson_lines,
    scored,
    search_lines,
)
from spot64.providers.stockfish.pool import PooledStockfishAdapter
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


async def test_short_lines_are_searched_on_from_their_end() -> None:
    engine, board = _Engine(), chess.Board(FEN)
    line = await _line(engine, board, 300)
    # Four searches of three half-moves reach ten. Only the first one decides the score.
    assert LINE_LENGTH == 10
    assert [nodes for _, nodes in engine.searches] == [300, 100, 100, 100]
    assert line.cp == 301 and len(line.moves) == 12
    assert board.fen() == FEN


async def test_a_long_line_is_searched_once() -> None:
    engine = _Engine(length=LINE_LENGTH)
    await _line(engine, chess.Board(FEN), 300)
    assert len(engine.searches) == 1


@pytest.mark.parametrize(
    ("game", "searches"),
    [
        # A lost bishop: what was threatened before the move and after the reply, and the lines
        # after two other answers.
        ("scss3c5n", 4),
        ("r5urywfn", 6),  # a missed win: the lines after two other defences, and the threats
        ("evvfluof", 4),  # the best move threatens something; does the played one?
        ("xrzn2h4d", 4),  # the reply threatens something; does the reply to the best move?
        ("4op0p4eh", 3),  # neither
    ],
)
async def test_a_lesson_searches_only_what_it_can_use(game: str, searches: int) -> None:
    entry = entry_of(game)
    recorded = lines_from(entry["300000"])
    board, played = chess.Board(entry["fen"]), chess.Move.from_uci(entry["move"])
    good, bad = recorded.best.moves, (played, *recorded.reply.moves)
    known = dict[str, Line]()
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
    for moves in others:
        known[after(board, moves[:2]).fen()] = Line(moves[2:], cp=0)
    escapes = recorded.escapes[1:]
    for moves in escapes:
        known[after(board, moves[:3]).fen()] = Line(moves[3:], cp=0)
    searched = []

    async def search(at: chess.Board, nodes: int) -> Line:
        searched.append(at.fen())
        return known[at.fen()]

    async def several(at: chess.Board, nodes: int) -> tuple[Line, ...]:
        if at.fen() == after(board, bad[:2]).fen():
            return tuple(Line(line[2:], cp=0) for line in (bad, *escapes))
        assert at.fen() == after(board, good[:1]).fen()
        return tuple(Line(line[1:], cp=0) for line in (good, *others))

    lines = await search_lines(search, several, board, played, recorded.best, recorded.reply, 300)
    assert len(searched) == searches
    told = replace(
        lines,
        **{
            name: getattr(recorded, name)
            for name in ("choices", "offers", "skipped", "replays", "tempting")
        },
    )
    assert explain_move(board, played, told) == explain(entry)


class _Scores:
    """Scores the board after each first move for the side that made it, and remembers the order."""

    def __init__(
        self, monkeypatch: pytest.MonkeyPatch, root: chess.Board, best: str, scores: dict[str, int]
    ) -> None:
        self.root, self.best, self.scores = root, chess.Move.from_uci(best), scores
        self.searches: list[tuple[str, int]] = []
        monkeypatch.setattr(searches, "fresh_search", lambda engine: self.search)
        monkeypatch.setattr(searches, "fresh_choices", lambda engine: self.several)

    async def search(self, board: chess.Board, nodes: int) -> Line:
        quiet, at = list[chess.Move](), board.copy()
        while len(quiet) < LINE_LENGTH and not at.is_game_over():
            quiet.append(min(at.legal_moves, key=chess.Move.uci))
            at.push(quiet[-1])
        if board == self.root:
            self.searches.append(("", nodes))
            rest = await self.search(after(board, (self.best,)), 0)
            return Line((self.best, *rest.moves), cp=self.scores[self.best.uci()])
        first = board.move_stack[len(self.root.move_stack)].uci() if board.move_stack else ""
        if nodes and len(board.move_stack) == 1:
            self.searches.append((first, nodes))
        sign = 1 if board.turn == self.root.turn else -1
        return Line(tuple(quiet), cp=sign * self.scores.get(first, 0))

    async def several(self, board: chess.Board, nodes: int) -> tuple[Line, ...]:
        return tuple(Line((chess.Move.from_uci(uci),), cp=0) for uci in self.scores)


async def _lines(played: str) -> Lines:
    engine = cast(PooledStockfishAdapter, None)
    return await lesson_lines(engine, chess.Board(), chess.Move.from_uci(played), 300)


async def test_the_best_move_is_the_one_that_scores_highest_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first search prefers e4. Searched like the played move, d4 is better."""
    engine = _Scores(
        monkeypatch, chess.Board(), "e2e4", {"e2e4": 30, "d2d4": 50, "c2c4": 40, "g2g4": -200}
    )
    lines = await _lines("g2g4")
    assert lines.best.moves[0].uci() == "d2d4" and lines.best.cp == 50
    assert [line.moves[0].uci() for line in lines.offers] == ["c2c4", "e2e4"]
    alone = [(move, nodes) for move, nodes in engine.searches if move and nodes == 300]
    assert alone == [("g2g4", 300), ("e2e4", 300), ("d2d4", 300), ("c2c4", 300)]


async def test_a_loss_close_to_the_limit_is_searched_longer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = _Scores(monkeypatch, chess.Board(), "e2e4", {"e2e4": 30, "a2a3": -30})
    await _lines("a2a3")
    longer = [move for move, nodes in engine.searches if nodes == 300 * LONGER]
    assert longer == ["e2e4", "a2a3"]


async def test_a_good_move_needs_only_its_own_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    for played in ("e2e4", "d2d4"):  # the best move, and one that is hardly worse
        engine = _Scores(monkeypatch, chess.Board(), "e2e4", {"e2e4": 30, "d2d4": 25})
        lines = await _lines(played)
        assert engine.searches == [("", 300), (played, 300)]
        assert explain_move(chess.Board(), chess.Move.from_uci(played), lines).kind == "fine"


@pytest.mark.parametrize(("best", "played"), [(-500, -900), (900, 650)])
async def test_a_move_in_a_decided_game_needs_only_its_own_lines(
    monkeypatch: pytest.MonkeyPatch, best: int, played: int
) -> None:
    engine = _Scores(monkeypatch, chess.Board(), "e2e4", {"e2e4": best, "a2a3": played})
    lines = await _lines("a2a3")
    assert engine.searches == [("", 300), ("a2a3", 300)]
    assert explain_move(chess.Board(), chess.Move.from_uci("a2a3"), lines).kind == "fine"


async def test_a_move_that_ends_the_game_is_not_searched(monkeypatch: pytest.MonkeyPatch) -> None:
    """1.f3 e5 2.g4 Qh4#: the mate is the engine's best move too, and nothing follows it."""
    board = chess.Board("rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq g3 0 2")
    mate = chess.Move.from_uci("d8h4")
    searched: list[str] = []

    async def search(at: chess.Board, nodes: int) -> Line:
        searched.append(at.fen())
        return Line((mate,), mate=1)

    monkeypatch.setattr(searches, "fresh_search", lambda engine: search)
    lines = await lesson_lines(cast(PooledStockfishAdapter, None), board, mate, 300)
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
        await _line(search, chess.Board(FEN), 300)


@pytest.mark.parametrize("game", ["5wg6toqo", "12xd9lzs"])
def test_a_better_move_that_looks_like_a_blunder_comes_with_its_line(game: str) -> None:
    """Nxd4 gives up the queen and cxd5 a rook. The recorded line starts with that capture."""
    entry = entry_of(game)
    lines = lines_from(entry["300000"])
    board = after(chess.Board(entry["fen"]), lines.best.moves[:1])
    (tempting,) = (line for line in lines.tempting if line.moves[0] == lines.best.moves[0])
    assert board.is_capture(tempting.moves[1])
    assert board.piece_type_at(tempting.moves[1].to_square) in (chess.QUEEN, chess.ROOK)


@pytest.mark.parametrize("game", ["u48irgpe", "vjmdkoxr"])
def test_the_reply_is_played_again_after_the_better_move(game: str) -> None:
    entry = entry_of(game)
    lines = lines_from(entry["300000"])
    assert lines.replays
    for replay in lines.replays:
        assert replay.moves[1] == lines.reply.moves[0]
        assert after(chess.Board(entry["fen"]), replay.moves[:1]).is_legal(replay.moves[1])
