"""Count where the coach's reasons come from, on the recorded mistakes. Starts no engine.

    uv run python -m benchmarks.coach_faults.count tuning check

Look at `check` once for each finished change, and never to choose between two versions
(docs/evaluation/coach-faults.md).
"""

import sys
from collections import Counter
from pathlib import Path
from typing import Any

import chess

from benchmarks.coach_faults.stored import DEPTHS, lines_from, read
from spot64.explanations.motifs.explain import explain_move
from spot64.explanations.motifs.lesson import Lesson, Why

FOLDER = Path(__file__).parent

REASONS: dict[Why | None, str] = {
    "mate": "a mate",
    "mate threat": "a threat of mate",
    "left": "a piece left under attack",
    "exposed": "a piece in danger before the move",
    "check": "a check that helps the opponent",
    "undone": "what the moved piece did before",
    "early": "the right idea in the wrong order",
    "took": "a protected piece taken",
    "into": "a piece moved to an unsafe square",
    "piece": "the wrong piece took",
    "wrong piece": "the wrong piece was taken",
    "only guard": "the only guard left alone",
    "material": "other material won or lost",
    "answer": "what the opponent's reply attacks",
    "trade": "a trade that helps the opponent",
    "escaped": "a piece that got away",
    "threat": "what the better move attacks",
    "motif": "something else on the board",
    None: "no clear reason",
}


def _reason(lesson: Lesson) -> tuple[object, ...]:
    """What the lesson says, without the cost and the line."""
    motif = lesson.reasons[0] if lesson.why == "motif" else None
    undone = lesson.undone if lesson.why == "undone" else None
    return (
        lesson.kind,
        lesson.why,
        motif and (motif.number, motif.yours),
        undone and (undone.what, undone.about),
    )


def count(entries: list[dict[str, Any]]) -> Counter[str]:
    found: Counter[str] = Counter()
    for entry in entries:
        root, played = chess.Board(entry["fen"]), chess.Move.from_uci(entry["move"])
        lines, deeper = (lines_from(entry[str(nodes)]) for nodes in DEPTHS)
        lesson = explain_move(root, played, lines)
        found["mistakes"] += 1
        found["changes at 1 million"] += _reason(lesson) != _reason(
            explain_move(root, played, deeper)
        )
        if lesson.kind == "fine":
            continue
        found["lessons"] += 1
        found[REASONS[lesson.why]] += 1
        if lesson.kind == "positional":
            found["no material"] += 1
            found["no material, no clear reason"] += lesson.why is None
    return found


def rows(found: Counter[str]) -> dict[str, str]:
    """Each count with what it is a part of."""
    return {
        "real mistakes in open games": f"{found['lessons']} of {found['mistakes']}",
        **{name: f"{found[name]} of {found['lessons']}" for name in REASONS.values()},
        "no clear reason when no material is lost": (
            f"{found['no material, no clear reason']} of {found['no material']}"
        ),
        "changes at 1 million": f"{found['changes at 1 million']} of {found['mistakes']}",
    }


if __name__ == "__main__":
    counted = [rows(count(read(FOLDER / f"{name}.json"))) for name in sys.argv[1:]]
    for name in counted[0]:
        print("|", name, "|", " | ".join(column[name] for column in counted), "|")
