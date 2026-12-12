"""Replay recorded SF11 lines. Position and family IDs are archive provenance only."""

import csv
import json
import os
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

import chess
import pytest

from spot64.explanations.reviewed_activity import GROUPS, find
from tests.fixtures.reviewed_wording import recorded_wording

CASES = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures/reviewed_groups/activity.json").read_text(
        encoding="utf-8"
    )
)
POSITIVES = [case for case in CASES if case["expected"]]


def snapshots(root, pv, *, mirror=False):
    board = root.mirror() if mirror else root.copy()
    boards = [board.copy()]
    for uci in pv.split():
        move = chess.Move.from_uci(uci)
        if mirror:
            move = chess.Move(
                chess.square_mirror(move.from_square),
                chess.square_mirror(move.to_square),
                promotion=move.promotion,
            )
        assert move in board.legal_moves
        board.push(move)
        boards.append(board.copy())
    return boards


def test_archive_covers_each_group_with_a_hit_and_a_miss():
    assert GROUPS == {4, 5, 15, 16, 21, 33, 35, 43, 45, 49, 54}
    assert {case["group"] for case in POSITIVES} == GROUPS
    assert {case["group"] for case in CASES if not case["expected"]} == GROUPS


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c['group']}-{c['position_id']}")
def test_archived_line(case):
    boards = snapshots(chess.Board(case["fen"]), case["pv"])
    original = [(b.fen(), tuple(b.move_stack)) for b in boards]
    result = find(case["group"], boards, case["cp_white"])
    expected = case["expected"]
    assert recorded_wording(result) == (tuple(expected) if expected else None)
    assert [(b.fen(), tuple(b.move_stack)) for b in boards] == original
    if result:
        end = result.ply
        assert find(case["group"], boards[: end + 1], case["cp_white"]) == result
        assert find(case["group"], boards[:end], case["cp_white"]) != result
        assert find(case["group"], boards[: end + 1], -case["cp_white"]) is None
        assert find(case["group"], boards, 0) is None


@pytest.mark.parametrize("case", POSITIVES, ids=lambda c: f"{c['group']}-{c['position_id']}")
def test_same_evidence_for_opposite_colours(case):
    boards = snapshots(chess.Board(case["fen"]), case["pv"], mirror=True)
    result = find(case["group"], boards, -case["cp_white"])
    assert result is not None
    assert result.ply == case["expected"][0]
    wording = recorded_wording(result)
    assert wording is not None
    assert ("White" if case["cp_white"] < 0 else "Black") in " ".join(wording[1:])


@pytest.mark.parametrize("group", sorted(GROUPS))
def test_quiet_moves_supply_no_evidence(group):
    boards = snapshots(chess.Board(), "a2a3 a7a6 h2h3 h7h6")
    assert find(group, boards, 100) is None
    assert find(group, boards, -100) is None


def test_doubled_rooks_and_supported_pawn_without_a_passer():
    case = next(case for case in CASES if case["position_id"] == 34341)
    boards = snapshots(chess.Board(case["fen"]), case["pv"])
    before = boards[10].copy(stack=False)
    before.set_piece_at(chess.D4, chess.Piece(chess.PAWN, chess.WHITE))
    assert before.is_valid()
    line = snapshots(before, "f6e5")
    assert find(21, line, case["cp_white"]) is None


@pytest.mark.parametrize("group", [15, 35, 49])
def test_new_queen_square_must_give_new_access(group):
    root = chess.Board("7k/p6p/8/8/8/8/8/Q5K1 w - - 0 1")
    # The queen could already reach a7 from a1.
    assert find(group, snapshots(root, "a1a2 h7h6 a2a7"), 100) is None


def test_a_central_queen_capture_does_not_show_pressure_on_a_wing():
    case = next(case for case in CASES if case["position_id"] == 22704)
    boards = snapshots(chess.Board(case["fen"]), case["pv"])
    assert find(35, boards, case["cp_white"])
    assert find(15, boards, case["cp_white"]) is None


def test_king_cannot_guard_a_rook_on_a_controlled_square():
    root = chess.Board("2k5/8/5q2/8/8/3n4/R7/1Q4K1 w - - 0 1")
    boards = snapshots(root, "a2f2 f6d8")
    after = boards[1]
    for take in ("Qxf2+", "Nxf2"):
        position = after.copy()
        position.push_san(take)
        assert chess.Move(chess.G1, chess.F2) not in position.legal_moves
    assert find(45, boards, 100) is None


