"""Search the chosen positions again with ten times the effort.

The first transfer test was withdrawn because one engine search had misjudged a position
(#604). `build.py` shares its two million nodes among all legal moves, so this asks whether
the verdicts survive a much longer search. Run (about ten minutes on ten cores):

    uv run python -m benchmarks.transfer_probes.recheck --stockfish PATH
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from benchmarks.transfer_probes.build import CODE, HASH_MB, NODES, committed_code, digest, score
from benchmarks.transfer_probes.rules import (
    ENGINES,
    MANIFEST,
    RECORDED,
    ScoredMove,
    Search,
    read_searches,
)
from spot64.content.transfer_probes import PROBES_PATH, probe_positions

RECHECK = RECORDED / "recheck.jsonl"


def read_recheck() -> tuple[dict[str, object], dict[str, Search]]:
    """How the longer search was run, and its scores by position id."""
    run, *records = map(json.loads, RECHECK.read_text(encoding="utf-8").splitlines())
    return run, {
        record["id"]: Search(map(ScoredMove.from_row, record["moves"])) for record in records
    }


def report() -> list[str]:
    (_, recheck), searches = read_recheck(), read_searches()
    held = failing = reversed_moves = accepted = doubtful = 0
    ideas = [position for position in probe_positions() if position.idea is not None]
    for position in probe_positions():
        search = recheck[position.id]
        if position.idea is not None:
            held += search.sound == set(position.accepted_moves)
            continue
        failed = searches[position.id][ENGINES[0]].failing
        failing += len(failed)
        reversed_moves += len(failed - search.failing)
        accepted += len(position.accepted_moves)
        doubtful += len(search.failing.intersection(position.accepted_moves))
    return [
        f"The accepted move is still the only good one: {held} of {len(ideas)}",
        f"Safe positions, failing moves that no longer clearly fail: {reversed_moves} of {failing}",
        f"Safe positions, accepted moves that now clearly fail: {doubtful} of {accepted}",
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stockfish", type=Path, required=True)
    parser.add_argument("--processes", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    arguments = parser.parse_args()
    code = committed_code(("benchmarks/transfer_probes/recheck.py", *CODE))
    binary = digest(arguments.stockfish)
    engines = json.loads(MANIFEST.read_text(encoding="utf-8"))["engines"]
    if binary != engines[ENGINES[0]]["binary_sha256"]:
        raise SystemExit("not the engine that chose the positions")
    positions, nodes = probe_positions(), 10 * NODES
    found = score([p.fen for p in positions], arguments.stockfish, nodes, arguments.processes)
    run = {
        **code,
        "positions_sha256": digest(PROBES_PATH),
        "binary_sha256": binary,
        "nodes": nodes,
        "threads": 1,
        "hash_mb": HASH_MB,
    }
    lines = [json.dumps(run)]
    for position in positions:
        moves = [move.to_row() for move in found[position.fen].moves.values()]
        lines.append(json.dumps({"id": position.id, "moves": moves}, separators=(",", ":")))
    RECHECK.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(report()))


if __name__ == "__main__":
    main()
