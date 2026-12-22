"""The seventy-five-move rule on an online answer, without the review route's local tables."""

from __future__ import annotations

import chess
import httpx
import pytest

from spot64.providers.engine.tablebase import ExactResult, NoExactResult, Probe
from spot64.providers.engine.tablebase_remote import lookup_online

QUEEN_AND_ROOK = "k7/8/8/8/8/8/8/KQ5r w - -"
TWO_ROOKS = "7k/R7/8/8/8/8/8/KR6 w - -"
MATED = "1R5k/R7/8/8/8/8/8/K7 b - -"
NEAR = NoExactResult("near_seventy_five_move_limit")


def look_up(fen: str, body: dict[str, object]) -> tuple[Probe, int]:
    """The result, and how many requests it took."""
    sent = []

    def service(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json=body)

    with httpx.Client(transport=httpx.MockTransport(service)) as client:
        return lookup_online(chess.Board(fen), client), len(sent)


@pytest.mark.parametrize(
    ("fen", "body", "result"),
    [
        (f"{TWO_ROOKS} 150 120", {"category": "maybe-win", "dtz": 1}, ExactResult("draw", None)),
        (f"{QUEEN_AND_ROOK} 163 120", {"category": "win", "dtz": 1}, ExactResult("draw", None)),
        # The mate came on the 150th ply, so it stands; a ply later the game was over.
        (f"{MATED} 150 120", {"category": "loss", "dtz": 0}, ExactResult("loss", 0)),
        (f"{MATED} 151 120", {"category": "loss", "dtz": 0}, ExactResult("draw", None)),
    ],
)
def test_a_finished_game_is_answered_without_the_service(
    fen: str, body: dict[str, object], result: Probe
) -> None:
    assert look_up(fen, body) == (result, 0)


@pytest.mark.parametrize(("precise", "plies"), [(None, 20), (20, 20), (21, 21)])
def test_the_reported_distance_is_the_one_the_limit_used(precise: int | None, plies: int) -> None:
    body: dict[str, object] = {"category": "win", "dtz": 20, "precise_dtz": precise}
    assert look_up(f"{QUEEN_AND_ROOK} 0 1", body) == (ExactResult("win", plies), 1)


@pytest.mark.parametrize(
    ("fen", "moves", "result"),
    [
        # Rb8 is mate, whether or not the service lists it.
        (TWO_ROOKS, [{"uci": "b1b8", "category": "loss"}], ExactResult("win", 1)),
        (TWO_ROOKS, None, ExactResult("win", 1)),
        (QUEEN_AND_ROOK, [{"uci": "b1h1", "category": "loss"}], ExactResult("win", 1)),
        (QUEEN_AND_ROOK, [{"uci": "b1h1", "category": "syzygy-loss"}], ExactResult("win", 1)),
        # The capture does not win outright, or the winning move is neither capture nor pawn move.
        (QUEEN_AND_ROOK, [{"uci": "b1h1", "category": "blessed-loss"}], NEAR),
        (QUEEN_AND_ROOK, [{"uci": "b1b7", "category": "loss"}], NEAR),
        # Moves the service did not send, or sent in another shape, prove nothing.
        (QUEEN_AND_ROOK, None, NEAR),
        (QUEEN_AND_ROOK, ["b1h1", {"uci": ["b1h1"], "category": "loss"}], NEAR),
        (QUEEN_AND_ROOK, {"b1h1": "loss"}, NEAR),
    ],
)
def test_a_win_on_the_150th_ply_is_read_from_the_moves(
    fen: str, moves: object, result: Probe
) -> None:
    # A rounded distance of 1 may be 2, one ply too late.
    body: dict[str, object] = {"category": "cursed-win", "dtz": 1, "moves": moves}
    assert look_up(f"{fen} 149 120", body) == (result, 1)
