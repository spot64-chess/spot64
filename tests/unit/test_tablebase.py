import random
import shutil
from collections.abc import Iterator
from pathlib import Path

import chess
import chess.variant
import pytest

from spot64.providers.engine.tablebase import (
    BUNDLED_DIRECTORY,
    FIFTY_MOVE_PLIES,
    SEVENTY_FIVE_MOVE_PLIES,
    EndgameTables,
    ExactResult,
    NoExactResult,
    apply_halfmove_clock,
    file_matches,
    installed_tables,
    load_manifest,
    open_tables,
    other_side,
    reload_installed_tables,
    seventy_five_move_draw,
    seventy_five_move_limit,
    table_directories,
)

# White to move wins with king and rook against king.
ROOK_WIN = "4k3/8/8/8/8/8/8/R3K3 w - - 0 1"
# Black to move loses the same ending.
ROOK_LOSS = "4k3/8/8/8/8/8/8/R3K3 b - - 0 1"
# The rook is attacked: keeping it wins, leaving it en prise draws.
ROOK_EN_PRISE = "8/8/8/8/8/4k3/3R4/7K w - - 0 1"


@pytest.fixture(scope="module")
def tables() -> Iterator[EndgameTables]:
    opened = open_tables([BUNDLED_DIRECTORY])
    yield opened
    opened.close()


def at_clock(fen: str, clock: int) -> chess.Board:
    board = chess.Board(fen)
    board.halfmove_clock = clock
    return board


def copy_tables(directory: Path, *materials: str) -> None:
    for material in materials:
        for suffix in (".rtbw", ".rtbz"):
            shutil.copy(BUNDLED_DIRECTORY / f"{material}{suffix}", directory)


def test_every_bundled_table_verifies_and_covers_all_small_endings(
    tables: EndgameTables,
) -> None:
    bundled = {name for name, entry in load_manifest().items() if entry.set == "bundled"}
    assert {entry.pieces for entry in load_manifest().values() if entry.set == "bundled"} == {
        3,
        4,
    }
    assert {path.name for path in BUNDLED_DIRECTORY.glob("*.rtb[wz]")} == bundled
    assert len(tables.coverage) == 35
    assert tables.rejected == frozenset()


def test_known_win_loss_and_draw(tables: EndgameTables) -> None:
    win = tables.probe(chess.Board(ROOK_WIN))
    assert isinstance(win, ExactResult) and win.outcome == "win"
    assert win.plies_to_zeroing is not None and win.plies_to_zeroing > 0
    loss = tables.probe(chess.Board(ROOK_LOSS))
    assert isinstance(loss, ExactResult) and loss.outcome == "loss"
    # Rook against rook, and the king in front of the pawn with the defender to move.
    assert tables.probe(chess.Board("4k3/8/8/8/8/1r6/8/R3K3 w - - 0 1")) == ExactResult(
        "draw", None
    )
    assert tables.probe(chess.Board("4k3/4P3/4K3/8/8/8/8/8 b - - 0 1")) == ExactResult("draw", None)
    assert tables.probe(chess.Board("k7/8/8/8/8/8/8/K7 w - - 0 1")) == ExactResult("draw", None)


def test_the_halfmove_clock_turns_a_win_into_a_claimable_draw(tables: EndgameTables) -> None:
    start = tables.probe(chess.Board(ROOK_WIN))
    assert isinstance(start, ExactResult) and start.plies_to_zeroing is not None
    distance = start.plies_to_zeroing
    # Room for the distance plus the one ply the tables may round away.
    latest_win = FIFTY_MOVE_PLIES - distance - 1
    assert tables.probe(at_clock(ROOK_WIN, latest_win)) == ExactResult("win", distance)
    assert tables.probe(at_clock(ROOK_WIN, latest_win + 1)) == NoExactResult(
        "near_fifty_move_limit"
    )
    assert tables.probe(at_clock(ROOK_WIN, latest_win + 2)) == ExactResult(
        "win_but_claimable_draw", distance
    )
    saved = tables.probe(at_clock(ROOK_LOSS, 99))
    assert isinstance(saved, ExactResult) and saved.outcome == "loss_but_claimable_draw"


