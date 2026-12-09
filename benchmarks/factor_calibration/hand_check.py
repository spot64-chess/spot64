"""Print the 20 calibration hand-check positions.

Usage:
    uv run python -m benchmarks.factor_calibration.hand_check
    uv run python -m benchmarks.factor_calibration.hand_check --out hand-check.md

Selection: from the ``benchmark`` and the ``slow`` set, the positions with at
least one fact under ``FACTOR_CONFIG``, in position-id order; then the positions
at index ``int(i * n / 10)`` for i = 0..9. For each position the script prints
the measured lines in SAN, the board at each point, every fact, and the term's
middle-game value per side (learner L, opponent O) at the three points.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import chess

from benchmarks.factor_calibration.calibrate import (
    Measurement,
    _samples,
    fired,
    measure,
    result_provenance,
)
from spot64.explanations.factor_facts import FACTOR_CONFIG
from spot64.explanations.factors import evaluate_factors

PER_SET = 10


def picked() -> list[tuple[Measurement, dict[str, object]]]:
    chosen = []
    for name in ("benchmark", "slow"):
        found = []
        for sample in _samples(name):
            measurement = measure(name, sample)
            if measurement is not None and fired(measurement, FACTOR_CONFIG):
                found.append((measurement, sample))
        found.sort(key=lambda item: item[0].position_id)
        chosen += [found[int(i * len(found) / PER_SET)] for i in range(PER_SET)]
    return chosen


def _board(fen: str, uci: tuple[str, ...]) -> chess.Board:
    board = chess.Board(fen)
    for token in uci:
        board.push(chess.Move.from_uci(token))
    return board


def lines() -> list[str]:
    out: list[str] = []
    for measurement, sample in picked():
        fen = str(sample["fen"])
        learner = chess.Board(fen).turn
        out.append(f"== {measurement.set} {measurement.position_id} {measurement.code}")
        out.append(f"   swing {measurement.swing_cp} cp, FEN {fen}, played {sample['played_move']}")
        reports = {}
        for point in ("before", "played", "best"):
            uci = measurement.points.get(point, ())
            board = _board(fen, uci)
            reports[point] = evaluate_factors(board)
            line = chess.Board(fen).variation_san([chess.Move.from_uci(u) for u in uci])
            out.append(f"   {point}: {line}")
            out.append(f"      -> {board.fen()}")
        for change in fired(measurement, FACTOR_CONFIG):
            sides = []
            for point, report in reports.items():
                if change.kind == "group":
                    value = report.groups[change.guide_name]
                    white, black = value.white_mg, value.black_mg
                else:
                    part = next(c for c in report.contributions if c.name == change.guide_name)
                    white, black = part.white_mg, part.black_mg
                own, other = (white, black) if learner == chess.WHITE else (black, white)
                sides.append(f"{point} L{own}/O{other}")
            out.append(
                f"   fact {change.name} ({change.compared_with}, {change.change_pawns}): "
                + " | ".join(sides)
            )
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="write the positions with their provenance")
    args = parser.parse_args()
    text = "\n".join(lines()) + "\n"
    print(text, end="")
    if args.out is not None:
        provenance = result_provenance(Path(__file__), args.out)
        args.out.write_text(
            "# Hand-check positions\n\n```json\n"
            + json.dumps(provenance, indent=1, sort_keys=True)
            + "\n```\n\n```text\n"
            + text
            + "```\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
