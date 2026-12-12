"""Real group members and look-alikes for the board-checked structure readings."""

import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import TypedDict

import chess
import pytest

from spot64.explanations.reviewed_guards import guards
from spot64.explanations.reviewed_structure import GROUPS, find
from tests.fixtures import replay_reviewed_structure as archive
from tests.fixtures.reviewed_wording import recorded_wording


class Example(TypedDict):
    group: int
    position_id: int
    game_family: int
    game: str
    fen: str
    cp_white: int
    pv: str
    expected: list[int | str] | None


CASES: list[Example] = json.loads(
    (Path(__file__).parents[1] / "fixtures/reviewed_structure.json").read_text()
)


def snapshots(fen: str, pv: str) -> list[chess.Board]:
    board = chess.Board(fen)
    boards = [board.copy()]
    for uci in pv.split():
        move = board.parse_uci(uci)
        assert move in board.legal_moves
        board.push(move)
        boards.append(board.copy())
    return boards


def test_fixture_covers_each_assigned_group_with_distinct_games() -> None:
    assert GROUPS == {8, 10, 12, 17, 18, 19, 22, 23, 24, 26, 29, 31, 39, 46, 47, 48, 50, 55}
    for group in GROUPS:
        families = {
            supported: {
                row["game_family"]
                for row in CASES
                if row["group"] == group and bool(row["expected"]) == supported
            }
            for supported in (True, False)
        }
        assert families[True] and families[False]
        assert families[True].isdisjoint(families[False])


@pytest.mark.parametrize("case", CASES, ids=[f"{r['group']}-{r['position_id']}" for r in CASES])
def test_archived_stockfish_line(case: Example) -> None:
    boards = snapshots(case["fen"], case["pv"])
    original = [(b.fen(), tuple(b.move_stack)) for b in boards]
    group, cp = case["group"], case["cp_white"]
    result = find(group, boards, cp)
    wording = recorded_wording(result)
    expected = case["expected"]
    assert wording == (tuple(expected) if expected else None)
    if wording:
        last, observation, consequence = wording
        assert 1 <= last <= 12
        assert observation.endswith(".") and consequence.endswith(".")
        assert find(group, boards[: last + 1], cp) == result
        assert find(group, boards[:last], cp) != result
    assert [(b.fen(), tuple(b.move_stack)) for b in boards] == original


def test_quiet_moves_and_unassigned_group_have_no_lead() -> None:
    quiet = snapshots(chess.STARTING_FEN, "g1f3 g8f6")
    for group in GROUPS:
        assert find(group, quiet, 80) is None
    real = next(row for row in CASES if row["group"] == 47 and row["expected"])
    boards = snapshots(real["fen"], real["pv"])
    assert find(25, boards, real["cp_white"]) is None
    assert find(47, boards, 49) is None
    assert find(47, boards, -real["cp_white"]) is None


@pytest.mark.parametrize("side", chess.COLORS)
def test_castling_rooks_must_be_able_to_take_back_for_each_other(side: chess.Color) -> None:
    board = chess.Board("2r1kq2/8/8/8/2b5/8/7Q/R3KR2 w Q - 0 1")
    if side == chess.WHITE:
        line, recapture = "e1c1 c4f1", "d1f1"
    else:
        board = board.mirror()
        line, recapture = "e8c8 c5f8", "d8f8"
    boards = snapshots(board.fen(), line)
    assert boards[-1].is_check()
    assert not boards[-1].is_legal(chess.Move.from_uci(recapture))
    for length in (2, 3):
        assert find(31, boards[:length], 100 if side else -100) is None


def test_same_blockade_for_either_colour_only_on_a_passed_pawn() -> None:
    fen = "7k/8/6B1/8/3p4/8/8/K7 w - - 0 1"
    white = snapshots(fen, "g6d3")
    black = snapshots(chess.Board(fen).mirror().fen(), "g3d6")
    assert recorded_wording(find(8, white, 50)) == (
        1,
        "With 1. Bd3, White’s bishop steps in front of Black’s passed pawn on d4.",
        "The pawn cannot move straight to d3 while the bishop stands there.",
    )
    assert recorded_wording(find(8, black, -50)) == (
        1,
        "With 1...Bd6, Black’s bishop steps in front of White’s passed pawn on d5.",
        "The pawn cannot move straight to d6 while the bishop stands there.",
    )
    assert find(8, white, -50) is None
    neighbour = snapshots("7k/8/6B1/8/3p4/2P5/8/K7 w - - 0 1", "g6d3")
    assert find(8, neighbour, 50) is None


def test_only_the_first_twelve_plies_are_displayed() -> None:
    boards = snapshots(
        "7k/8/6B1/8/3p4/8/8/K7 w - - 0 1",
        "a1a2 h8g8 a2a1 g8h8 " * 3 + "g6d3",
    )
    assert find(8, boards, 100) is None
    assert find(8, boards[1:], 100) is not None


