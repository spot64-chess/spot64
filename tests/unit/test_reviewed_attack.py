"""Replay archived depth-12 SF11 lines. Only the optional census needs the dataset."""

import csv
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
from collections import Counter, defaultdict
from contextlib import closing
from io import StringIO
from pathlib import Path

import chess
import pytest

from benchmarks.factor_calibration.record_positions import config_sha256
from spot64.explanations.reviewed_attack import GROUPS, find
from tests.fixtures.reviewed_wording import recorded_wording

FIXTURES = Path(__file__).parents[1] / "fixtures"
CASES = json.loads((FIXTURES / "reviewed_attack.json").read_text())
CENSUS = json.loads((FIXTURES / "reviewed_attack_census.json").read_text())
POSITIVES = [case for case in CASES if case["expected"]]
GROUP_IDS = {2, 6, 7, 9, 20, 32, 37, 38, 40, 44, 51, 52}


def snapshots(root, moves):
    boards = [root]
    for uci in moves:
        board = boards[-1].copy()
        board.push(board.parse_uci(uci))
        boards.append(board)
    return boards


def test_each_group_has_a_real_line_and_a_real_miss():
    assert GROUPS == GROUP_IDS
    assert {case["group"] for case in POSITIVES} == GROUP_IDS
    assert {case["group"] for case in CASES if not case["expected"]} == GROUP_IDS


@pytest.mark.parametrize("case", CASES, ids=[str(c["position"]) for c in CASES])
def test_archive_line(case):
    boards = snapshots(chess.Board(case["fen"]), case["pv"].split())
    state = [(board.fen(), list(board.move_stack)) for board in boards]
    expected = case["expected"]
    wording = recorded_wording(find(case["group"], boards, case["cp_white"]))
    assert wording == (tuple(expected) if expected else None)
    assert [(board.fen(), board.move_stack) for board in boards] == state


@pytest.mark.parametrize("case", POSITIVES, ids=[str(c["position"]) for c in POSITIVES])
def test_requires_the_evidence_and_the_right_side(case):
    ply = case["expected"][0]
    boards = snapshots(chess.Board(case["fen"]), case["pv"].split()[:ply])
    group, cp = case["group"], case["cp_white"]
    earlier = find(group, boards[:-1], cp)
    if case["position"] == 14001:
        assert earlier is not None and earlier.ply == ply - 1
    else:
        assert earlier is None
    assert find(group, boards, -cp) is None
    assert find(group, boards, 0) is None

    # Swap the colours, including the scores, castling rights and every displayed move.
    mirror = chess.square_mirror
    moves = [
        chess.Move(mirror(m.from_square), mirror(m.to_square), m.promotion).uci()
        for m in boards[-1].move_stack
    ]
    result = find(group, snapshots(boards[0].mirror(), moves), -cp)
    assert result is not None and result.ply == ply


def test_ordinary_opening_and_other_groups():
    quiet = snapshots(chess.Board(), "g1f3 g8f6 b1c3 b8c6".split())
    for group in GROUPS:
        assert find(group, quiet, 75) is None
        assert find(group, [], 75) is None
    case = POSITIVES[0]
    assert (
        find(25, snapshots(chess.Board(case["fen"]), case["pv"].split()), case["cp_white"]) is None
    )


def test_a_pinned_rook_cannot_chase_the_queen():
    board = chess.Board("4r1k1/8/8/1q6/8/1P6/4R3/4K3 b - - 0 1")
    moves = "b5b3 e2e3 b3a4".split()
    assert find(2, snapshots(board, moves), 100) is None
    board.remove_piece_at(chess.E8)
    assert find(2, snapshots(board, moves), 100) is not None


def test_queen_answers_the_rook_with_a_check_and_a_fork():
    root = chess.Board("k7/6R1/8/1q5Q/8/8/1P4PP/5RK1 b - - 0 1")
    boards = snapshots(root, "b5b2 f1b1 b2d4".split())
    check = boards[-1]
    assert check.is_check()
    assert {check.san(move) for move in check.legal_moves} == {"Kf1", "Kh1"}
    for move in check.legal_moves:
        reply = check.copy()
        reply.push(move)
        assert reply.piece_at(chess.G7) == chess.Piece(chess.ROOK, chess.WHITE)
        assert reply.parse_san("Qxg7") == chess.Move(chess.D4, chess.G7)
    assert find(2, boards, 100) is None


