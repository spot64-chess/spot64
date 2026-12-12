"""Archived Stockfish 11 depth-12 lines, one positive and one miss per component.

Position IDs join assignments.csv to registry.sqlite's engine and positions tables.
The family is the group in coach-experiment-v1/game_split.csv for the named game.
Only the first twelve plies can contribute to the coaching lead.
"""

import json
from pathlib import Path

import chess
import pytest

from spot64.explanations.reviewed_defence import GROUPS, find
from tests.fixtures.reviewed_wording import recorded_wording

CASES = json.loads((Path(__file__).parents[1] / "fixtures" / "reviewed_defence.json").read_text())
HITS = {row["group"]: row for row in CASES if row["expected"]}


def snapshots(root, moves):
    board = root.copy()
    boards = [board.copy()]
    for uci in moves:
        board.push(board.parse_uci(uci))
        boards.append(board.copy())
    return boards


def replay(row):
    return snapshots(chess.Board(row["fen"]), row["pv_uci"].split())


def test_each_assigned_group_has_a_real_hit_and_miss():
    assert GROUPS == HITS.keys() == {0, 1, 3, 11, 13, 14, 27, 28, 30, 34, 36, 41, 42, 53}
    assert GROUPS == {row["group"] for row in CASES if row["expected"] is None}


@pytest.mark.parametrize(
    "row", CASES, ids=[f"{r['group']}-position-{r['position_id']}" for r in CASES]
)
def test_archived_line(row):
    boards = replay(row)
    original = [(b.fen(), b.move_stack.copy()) for b in boards]
    result = find(row["group"], boards, row["cp_white"])
    expected = row["expected"]
    assert recorded_wording(result) == (tuple(expected) if expected else None)
    if result:
        ply = result.ply
        assert find(row["group"], boards[: ply + 1], row["cp_white"]) == result
        assert find(row["group"], boards[:ply], row["cp_white"]) != result
    assert [(b.fen(), b.move_stack) for b in boards] == original


@pytest.mark.parametrize("group", sorted(HITS))
def test_colour_reversal_and_score_direction(group):
    row = HITS[group]
    boards = replay(row)
    ply = row["expected"][0]
    # Rebuild the stacks as well as the pieces and the rights to castle.
    reflected = [
        chess.Move(
            chess.square_mirror(m.from_square), chess.square_mirror(m.to_square), m.promotion
        ).uci()
        for m in boards[ply].move_stack
    ]
    result = find(group, snapshots(boards[0].mirror(), reflected), -row["cp_white"])
    assert result is not None and result.ply == ply
    if group != 3:  # The worse side can also trade to relieve pressure in group 3.
        assert find(group, boards[: ply + 1], -row["cp_white"]) is None
    else:
        assert recorded_wording(find(group, boards[: ply + 1], -row["cp_white"])) == tuple(
            row["expected"]
        )


@pytest.mark.parametrize("group", sorted(HITS))
def test_quiet_opening_and_unassessed_line(group):
    assert find(group, snapshots(chess.Board(), ["e2e4", "e7e5"]), 75) is None
    assert find(group, replay(HITS[group]), 0) is None


@pytest.mark.parametrize(
    ("group", "plies", "different_reply"),
    [
        (11, 7, "Qxf2+"),  # The queen captures the defender with check.
        (36, 5, "Bb3"),  # The checking bishop leaves before the pawn can take it.
        (41, 7, "Qxe5"),  # The queen takes the very rook whose safety is in question.
        (42, 7, "Kh1"),  # The blocking pawn left, but White never uses the freed square.
    ],
)
def test_the_shown_reply_has_to_settle_the_threat(group, plies, different_reply):
    row = HITS[group]
    boards = replay(row)[: plies + 1]
    reply = boards[-1].copy()
    reply.push_san(different_reply)
    assert find(group, [*boards, reply], row["cp_white"]) is None


@pytest.mark.parametrize(("symbol", "name"), [("r", "rook"), ("q", "queen")])
def test_promoting_to_block_check_names_the_piece_that_takes_the_checker(symbol, name):
    root = chess.Board("r6K/BP6/6k1/8/8/8/4R3/8 w - - 0 1")
    assert root.is_valid() and root.checkers() == chess.SquareSet([chess.A8])
    boards = snapshots(root, [f"b7b8{symbol}", "g6h5", "b8a8"])
    promoted = chess.Piece.from_symbol(symbol.upper())
    assert boards[1].piece_at(chess.B8) == boards[3].piece_at(chess.A8) == promoted
    assert find(36, boards[:3], 80) is None
    assert recorded_wording(find(36, boards, 80)) == (
        3,
        f"White blocks the rook’s check with b8={symbol.upper()}, promoting the pawn "
        f"from b7 to a {name} on b8.",
        f"From there the {name} also attacks the checking rook and takes it on a8 "
        f"with {symbol.upper()}xa8.",
    )


@pytest.mark.parametrize(("group", "square"), [(27, chess.C3), (53, chess.E7)])
def test_similar_exchange_without_the_material_edge_or_boxed_bishop(group, square):
    row = HITS[group]
    root = chess.Board(row["fen"])
    root.remove_piece_at(square)
    boards = snapshots(root, row["pv_uci"].split()[: row["expected"][0]])
    assert find(group, boards, row["cp_white"]) is None


def test_beyond_the_display_limit_and_outside_the_lane():
    row = HITS[28]  # The rook drives the queen away on plies 11 and 12.
    # A reversible four-ply shuffle returns to the archived root.
    root = chess.Board(row["fen"])
    moves = ["g1h1", "g8h8", "h1g1", "h8g8", *row["pv_uci"].split()]
    assert find(28, snapshots(root, moves), row["cp_white"]) is None
    assert find(25, replay(row), row["cp_white"]) is None