@pytest.mark.parametrize("group", [8, 26, 50])
def test_blockaded_pawn_advances_by_capturing(group: int) -> None:
    boards = snapshots("7k/8/6B1/8/3p4/2N5/8/K7 w - - 0 1", "g6d3 d4c3")
    assert recorded_wording(find(group, boards, 100)) == (
        2,
        "With 1. Bd3, White’s bishop steps in front of Black’s passed pawn on d4.",
        "The bishop blocks the straight push to d3, but the pawn advances "
        "by capturing on c3 with 1...dxc3.",
    )
    assert recorded_wording(find(group, boards[:2], 100)) == (
        1,
        "With 1. Bd3, White’s bishop steps in front of Black’s passed pawn on d4.",
        "The pawn cannot move straight to d3 while the bishop stands there.",
    )


def test_king_blocks_only_the_push_in_archive_position_29246() -> None:
    # A group 53 look-alike for the group 26 king blockade.
    boards = snapshots(
        "b1k4r/p7/P5pp/1Bp2p2/3b2q1/2Q2PB1/1PP3KP/4R3 w - - 4 28",
        "c3d3 f5f4 e1e7 c8b8 b5c4 a8f3 d3f3 g4f3 g2f3 f4g3",
    )
    assert recorded_wording(find(26, boards, 123)) == (
        10,
        "With 32. Kxf3, White’s king steps in front of Black’s passed pawn on f4.",
        "The king blocks the straight push to f3, but the pawn advances "
        "by capturing on g3 with 32...fxg3.",
    )


def test_seventh_rank_capture_with_queens_is_not_a_rook_ending() -> None:
    case = next(r for r in CASES if r["group"] == 12 and r["expected"])
    boards = snapshots(case["fen"], case["pv"])[:6]
    assert boards[-1].queens
    assert find(12, boards, case["cp_white"]) is not None
    assert find(22, boards, case["cp_white"]) is None


@pytest.mark.parametrize("group", [19, 24])
@pytest.mark.parametrize("side", [chess.WHITE, chess.BLACK], ids=["white", "black"])
@pytest.mark.parametrize("can_recapture", [False, True], ids=["discovered-check", "bishop-check"])
def test_passed_pawn_support_after_a_checking_capture(
    group: int, side: chess.Color, can_recapture: bool
) -> None:
    # On h1 the king is checked by the h8-rook. On c5 only the bishop checks it.
    fen = (
        "k6r/8/8/2KP4/8/8/7b/3R4 w - - 0 1"
        if can_recapture
        else "k6r/8/8/3P4/8/8/7b/3R3K w - - 0 1"
    )
    if side == chess.WHITE:
        boards = snapshots(fen, "d5d6 h2d6")
        rook, dest, checking_rook = "d1", "d6", "h8"
        player, opponent, push, capture = "White", "Black", "1. d6", "1...Bxd6+"
    else:
        boards = snapshots(chess.Board(fen).mirror().fen(), "d4d3 h7d3")
        rook, dest, checking_rook = "d8", "d3", "h1"
        player, opponent, push, capture = "Black", "White", "1...d3", "2. Bxd3+"
    recapture = chess.Move.from_uci(rook + dest)
    checker = dest if can_recapture else checking_rook
    assert boards[-1].checkers() == chess.SquareSet([chess.parse_square(checker)])
    assert boards[-1].is_pseudo_legal(recapture)
    assert boards[-1].is_legal(recapture) == can_recapture

    result = recorded_wording(find(group, boards, 100 if side else -100))
    advance = f"With {push}, {player} advances a passed pawn to {dest}"
    if can_recapture:
        assert result == (
            2,
            f"{advance} under the protection of the rook on {rook}.",
            f"{opponent} stops that pawn with {capture}, using the bishop "
            f"from {'h2' if side else 'h7'} to take it.",
        )
    else:
        assert result == (
            2,
            f"{advance}.",
            f"{opponent} takes it with {capture}, and the rook on {rook} "
            f"cannot take back without leaving {player}’s king in check.",
        )


@pytest.mark.parametrize("group", [19, 24])
def test_undisplayed_checking_capture_defeats_the_rooks_protection(group: int) -> None:
    boards = snapshots("2k4r/8/8/3P4/8/8/7b/3R3K w - - 0 1", "d5d6 c8d7")
    alternative = boards[1].copy()
    alternative.push_san("Bxd6+")
    assert not alternative.is_legal(chess.Move(chess.D1, chess.D6))
    assert recorded_wording(find(group, boards, -89)) == (
        2,
        "After 1. d6, White’s passed pawn is on d6, with the rook on d1 behind it.",
        "1...Kd7 puts Black’s king on d7, blocking the pawn’s straight push.",
    )