def test_king_walks_to_the_centre_before_the_check():
    root = chess.Board("8/8/7k/8/8/8/5PPP/R5K1 b - - 0 1")
    boards = snapshots(root, "h6g6 a1b1 g6f6 b1b2 f6e6 b2e2".split())
    assert recorded_wording(find(20, boards, 100)) == (
        6,
        "White’s king on g1 has pawns on f2 and g2 in front of it.",
        "The other king is on e6, where White’s rook checks it from e2 with Re2+.",
    )


def test_bird_boden_only_describes_the_knight_trade_after_the_recapture():
    case = next(c for c in POSITIVES if c["position"] == 14001)
    boards = snapshots(chess.Board(case["fen"]), case["pv"].split())
    capture = find(38, boards[:5], case["cp_white"])
    assert capture is not None and capture.ply == 4
    assert capture.consequence == "When the queen moves to f2, the knight takes the rook with Nxf1."
    trade = find(38, boards[:6], case["cp_white"])
    assert trade is not None and trade.ply == 5
    assert trade.consequence.endswith("White’s king takes the knight back with Kxf1.")
    # Put the same capture at ply 12. The recapture is outside the displayed line.
    waiting = "b3d4 e4f6 d4b3 f6e4".split() * 2
    later = snapshots(boards[0], waiting + case["pv"].split())
    assert recorded_wording(find(38, later, case["cp_white"])) == (
        12,
        capture.observation,
        capture.consequence,
    )


@pytest.mark.parametrize(
    ("group", "position", "prefix", "alternative"),
    [(2, 6779, 3, "f6f5"), (6, 40074, 6, "g7f6"), (40, 35331, 1, "f2e1")],
)
def test_archived_attack_can_be_answered_another_way(group, position, prefix, alternative):
    case = next(c for c in POSITIVES if c["position"] == position)
    moves = [*case["pv"].split()[:prefix], alternative]
    assert find(group, snapshots(chess.Board(case["fen"]), moves), case["cp_white"]) is None


def test_pawn_clearance_requires_the_path_to_stay_open():
    board = chess.Board("4k3/p7/2n4r/8/8/8/3P4/1NB3K1 w - - 0 1")
    assert find(44, snapshots(board, "d2d4 a7a6 c1h6".split()), 100) is not None
    blocked_again = "d2d4 c6e5 b1d2 a7a6 d2b1 a6a5 c1h6".split()
    assert find(44, snapshots(board, blocked_again), 100) is None


def test_ply_thirteen_is_outside_the_display():
    # Back up one real move before the Judd–Burn fixture. The g7 capture is now ply 13.
    case = next(c for c in POSITIVES if c["position"] == 40074)
    board = chess.Board("r1bq1rk1/ppp1nppp/1n1p4/4p1B1/4P2N/1BPP4/P1P2PPP/1R1Q1RK1 w - - 7 12")
    boards = snapshots(board, ["h4f5", *case["pv"].split()])
    assert boards[1].fen() == case["fen"]
    assert find(6, boards, case["cp_white"]) is None
    assert recorded_wording(find(6, boards[1:], case["cp_white"])) == tuple(case["expected"])


@pytest.fixture
def archive_root():
    if not (root := os.getenv("SPOT64_ATTACK_ARCHIVE")):
        pytest.skip("requires the original archive")
    return Path(root)


def verify_input(name, data):
    digest = hashlib.sha256(data).hexdigest()
    assert digest == CENSUS["inputs_sha256"][name], f"{name} SHA-256 differs: {digest}"


def archived_csv(root, name):
    data = (root / name).read_bytes()
    verify_input(name, data)
    return csv.DictReader(StringIO(data.decode("utf-8")))


