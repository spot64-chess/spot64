"""The finished lesson: the first reason that can be explained, and the better move to show.

`lesson.py` finds the reasons. A player learns little from one without its parts, so a reason
counts only if the lesson can also say how it works and what the better move does about it. When
several moves are about as good, the lesson shows the one whose job is easiest to see.
"""

from collections.abc import Iterator
from dataclasses import replace

import chess

from spot64.explanations.motifs.advice import allows, habit, job, tempting
from spot64.explanations.motifs.change import attacked, forked, reply_hits, wins
from spot64.explanations.motifs.lesson import Lesson, aimed_at, find_reasons
from spot64.explanations.motifs.lines import Lines, after
from spot64.explanations.motifs.material import balance, exchange, won
from spot64.explanations.motifs.telling import tell

# Reasons that tell what the engine's best move does, so no other move can stand in for it.
ABOUT_BEST = ("early", "piece", "wrong piece", "only guard", "escaped", "threat", "motif")
GENERAL = ("castles", "opens way", "develops")  # jobs that don't touch the reason


def explain_move(root: chess.Board, played: chess.Move, lines: Lines) -> Lesson:
    """The lesson for `played` on `root`."""
    found = find_reasons(root, played, lines)
    return next(_finished(found))


def _finished(found: Lesson) -> Iterator[Lesson]:
    for why in found.whys:
        lesson = _with_best(replace(found, why=why))
        if _complete(lesson):
            yield lesson
    yield _with_best(replace(found, why=None))


def _with_best(lesson: Lesson) -> Lesson:
    """The lesson with the good move that is easiest to understand as its better move."""
    if lesson.kind not in ("tactical", "positional") or lesson.why in ABOUT_BEST:
        return lesson
    lines = (lesson.best_line, *lesson.others)

    def effort(line: tuple[chess.Move, ...]) -> tuple[bool, int, bool]:
        does = job(lesson, line[0])
        general = 3 if does is None else 2 if does.key in GENERAL else int(does.key == "stays safe")
        return (
            tempting(lesson, line[0]) is not None,
            general,
            not lesson.root.is_castling(line[0]),
        )

    best = min(lines, key=effort)
    others = tuple(line for line in lines if line != best)
    return replace(lesson, best=best[0], best_line=best, others=others)


def _complete(lesson: Lesson) -> bool:
    """Whether every part of the lesson has its fact."""
    risky = tempting(lesson, lesson.best)
    if risky and len(risky.moves) < 3:
        return False
    if habit(lesson) is None:
        return False
    if allows(lesson):
        if lesson.why == "material" and not _shown(lesson):
            return False
        opens = lesson.undone is not None and lesson.undone.what == "lines"
        if lesson.why == "undone" and not opens and not _uses(lesson):
            return False  # only "Now Black can move the pawn to d4"
        return job(lesson, lesson.best) is not None
    if lesson.why == "threat":
        # Chasing a piece is worth something only if more comes of it.
        return lesson.late or _leads_on(lesson)
    if lesson.why == "material" and lesson.kind == "missed tactic":
        return wins(lesson.root, lesson.best) or _wins_piece(lesson)
    return True


def _uses(lesson: Lesson) -> bool:
    """Whether the reply takes, checks or attacks something, or a later move does that is shown."""
    there, square = after(lesson.root, lesson.played_line[:2]), lesson.played_line[1].to_square
    assert lesson.undone
    return (
        len(lesson.undone.shown) > 2
        or lesson.answer is not None
        or reply_hits(lesson.root, lesson.played_line)
        or lesson.undone.about in there.attacks(square)
        or any(piece[0] != chess.PAWN for piece in attacked(there, square))
    )


def _leads_on(lesson: Lesson) -> bool:
    """Whether the lesson says what happens after the attacked piece has left."""
    return any(s.moves[:2] == lesson.best_line[:2] and s.text for s in tell(lesson).more[1:])


def _wins_piece(lesson: Lesson) -> bool:
    """Whether the lesson can say how a quiet move wins something: it attacks two pieces, traps
    one, or takes a piece with its next move."""
    more = tell(lesson).more
    if len(more) < 2:
        return False
    if more[1].moves != lesson.best_line[:3]:
        return True
    there, capture = after(lesson.root, lesson.best_line[:2]), lesson.best_line[2]
    return capture.from_square == lesson.best.to_square and (
        there.piece_type_at(capture.to_square) != chess.PAWN
    )


def _shown(lesson: Lesson) -> bool:
    """Whether the reply itself wins the material, or the capture right after an even trade.

    The piece that it goes for has to be what the line loses, and the same capture may not win
    anything after a good move.
    """
    line, reply, you = lesson.lost, lesson.lost[1], lesson.root.turn
    first = balance(lesson.root, exchange(lesson.root, line, you), you)
    if first - balance(lesson.root, line, you) <= 1 and any(
        wins(after(lesson.root, replay[:1]), reply) for replay in lesson.replays
    ):
        return False
    if after(lesson.root, line[:1]).is_capture(line[1]):
        if balance(lesson.root, line[:3], lesson.root.turn) <= -1:
            return True
        return len(line) > 3 and wins(after(lesson.root, line[:3]), line[3])
    now = after(lesson.root, line[:1])
    if len(forked(now, reply)) > 1:
        return True
    target = aimed_at(lesson.root, line)
    if target is None:
        return False
    kind, lost = now.piece_type_at(target), won(lesson.root, after(lesson.root, line), now.turn)
    return kind is not None and (chess.piece_name(kind) in lost or "piece" in lost)