def test_king_can_guard_a_rook_if_it_can_take_back():
    root = chess.Board("2k5/8/5q2/8/8/8/R7/1Q4K1 w - - 0 1")
    boards = snapshots(root, "a2f2 f6d8")
    position = boards[1].copy()
    position.push_san("Qxf2+")
    assert chess.Move(chess.G1, chess.F2) in position.legal_moves
    result = find(45, boards, 100)
    assert result and "king on g1 guards f2" in result.consequence


def test_defender_must_be_able_to_answer_each_capture():
    root = chess.Board("2k5/8/2b2q2/8/4n3/8/R7/6BK w - - 0 1")
    boards = snapshots(root, "a2f2 f6d8")
    position = boards[1].copy()
    position.push_san("Qxf2")
    assert chess.Move(chess.G1, chess.F2) in position.legal_moves
    position = boards[1].copy()
    position.push_san("Nxf2+")
    assert position.checkers() == chess.SquareSet([chess.C6, chess.F2])
    assert chess.Move(chess.G1, chess.F2) not in position.legal_moves
    assert find(45, boards, 100) is None


def test_only_the_first_twelve_plies_can_supply_evidence():
    root = chess.Board("1n5k/1p5p/8/8/8/8/8/1N1Q2K1 w - - 0 1")
    setup = "b1a3 b8a6 a3b1 a6b8 " * 3
    boards = snapshots(root, setup + "d1f3 h7h6 f3b7")
    assert find(49, boards, 100) is None
    assert find(49, boards[12:], 100)
    assert find(25, boards[12:], 100) is None


def test_replay_full_activity_archive():
    directory = os.getenv("SPOT64_ACTIVITY_ARCHIVE")
    if not directory:
        pytest.skip("Set SPOT64_ACTIVITY_ARCHIVE to the classic-chess-annotated directory")
    root = Path(directory).resolve()
    assignments = root / (
        "factor-clusters-v1/signed-score-patterns/half-pawn/big-cluster/"
        "four-tests/explore-56/assignments.csv"
    )
    with (root / "coach-experiment-v1/game_split.csv").open(encoding="utf-8") as stream:
        family = {int(r["game_id"]): int(r["group"]) for r in csv.DictReader(stream)}
    fixtures = {case["position_id"]: case for case in CASES}
    positions, matches = Counter(), Counter()
    families, matched_families = defaultdict(set), defaultdict(set)
    with (
        closing(sqlite3.connect((root / "registry.sqlite").as_uri() + "?mode=ro", uri=True)) as db,
        assignments.open(encoding="utf-8") as stream,
    ):
        games = defaultdict(set)
        for game, position in db.execute(
            "SELECT game_id, before_id FROM notes UNION SELECT game_id, after_id FROM notes"
        ):
            games[position].add(game)
        for row in csv.DictReader(stream):
            group = int(row["component"])
            if group not in GROUPS:
                continue
            position = int(row["position_id"])
            source_families = {family[game] for game in games[position]}
            assert source_families
            fen, cp, pv = db.execute(
                "SELECT p.fen, e.cp_white, e.pv_uci FROM positions p "
                "JOIN engine e ON e.position_id = p.id WHERE p.id = ?",
                (position,),
            ).fetchone()
            assert fen == row["fen"]
            pv = " ".join(pv.split()[:12])
            result = find(group, snapshots(chess.Board(fen), pv), cp)
            positions[group] += 1
            families[group].update(source_families)
            if result:
                matches[group] += 1
                matched_families[group].update(source_families)
            if case := fixtures.pop(position, None):
                assert (group, fen, cp, pv) == (
                    case["group"],
                    case["fen"],
                    case["cp_white"],
                    case["pv"],
                )
                assert source_families == {case["game_family"]}
    assert not fixtures
    for group in sorted(GROUPS):
        assert 0 < matches[group] < positions[group]
        print(
            f"Group {group}: {matches[group]}/{positions[group]} positions, "
            f"{len(matched_families[group])}/{len(families[group])} game families"
        )