def verify_registry(db):
    # Pin the snapshot the queries will read, including committed pages in the WAL.
    db.execute("BEGIN")
    settings = [json.loads(row[0]) for row in db.execute("select config from engine_settings")]
    verify_input("registry.sqlite", db.serialize())
    assert settings == [CENSUS["engine"]]


def test_census_rejects_changed_nonfixture_pv(archive_root, tmp_path):
    path = tmp_path / "registry.sqlite"
    shutil.copyfile(archive_root / path.name, path)
    uri = path.as_uri() + "?mode=ro"
    with closing(sqlite3.connect(path)) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        with closing(sqlite3.connect(uri, uri=True)) as reader:
            verify_registry(reader)
        assert (
            writer.execute("update engine set pv_uci='a6b5' where position_id=2061").rowcount == 1
        )
        writer.commit()
        with (
            closing(sqlite3.connect(uri, uri=True)) as reader,
            pytest.raises(AssertionError, match=r"registry\.sqlite SHA-256 differs"),
        ):
            verify_registry(reader)


def test_archive_census(archive_root):
    """SPOT64_ATTACK_ARCHIVE=<dataset root> pytest -s -k archive_census prints the counts."""
    assignments = archived_csv(
        archive_root,
        (
            "factor-clusters-v1/signed-score-patterns/half-pawn/big-cluster/"
            "four-tests/explore-56/assignments.csv"
        ),
    )
    families = {
        int(r["game_id"]): int(r["group"])
        for r in archived_csv(archive_root, "coach-experiment-v1/game_split.csv")
    }
    fixtures = {case["position"]: case for case in CASES}
    totals = Counter()
    all_families = defaultdict(set)
    hit_families = defaultdict(set)
    games = defaultdict(set)
    positives = defaultdict(list)
    uri = (archive_root / "registry.sqlite").resolve().as_uri() + "?mode=ro"
    display_plies = 12
    with closing(sqlite3.connect(uri, uri=True)) as db:
        verify_registry(db)
        for game, position in db.execute(
            "select game_id,before_id from notes union select game_id,after_id from notes"
        ):
            games[position].add(game)
        for row in assignments:
            group = int(row["component"])
            if group not in GROUPS:
                continue
            position = int(row["position_id"])
            depth, cp, pv, fen = db.execute(
                "select depth,cp_white,pv_uci,fen from engine join positions "
                "on positions.id=engine.position_id where position_id=?",
                (position,),
            ).fetchone()
            assert depth == CENSUS["engine"]["depth"] and fen == row["fen"] and games[position]
            position_families = {families[game] for game in games[position]}
            moves = pv.split()[:display_plies]
            result = find(group, snapshots(chess.Board(fen), moves), cp)
            totals[group] += 1
            all_families[group].update(position_families)
            if result:
                positives[group].append(position)
                hit_families[group].update(position_families)
            if case := fixtures.pop(position, None):
                assert (group, cp, moves, fen, sorted(position_families)) == (
                    case["group"],
                    case["cp_white"],
                    case["pv"].split(),
                    case["fen"],
                    case["families"],
                )
    assert not fixtures
    assert {str(g): sorted(ids) for g, ids in positives.items()} == CENSUS["positive_positions"]
    config = {
        "inputs_sha256": CENSUS["inputs_sha256"],
        "engine": CENSUS["engine"],
        "network_sha256": None,  # SF11 uses classical evaluation.
        "python_chess": chess.__version__,
        "groups": sorted(GROUPS),
        "display_plies": display_plies,
        "score": "cp_white",
    }
    digest = config_sha256(config)
    assert digest == CENSUS["config_sha256"]
    repo = Path(__file__).resolve().parents[2]
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
    dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=repo))
    print(
        json.dumps(dict(commit=commit, dirty=dirty, config_sha256=digest, **config), sort_keys=True)
    )
    for group in sorted(GROUPS):
        assert 0 < len(positives[group]) < totals[group]
        print(
            f"Group {group}: {len(positives[group])}/{totals[group]} positions, "
            f"{len(hit_families[group])}/{len(all_families[group])} game families"
        )
    assert totals.total() == 1606
    assert len(set.union(*hit_families.values())) == 40
    assert len(set.union(*all_families.values())) == 991
