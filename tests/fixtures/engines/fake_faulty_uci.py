"""The scripted UCI engine with one fault, for the engine evidence rules.

It answers like ``tests/fixtures/scripted_uci_engine.py`` (a legal two-ply
material search with depth, seldepth, multipv, score, nodes and PV on every
``info`` line), then applies the fault named by ``FAKE_FAULT``:

- ``none``: no change.
- ``illegal_move``: the first PV move is replaced by a move the side to move cannot play.
- ``null_move``: every PV ends with a null move (``0000``). A null move in the
  middle would make the next move illegal, and python-chess would drop the PV.
- ``illegal_update``: every line is sent again one ply deeper with a new score
  and an illegal first move; python-chess keeps the earlier PV beside the new score.
- ``inverted``: every score has the wrong sign.
- ``mate_sign``: every mate score has the wrong sign.
- ``mate_zero``: every score is ``mate 0``.
- ``duplicate_first_move``: line 2 repeats line 1's PV.
- ``partial_iteration``: with three lines or more, lines 1 and 2 are sent again
  one ply deeper and then the search stops, as Caissa does when its node limit
  ends an iteration. Line 2's deeper PV starts with line 3's first move (#420).
- ``extra_line``: one line more than requested, with the next legal move.
- ``bad_wdl``: every line also sends ``wdl -1 500 501``.
- ``negative_depth``: every line sends ``depth -1``.
- ``no_score``: no line sends a score.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import chess

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scripted_uci_engine as base  # noqa: E402

FAULT = os.environ.get("FAKE_FAULT", "none")
FAULTS = (
    "none",
    "illegal_move",
    "null_move",
    "illegal_update",
    "inverted",
    "mate_sign",
    "mate_zero",
    "duplicate_first_move",
    "partial_iteration",
    "extra_line",
    "bad_wdl",
    "negative_depth",
    "no_score",
)
if FAULT not in FAULTS:
    raise SystemExit(f"unknown FAKE_FAULT {FAULT!r}")

Info = dict[str, list[str]]


def _parse(line: str) -> Info:
    """``info`` tokens by key; ``pv`` takes the rest of the line."""
    tokens = line.split()[1:]
    info: Info = {}
    while tokens:
        key = tokens.pop(0)
        if key == "pv":
            info[key], tokens = tokens, []
        elif key == "score":
            info[key], tokens = tokens[:2], tokens[2:]
        else:
            info[key], tokens = tokens[:1], tokens[1:]
    return info


def _render(info: Info) -> str:
    order = ("depth", "seldepth", "multipv", "score", "wdl", "nodes", "pv")
    return " ".join(["info", *(f"{key} {' '.join(info[key])}" for key in order if key in info)])


def _illegal(board: chess.Board) -> str:
    legal = {move.uci() for move in board.legal_moves}
    return next(
        uci
        for a in chess.SQUARE_NAMES
        for b in chess.SQUARE_NAMES
        if a != b and (uci := a + b) not in legal
    )


def _faulty(board: chess.Board, lines: list[str], multipv: int) -> list[str]:
    infos = [_parse(line) for line in lines]
    for info in infos:
        kind, value = info["score"]
        if FAULT == "illegal_move":
            info["pv"][0] = _illegal(board)
        elif FAULT == "null_move":
            info["pv"].append("0000")
        elif FAULT == "inverted":
            info["score"] = [kind, str(-int(value))]
        elif FAULT == "mate_sign" and kind == "mate":
            info["score"] = [kind, str(-int(value))]
        elif FAULT == "mate_zero":
            info["score"] = ["mate", "0"]
        elif FAULT == "bad_wdl":
            info["wdl"] = ["-1", "500", "501"]
        elif FAULT == "negative_depth":
            info["depth"] = ["-1"]
        elif FAULT == "no_score":
            del info["score"]
    if FAULT == "duplicate_first_move" and len(infos) > 1:
        infos[1]["pv"] = list(infos[0]["pv"])
    if FAULT == "partial_iteration" and len(infos) >= 3:
        first, second = ({**info, "depth": [str(int(info["depth"][0]) + 1)]} for info in infos[:2])
        second["pv"] = list(infos[2]["pv"])
        infos += [first, second]
    if FAULT == "extra_line" and infos:
        used = {info["pv"][0] for info in infos}
        spare = sorted(move.uci() for move in board.legal_moves if move.uci() not in used)
        if spare:
            infos.append({**infos[-1], "multipv": [str(multipv + 1)], "pv": [spare[0]]})
    if FAULT == "illegal_update":
        updates = []
        for info in infos:
            kind, value = info["score"]
            deeper = str(int(info["depth"][0]) + 1)
            score = [kind, str(int(value) + 7)] if kind == "cp" else [kind, value]
            pv = [_illegal(board), *info["pv"][1:]]
            updates.append({**info, "depth": [deeper], "score": score, "pv": pv})
        infos += updates
    return [_render(info) for info in infos]


def main() -> None:
    board = chess.Board()
    multipv = 1
    for raw in sys.stdin:
        tokens = raw.split()
        if not tokens:
            continue
        command = tokens[0]
        out: list[str] = []
        if command == "uci":
            out = [
                "id name Spot64 Faulty UCI Fixture",
                "id author Spot64 tests",
                "option name Threads type spin default 1 min 1 max 1",
                "option name Hash type spin default 16 min 1 max 1024",
                "option name MultiPV type spin default 1 min 1 max 256",
                "uciok",
            ]
        elif command == "isready":
            out = ["readyok"]
        elif command == "setoption" and tokens[1:3] == ["name", "MultiPV"]:
            multipv = max(1, int(tokens[-1]))
        elif command == "ucinewgame":
            board = chess.Board()
        elif command == "position":
            board = base._position(tokens)
        elif command == "go":
            lines, best = base._lines(board, multipv)
            out = [*_faulty(board, lines, multipv), f"bestmove {best.uci() if best else '(none)'}"]
        elif command == "quit":
            return
        for line in out:
            sys.stdout.write(line + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