def test_the_seventy_five_move_rule_draws_a_win_that_comes_too_late(
    tables: EndgameTables,
) -> None:
    distance = 23
    assert tables.probe(chess.Board(ROOK_WIN)) == ExactResult("win", distance)
    # Room for the distance plus the one ply the tables may round away.
    latest = SEVENTY_FIVE_MOVE_PLIES - distance - 1
    assert tables.probe(at_clock(ROOK_WIN, latest)) == ExactResult(
        "win_but_claimable_draw", distance
    )
    assert tables.probe(at_clock(ROOK_WIN, latest + 1)) == NoExactResult(
        "near_seventy_five_move_limit"
    )
    assert tables.probe(at_clock(ROOK_WIN, latest + 2)) == ExactResult("draw", None)
    assert tables.probe(at_clock(ROOK_WIN, 130)) == ExactResult("draw", None)
    # The defender is drawn outright, which beats claiming.
    defended = tables.probe(at_clock(ROOK_LOSS, 140))
    assert defended == ExactResult("draw", None)


@pytest.mark.parametrize(
    "fen",
    [
        ROOK_WIN,
        # Material the tables do not hold, and castling rights.
        "4k3/8/8/8/8/8/2PPP3/R3K3 w - - 0 1",
        "4k3/8/8/8/8/8/8/R3K3 w Q - 0 1",
    ],
)
@pytest.mark.parametrize("clock", [150, 151, 400])
def test_a_game_drawn_by_seventy_five_moves_stays_drawn(
    tables: EndgameTables, fen: str, clock: int
) -> None:
    board = at_clock(fen, clock)
    assert tables.probe(board) == ExactResult("draw", None)
    moves = tables.probe_moves(board)
    assert set(moves) == set(board.legal_moves)
    assert set(moves.values()) == {ExactResult("draw", None)}


def test_a_mate_by_the_150th_ply_stands_and_a_later_one_does_not(
    tables: EndgameTables,
) -> None:
    mate = chess.Move.from_uci("h2h8")
    mated = at_clock("k7/8/1K6/8/8/8/7Q/8 w - - 0 1", 149)
    mated.push(mate)
    assert mated.halfmove_clock == SEVENTY_FIVE_MOVE_PLIES and mated.is_checkmate()
    assert not seventy_five_move_draw(mated)
    assert tables.probe(mated) == ExactResult("loss", 0)
    mated.halfmove_clock = SEVENTY_FIVE_MOVE_PLIES + 1
    assert tables.probe(mated) == ExactResult("draw", None)


@pytest.mark.parametrize("clock", [0, 98, 99, 100, 149])
def test_mate_ends_the_game_before_any_draw_claim(tables: EndgameTables, clock: int) -> None:
    # White mates with Qh8; nothing the clock says lets Black claim a draw first.
    board = at_clock("k7/8/1K6/8/8/8/7Q/8 w - - 0 1", clock)
    assert tables.probe(board) == ExactResult("win", 1)
    mate = chess.Move.from_uci("h2h8")
    assert tables.probe_moves(board)[mate] == ExactResult("win", 0)
    board.push(mate)
    assert board.is_checkmate()
    assert tables.probe(board) == ExactResult("loss", 0)


@pytest.mark.parametrize(
    ("fen", "move"),
    [
        # White takes the bishop, or promotes, and Black never moves with the clock at 100.
        ("8/3k2K1/8/8/8/2Q5/8/b7 w - - 0 1", "c3a1"),
        ("8/1P4K1/3p4/k7/8/8/8/8 w - - 0 1", "b7b8q"),
    ],
)
@pytest.mark.parametrize("clock", [98, 99, 100, 101])
def test_a_winning_capture_or_pawn_move_wins_whatever_the_clock(
    tables: EndgameTables, fen: str, move: str, clock: int
) -> None:
    board = at_clock(fen, clock)
    assert tables.probe(board) == ExactResult("win", 1)
    result = tables.probe_moves(board)[chess.Move.from_uci(move)]
    assert isinstance(result, ExactResult) and result.outcome == "win"


