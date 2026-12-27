"""Count the faults in the coach's positional reasons on the recorded mistakes. Starts no engine.

    uv run python -m benchmarks.coach_faults.count tuning

Look at `check` once for each finished change, and never to choose between two versions
(docs/evaluation/coach-faults.md).
"""

# The motif rules carry no type hints.
# mypy: disable-error-code="no-untyped-call"

import sys
from collections import Counter
from pathlib import Path
from typing import Any

import chess

from benchmarks.coach_faults.stored import DEPTHS, lines_from, read
from spot64.explanations.motifs.lesson import PLIES, Lesson, Motif, explain_move
from spot64.explanations.motifs.lines import after
from spot64.explanations.motifs.motif_rules import View, names
from spot64.explanations.motifs.telling import tell

FOLDER = Path(__file__).parent


def source(lesson: Lesson) -> str:
    """What a positional lesson takes its reason from."""
    for name in ("left", "threat", "answer"):
        if getattr(lesson, name):
            return name
    return "motif" if lesson.reasons else "none"


def _reason(lesson: Lesson) -> tuple[object, ...]:
    """What the lesson says, without the cost and the line."""
    if lesson.kind != "positional":
        return (lesson.kind,)
    first = lesson.reasons[0] if lesson.reasons else None
    return lesson.kind, source(lesson), first and (first.number, first.yours)


def _on_board(board: chess.Board, side: chess.Color, motif: Motif) -> bool:
    """The same motif for the same side, on one of the same squares."""
    squares = set(motif.squares.split())
    return any(
        hit.number == motif.number
        and hit.side == side
        and (not squares or squares & set(names(hit.focus).split()))
        for hit in View(board).hits()
    )


def count(entries: list[dict[str, Any]]) -> Counter[str]:
    found: Counter[str] = Counter()
    for entry in entries:
        root, played = chess.Board(entry["fen"]), chess.Move.from_uci(entry["move"])
        lines, deeper = (lines_from(entry[str(nodes)]) for nodes in DEPTHS)
        lesson = explain_move(root, played, lines)
        found["mistakes"] += 1
        found[lesson.kind] += 1
        found["changes at 1 million"] += _reason(lesson) != _reason(
            explain_move(root, played, deeper)
        )
        if lesson.kind == "positional":
            found[source(lesson)] += 1
        if not lesson.reasons:
            continue
        first = lesson.reasons[0]
        side = root.turn if first.yours else not root.turn
        line, other = lines.best.moves, (played, *lines.reply.moves)
        if not first.yours:
            line, other = other, line
        before = _on_board(root, side, first)
        found["reasons"] += 1
        happened = tell(lesson).happened.text
        if not first.yours and happened.startswith("Your move gives "):
            found["gets"] += 1
            found["gets: was there before"] += before
        if " gives up " in happened:
            found["keeps"] += 1
            found["keeps: wasn't there before"] += not before
        found["gone two half-moves later"] += not _on_board(
            after(root, line[: PLIES + 2]), side, first
        )
        found["there after the other move too"] += _on_board(
            after(root, other[:PLIES]), side, first
        )
        found["first place was a tie"] += any(
            motif.rank == first.rank for motif in lesson.reasons[1:]
        )
    return found


FAULTS = (
    ("gets: was there before", "gets"),
    ("keeps: wasn't there before", "keeps"),
    ("gone two half-moves later", "reasons"),
    ("there after the other move too", "reasons"),
    ("first place was a tie", "reasons"),
    ("changes at 1 million", "mistakes"),
)


SOURCES = (
    ("left", "a piece left under attack"),
    ("threat", "what the better move attacks"),
    ("answer", "what the opponent's reply attacks"),
    ("motif", "something on the board"),
    ("none", "no clear reason"),
)


def table(found: Counter[str]) -> str:
    rows = [f"| {fault} | {found[fault]} of {found[of]} |" for fault, of in FAULTS]
    kinds = ", ".join(
        f"{found[kind]} {kind}" for kind in ("positional", "tactical", "missed tactic", "fine")
    )
    sources = [f"| {what} | {found[name]} of {found['positional']} |" for name, what in SOURCES]
    return "\n".join([f"{found['mistakes']} mistakes: {kinds}", "", *rows, "", *sources])


if __name__ == "__main__":
    for name in sys.argv[1:]:
        print(name, table(count(read(FOLDER / f"{name}.json"))), sep="\n")