@pytest.mark.parametrize("group", [18, 23, 46])
def test_truncated_line_cannot_name_a_defeated_guard(group: int) -> None:
    boards = snapshots("2k4r/8/8/3P4/8/8/7b/3R3K w - - 0 1", "d5d6")
    result = find(group, boards, 100)
    assert result and result.consequence == (
        "The square in front, d7, is empty and just one rank short of promotion."
    )


@pytest.mark.parametrize("rook", [False, True])
def test_named_guard_can_answer_both_captures_even_if_only_one_is_displayed(rook: bool) -> None:
    # Moving the f5-knight pins the c5-pawn along the fifth rank.
    fen = "2k5/4b3/8/K1PP1n1r/8/8/8/" + ("3R4" if rook else "8") + " w - - 0 1"
    boards = snapshots(fen, "d5d6 e7d6")
    after_push = boards[1]
    assert {after_push.san(m) for m in after_push.generate_legal_captures(to_mask=chess.BB_D6)} == {
        "Bxd6",
        "Nxd6",
    }
    assert boards[2].is_legal(chess.Move(chess.C5, chess.D6))
    other = after_push.copy()
    other.push_san("Nxd6")
    assert not other.is_legal(chess.Move(chess.C5, chess.D6))
    assert other.is_legal(chess.Move(chess.D1, chess.D6)) == rook
    result = find(19, boards, 100)
    assert result and result.observation == (
        "With 1. d6, White advances a passed pawn to d6 under the protection of the rook on d1."
        if rook
        else "After 1. d6, White’s passed pawn is on d6, with the pawn on c5 diagonally behind it."
    )


def test_guard_must_take_back_on_the_en_passant_landing_square() -> None:
    board = snapshots("7k/6b1/8/8/4p3/2P5/3P4/K2R4 w - - 0 1", "d2d4")[1]
    ordinary = board.copy()
    ordinary.push_san("Bxd4")
    ep = board.copy()
    ep.push_san("exd3")
    assert ordinary.is_legal(chess.Move(chess.C3, chess.D4))
    assert not ep.is_legal(chess.Move(chess.C3, chess.D3))
    assert not guards(board, chess.C3, chess.D4)
    assert ordinary.is_legal(chess.Move(chess.D1, chess.D4))
    assert ep.is_legal(chess.Move(chess.D1, chess.D3))
    assert guards(board, chess.D1, chess.D4)


@pytest.mark.parametrize("group", [19, 22, 24])
def test_pinned_rook_behind_a_pawn_with_no_legal_captures(group: int) -> None:
    boards = snapshots("k7/8/8/3P4/8/8/8/K2R3r w - - 0 1", "d5d6")
    assert not list(boards[1].generate_legal_captures(to_mask=chess.BB_D6))
    assert boards[1].is_pinned(chess.WHITE, chess.D1)
    result = find(group, boards, 100)
    assert result and result.observation == (
        "After 1. d6, White’s passed pawn is on d6, with the rook on d1 behind it."
    )


@pytest.mark.parametrize("changed", [archive.ASSIGNMENTS, archive.SPLIT, archive.PACKET])
def test_replay_rejects_changed_csv_or_packet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, changed: str
) -> None:
    # Position 144 has no fixture. Moving it out of group 23 used to lose one miss.
    for name, original, edited in [
        (archive.ASSIGNMENTS, "position_id,component\n144,23\n", "position_id,component\n144,27\n"),
        (archive.SPLIT, "game_id,group\n1,2\n", "game_id,group\n1,3\n"),
        (
            archive.PACKET,
            "Book annotation</b> · Position 144",
            "Book annotation</b> · Position 145",
        ),
    ]:
        monkeypatch.setitem(
            archive.INPUT_SHA256, name, hashlib.sha256(original.encode()).hexdigest()
        )
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((edited if name == changed else original).encode())
    with pytest.raises(ValueError, match=f"{Path(changed).name}: expected SHA-256"):
        archive.replay(tmp_path)


def test_replay_rejects_a_committed_registry_change_still_in_wal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (archive.ASSIGNMENTS, archive.SPLIT, archive.PACKET):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"")
        monkeypatch.setitem(archive.INPUT_SHA256, name, hashlib.sha256(b"").hexdigest())
    path = tmp_path / archive.REGISTRY
    with closing(sqlite3.connect(path)) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("CREATE TABLE engine_settings(config TEXT)")
        writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        original_file = path.read_bytes()
        monkeypatch.setitem(
            archive.INPUT_SHA256, archive.REGISTRY, hashlib.sha256(writer.serialize()).hexdigest()
        )
        writer.execute("INSERT INTO engine_settings VALUES ('{}')")
        writer.commit()
        assert path.read_bytes() == original_file
        with pytest.raises(ValueError, match="registry.sqlite: expected SHA-256"):
            archive.replay(tmp_path)