def test_the_defender_can_claim_instead_of_moving(tables: EndgameTables) -> None:
    # Every Black move lets White promote at once, or pushes Black's own pawn.
    fen = "8/6KP/8/1p6/8/8/8/7k b - - 0 1"
    lost = at_clock(fen, 98)
    assert tables.probe(lost) == ExactResult("loss", 1)
    assert set(tables.probe_moves(lost).values()) == {ExactResult("loss", 1)}
    # With 99 plies played Black claims with a king move instead of playing it.
    saved = tables.probe(at_clock(fen, 99))
    assert isinstance(saved, ExactResult) and saved.outcome == "loss_but_claimable_draw"
    assert set(tables.probe_moves(at_clock(fen, 99)).values()) == {ExactResult("loss", 1)}


def test_a_result_near_the_limit_is_worked_out_from_the_moves(tables: EndgameTables) -> None:
    # The tables' distance is 1 and may be 2: at clock 99 that decides the outcome.
    board = at_clock("8/8/Q7/K5k1/3R4/8/8/8 w - - 0 1", 99)
    assert apply_halfmove_clock(2, 1, 99) == NoExactResult("near_fifty_move_limit")
    moves = tables.probe_moves(board)
    assert {result.outcome for result in moves.values() if isinstance(result, ExactResult)} == {
        "win_but_claimable_draw"
    }
    assert len(moves) == len(list(board.legal_moves))
    result = tables.probe(board)
    assert isinstance(result, ExactResult) and result.outcome == "win_but_claimable_draw"


_RANK = {"loss": 0, "loss_but_claimable_draw": 1, "draw": 2, "win_but_claimable_draw": 3, "win": 4}


def test_exact_results_near_the_limit_never_contradict_their_moves(
    tables: EndgameTables,
) -> None:
    pieces = "QRBNPqrbnp"
    sample = random.Random(484)
    checked = 0
    while checked < 80:
        board = chess.Board(None)
        squares = sample.sample(range(64), 4)
        board.set_piece_at(squares[0], chess.Piece(chess.KING, chess.WHITE))
        board.set_piece_at(squares[1], chess.Piece(chess.KING, chess.BLACK))
        for square in squares[2:]:
            board.set_piece_at(square, chess.Piece.from_symbol(sample.choice(pieces)))
        board.turn = sample.choice([chess.WHITE, chess.BLACK])
        if not board.is_valid() or board.is_game_over():
            continue
        start = tables.probe(board)
        if not isinstance(start, ExactResult) or start.plies_to_zeroing is None:
            continue
        # Clocks around the ones where the tables' rounding decides the outcome.
        distance = start.plies_to_zeroing
        shortest = distance - FIFTY_MOVE_PLIES if distance > FIFTY_MOVE_PLIES else distance
        board.halfmove_clock = max(
            1,
            sample.choice(
                [FIFTY_MOVE_PLIES - distance + shift for shift in (-1, 0, 1)]
                + [SEVENTY_FIVE_MOVE_PLIES - shortest + shift for shift in (-1, 0, 1)]
                + [99, 100, 148, 149]
            ),
        )
        checked += 1
        result = tables.probe(board)
        moves = tables.probe_moves(board)
        if seventy_five_move_draw(board):
            # A drawn game stays drawn, whatever move follows.
            assert result == ExactResult("draw", None)
            assert set(moves.values()) == {ExactResult("draw", None)}
            continue
        for move, after_move in moves.items():
            after = board.copy(stack=False)
            after.push(move)
            assert after_move == other_side(tables.probe(after))
        if not isinstance(result, ExactResult):
            continue
        known = [_RANK[each.outcome] for each in moves.values() if isinstance(each, ExactResult)]
        # No move does better than the position, so a winning move makes it a win.
        assert max(known, default=0) <= _RANK[result.outcome], board.fen()
        # With every move settled, the best one is the position's result, unless
        # the player to move can claim the draw instead of moving.
        if len(known) == len(moves) and board.halfmove_clock < FIFTY_MOVE_PLIES - 1:
            assert max(known) == _RANK[result.outcome], board.fen()


