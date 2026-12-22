"""Exact results of six- and seven-piece positions from a public table service.

A lookup sends one position off the player's machine, so it is made only for a
request the player made by pressing a button; nothing calls this ahead of time,
stores the answer or retries on its own. The service applies the position's
halfmove clock to the fifty-move rule, as the local tables do; the
seventy-five-move rule is applied here, from the service's distance and moves.
"""

from __future__ import annotations

import json

import chess
import httpx

from spot64.providers.engine.tablebase import (
    ExactOutcome,
    ExactResult,
    NoExactResult,
    Probe,
    seventy_five_move_draw,
    seventy_five_move_limit,
)

ONLINE_TABLES_URL = "https://tablebase.lichess.ovh/standard"
ONLINE_MAX_PIECES = 7
ONLINE_TIMEOUT_SECONDS = 10.0
# An answer for one position, with its moves, is a few kilobytes.
ONLINE_MAX_BODY_BYTES = 256 * 1024

# The service's categories, for the side to move. "maybe-" categories depend on
# a ply the tables round away; "unknown" means the position is not in its tables.
_OUTCOMES: dict[str, ExactOutcome] = {
    "win": "win",
    "syzygy-win": "win",
    "cursed-win": "win_but_claimable_draw",
    "draw": "draw",
    "blessed-loss": "loss_but_claimable_draw",
    "syzygy-loss": "loss",
    "loss": "loss",
}


def online_lookup_possible(board: chess.Board) -> bool:
    """Whether the service could hold the position at all."""
    return (
        board.uci_variant == "chess"
        and board.is_valid()
        and not board.castling_rights
        and chess.popcount(board.occupied) <= ONLINE_MAX_PIECES
    )


def lookup_online(board: chess.Board, client: httpx.Client) -> Probe:
    """The service's exact result for the side to move, or why there is none."""
    if not online_lookup_possible(board):
        return NoExactResult("not_covered")
    # A finished game needs no table, as in the local lookup.
    if seventy_five_move_draw(board):
        return ExactResult("draw", None)
    if board.is_checkmate():
        return ExactResult("loss", 0)
    try:
        with client.stream("GET", ONLINE_TABLES_URL, params={"fen": board.fen()}) as response:
            response.raise_for_status()
            raw = bytearray()
            for chunk in response.iter_bytes():
                raw += chunk
                if len(raw) > ONLINE_MAX_BODY_BYTES:
                    return NoExactResult("lookup_failed")
        body = json.loads(raw)
    except (httpx.HTTPError, ValueError, RecursionError):
        return NoExactResult("lookup_failed")
    if not isinstance(body, dict):
        return NoExactResult("lookup_failed")
    category = body.get("category")
    if category in {"maybe-win", "maybe-loss"}:
        return NoExactResult("near_fifty_move_limit")
    if category == "unknown":
        return NoExactResult("not_covered")
    if not isinstance(category, str) or category not in _OUTCOMES:
        return NoExactResult("lookup_failed")
    outcome = _OUTCOMES[category]
    if outcome == "draw":
        return ExactResult("draw", None)
    dtz = body.get("dtz")
    # A decisive answer always carries its distance, positive for a win and
    # negative for a loss; any other answer is not trusted.
    if not isinstance(dtz, int) or isinstance(dtz, bool):
        return NoExactResult("lookup_failed")
    if dtz <= 0 if outcome.startswith("win") else dtz > 0:
        return NoExactResult("lookup_failed")
    # The same distance when the service knows it is not rounded, else null.
    precise = body.get("precise_dtz")
    if precise is not None and (
        not isinstance(precise, int) or isinstance(precise, bool) or (precise > 0) != (dtz > 0)
    ):
        return NoExactResult("lookup_failed")
    distance = dtz if precise is None else precise
    limited = seventy_five_move_limit(distance, board.halfmove_clock, rounded=precise is None)
    if limited == NoExactResult("near_seventy_five_move_limit") and _wins_at_once(
        board, body.get("moves")
    ):
        return ExactResult("win", 1)
    return limited or ExactResult(outcome, abs(distance))


def _wins_at_once(board: chess.Board, moves: object) -> bool:
    """Whether a legal move mates, or is a capture or pawn move the service calls won.

    Such a move ends the count before the seventy-five-move rule can draw the
    game, whatever ply the service's distance rounds away.
    """
    # Each listed move's category is the result for the opponent, who moves next.
    won = {
        str(entry.get("uci"))
        for entry in (moves if isinstance(moves, list) else ())
        if isinstance(entry, dict) and entry.get("category") in ("loss", "syzygy-loss")
    }
    for move in board.legal_moves:
        if move.uci() in won and board.is_zeroing(move):
            return True
        after = board.copy(stack=False)
        after.push(move)
        if after.is_checkmate():
            return True
    return False


def online_tables_client() -> httpx.Client:
    return httpx.Client(
        timeout=ONLINE_TIMEOUT_SECONDS,
        follow_redirects=False,
        headers={"User-Agent": "Spot64 (https://github.com/spot64-chess/spot64)"},
    )
