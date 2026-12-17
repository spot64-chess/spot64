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
    EndgameTables,
    ExactResult,
    NoExactResult,
    apply_halfmove_clock,
    file_matches,
    installed_tables,
    load_manifest,
    open_tables,
    reload_installed_tables,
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


@pytest.mark.parametrize("clock", [0, 98, 99, 100])
def test_mate_ends_the_game_before_any_draw_claim(tables: EndgameTables, clock: int) -> None:
    # White mates with Qh8; nothing the clock says lets Black claim a draw first.
    board = at_clock("k7/8/1K6/8/8/8/7Q/8 w - - 0 1", clock)
    assert tables.probe(board) == ExactResult("win", 1)
    mate = chess.Move.from_uci("h2h8")
    assert tables.probe_moves(board)[mate] == ExactResult("win", 0)
    board.push(mate)
    assert board.is_checkmate()
    assert tables.probe(board) == ExactResult("loss", 0)


def test_the_tables_own_fifty_move_results_and_zero_clock() -> None:
    assert apply_halfmove_clock(1, 120, 0) == ExactResult("win_but_claimable_draw", 120)
    assert apply_halfmove_clock(-1, -105, 0) == ExactResult("loss_but_claimable_draw", 105)
    # With no plies used, the tables' rounding never changes the outcome.
    assert apply_halfmove_clock(2, 100, 0) == ExactResult("win", 100)
    assert apply_halfmove_clock(-2, -100, 0) == ExactResult("loss", 100)
    assert apply_halfmove_clock(0, 0, 60) == ExactResult("draw", None)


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