def test_the_tables_own_fifty_move_results_and_zero_clock() -> None:
    assert apply_halfmove_clock(1, 120, 0) == ExactResult("win_but_claimable_draw", 120)
    assert apply_halfmove_clock(-1, -105, 0) == ExactResult("loss_but_claimable_draw", 105)
    # With no plies used, the tables' rounding never changes the outcome.
    assert apply_halfmove_clock(2, 100, 0) == ExactResult("win", 100)
    assert apply_halfmove_clock(-2, -100, 0) == ExactResult("loss", 100)
    assert apply_halfmove_clock(0, 0, 60) == ExactResult("draw", None)


@pytest.mark.parametrize(
    ("wdl", "dtz", "clock", "expected"),
    [
        # The next capture or pawn move must come by ply 150; the distance may be one short.
        (2, 23, 126, ExactResult("win_but_claimable_draw", 23)),
        (2, 23, 127, NoExactResult("near_seventy_five_move_limit")),
        (2, 23, 128, ExactResult("draw", None)),
        (-2, -23, 128, ExactResult("draw", None)),
        (2, 100, 49, ExactResult("win_but_claimable_draw", 100)),
        (2, 100, 50, NoExactResult("near_seventy_five_move_limit")),
        (2, 100, 51, ExactResult("draw", None)),
        # A distance past 100 may count a later phase's 100 plies: only its
        # shortest reading can prove the draw.
        (1, 120, 129, ExactResult("win_but_claimable_draw", 120)),
        (1, 120, 130, NoExactResult("near_seventy_five_move_limit")),
        (-1, -120, 131, ExactResult("draw", None)),
        (1, 250, 0, NoExactResult("near_seventy_five_move_limit")),
        (1, 251, 0, ExactResult("draw", None)),
    ],
)
def test_the_seventy_five_move_limit_by_distance_and_clock(
    wdl: int, dtz: int, clock: int, expected: ExactResult | NoExactResult
) -> None:
    assert apply_halfmove_clock(wdl, dtz, clock) == expected


def test_an_unrounded_distance_decides_the_ply_at_150() -> None:
    assert seventy_five_move_limit(1, 149, rounded=False) is None
    assert seventy_five_move_limit(2, 149, rounded=False) == ExactResult("draw", None)
    # Past 100 the distance may still mean a later phase's longer count.
    assert seventy_five_move_limit(120, 130, rounded=False) == NoExactResult(
        "near_seventy_five_move_limit"
    )


def test_closed_tables_give_no_move_results_in_a_drawn_game(tmp_path: Path) -> None:
    copy_tables(tmp_path, "KRvK")
    closed = open_tables([tmp_path])
    closed.close()
    board = at_clock(ROOK_WIN, 150)
    assert closed.probe(board) == NoExactResult("unreadable")
    assert set(closed.probe_moves(board).values()) == {NoExactResult("unreadable")}


def test_moves_are_judged_for_the_player_making_them(tables: EndgameTables) -> None:
    board = chess.Board(ROOK_EN_PRISE)
    results = tables.probe_moves(board)
    assert set(results) == set(board.legal_moves)
    assert results[chess.Move.from_uci("h1g1")] == ExactResult("draw", None)
    kept = results[chess.Move.from_uci("d2d8")]
    assert isinstance(kept, ExactResult) and kept.outcome == "win"
    assert board.fen() == ROOK_EN_PRISE


