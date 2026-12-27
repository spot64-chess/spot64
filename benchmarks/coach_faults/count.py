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
from spot64.explanations.motifs.motif_rules import View, names

FOLDER = Path(__file__).parent


def _reason(lesson: Lesson) -> tuple[object, ...]:
    """What the lesson says, without the cost and the line."""
    if lesson.kind != "positional":
        return (lesson.kind,)
    first = [motifs[0].number if motifs else 0 for motifs in (lesson.given, lesson.lost)]
    return lesson.kind, *first


def _on_board(board: chess.Board, side: chess.Color, motif: Motif) -> bool:
    """The same motif for the same side, on one of the same squares."""
    squares = set(motif.squares.split())
    return any(
        hit.number == motif.number
        and hit.side == side
        and (not squares or squares & set(names(hit.focus).split()))
        for hit in View(board).hits()
    )


def _after(root: chess.Board, moves: tuple[chess.Move, ...]) -> chess.Board:
    board = root.copy()
    for move in moves:
        board.push(move)
    return board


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
        if lesson.kind != "positional":
            continue
        halves = (
            ("gets", lesson.given, not root.turn, (played, *lines.reply.moves), lines.best.moves),
            ("keeps", lesson.lost, root.turn, lines.best.moves, (played, *lines.reply.moves)),
        )
        for half, motifs, side, moves, other in halves:
            if not motifs:
                continue
            first = motifs[0]
            before = _on_board(root, side, first)
            found["reasons"] += 1
            if half == "gets" and " the opponent gets " in lesson.text:
                found["gets"] += 1
                found["gets: was there before"] += before
            if half == "keeps" and f"{lesson.best} keeps " in lesson.text:
                found["keeps"] += 1
                found["keeps: wasn't there before"] += not before
            found["gone two half-moves later"] += not _on_board(
                _after(root, moves[: PLIES + 2]), side, first
            )
            found["there after the other move too"] += _on_board(
                _after(root, other[:PLIES]), side, first
            )
            found["first place was a tie"] += len(motifs) > 1 and motifs[1].rank == first.rank
    return found


FAULTS = (
    ("gets: was there before", "gets"),
    ("keeps: wasn't there before", "keeps"),
    ("gone two half-moves later", "reasons"),
    ("there after the other move too", "reasons"),
    ("first place was a tie", "reasons"),
    ("changes at 1 million", "mistakes"),
)


def table(found: Counter[str]) -> str:
    rows = [f"| {fault} | {found[fault]} of {found[of]} |" for fault, of in FAULTS]
    kinds = ", ".join(
        f"{found[kind]} {kind}" for kind in ("positional", "tactical", "missed tactic", "fine")
    )
    return "\n".join([f"{found['mistakes']} mistakes: {kinds}", "", *rows])


if __name__ == "__main__":
    for name in sys.argv[1:]:
        print(name, table(count(read(FOLDER / f"{name}.json"))), sep="\n")