@pytest.mark.parametrize(
    ("board", "reason"),
    [
        (chess.Board("4k3/8/8/8/8/8/8/R3K3 w Q - 0 1"), "castling_rights"),
        (chess.variant.AtomicBoard("4k3/8/8/8/8/8/8/R3K3 w - - 0 1"), "not_standard"),
        (chess.Board("8/8/8/8/8/8/k7/K1R5 w - - 0 1"), "not_standard"),
        (chess.Board("4k3/8/8/8/8/8/2PPP3/R3K3 w - - 0 1"), "not_covered"),
    ],
)
def test_positions_without_an_exact_result(
    tables: EndgameTables, board: chess.Board, reason: str
) -> None:
    assert tables.probe(board) == NoExactResult(reason)  # type: ignore[arg-type]


@pytest.mark.parametrize("damage", ["changed byte", "truncated", "empty"])
def test_a_damaged_table_is_never_opened(tmp_path: Path, damage: str) -> None:
    copy_tables(tmp_path, "KRvK")
    table = tmp_path / "KRvK.rtbw"
    data = bytearray(table.read_bytes())
    if damage == "changed byte":
        data[len(data) // 2] ^= 0xFF
    elif damage == "truncated":
        del data[-100:]
    else:
        data.clear()
    table.write_bytes(bytes(data))

    assert not file_matches(table, load_manifest()["KRvK.rtbw"])
    tables = open_tables([tmp_path])
    assert tables.rejected == {"KRvK.rtbw"}
    assert tables.coverage == frozenset()
    assert tables.probe(chess.Board(ROOK_WIN)) == NoExactResult("unverified")


# Fixed scramblings of the pinned KRvK file that make python-chess raise
# IndexError (seeds 0 and 7) and RecursionError (seed 2).
@pytest.mark.parametrize("seed", [0, 2, 7])
def test_a_table_changed_after_it_verified_gives_no_result(tmp_path: Path, seed: int) -> None:
    copy_tables(tmp_path, "KRvK")
    tables = open_tables([tmp_path])
    assert tables.coverage == {"KRvK"}
    # python-chess maps a file on its first probe, after verification.
    table = tmp_path / "KRvK.rtbw"
    data = bytearray(table.read_bytes())
    scramble = random.Random(seed)
    for _ in range(50):
        data[scramble.randrange(len(data))] = scramble.randrange(256)
    table.write_bytes(bytes(data))
    assert tables.probe(chess.Board(ROOK_WIN)) == NoExactResult("unreadable")


def test_a_table_needing_a_missing_table_gives_no_result(tmp_path: Path) -> None:
    # A pawn ending leads, by promotion, to the queen, rook, bishop and knight endings.
    copy_tables(tmp_path, "KPvK", "KQvK")
    tables = open_tables([tmp_path])
    assert tables.coverage == {"KQvK"}
    assert tables.probe(chess.Board("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1")) == NoExactResult(
        "missing_table"
    )
    assert tables.probe(chess.Board("4k3/8/8/8/8/8/8/R3K3 w - - 0 1")) == NoExactResult(
        "not_covered"
    )


def test_files_the_manifest_does_not_name_are_ignored(tmp_path: Path) -> None:
    shutil.copy(BUNDLED_DIRECTORY / "KRvK.rtbw", tmp_path / "KQQQQvK.rtbw")
    tables = open_tables([tmp_path, tmp_path / "absent"])
    assert tables.rejected == {"KQQQQvK.rtbw"}
    assert tables.coverage == frozenset()


def test_the_process_tables_include_the_data_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SPOT64_DATA_DIR", raising=False)
    assert table_directories() == (BUNDLED_DIRECTORY,)
    monkeypatch.setenv("SPOT64_DATA_DIR", str(tmp_path))
    added = tmp_path / "tablebases"
    added.mkdir()
    # A damaged copy in the data directory never hides the bundled table.
    (added / "KRvK.rtbw").write_bytes(b"damaged")
    tables = reload_installed_tables()
    assert installed_tables() is tables
    assert table_directories() == (BUNDLED_DIRECTORY, added)
    assert tables.rejected == frozenset()
    probe = tables.probe(chess.Board(ROOK_WIN))
    assert isinstance(probe, ExactResult) and probe.outcome == "win"
    monkeypatch.delenv("SPOT64_DATA_DIR")
    reload_installed_tables()
