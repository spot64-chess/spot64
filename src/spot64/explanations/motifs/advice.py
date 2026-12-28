"""What a lesson adds to its reason, read from the board without an engine.

- the idea behind the played move, so the player knows that the coach saw it;
- what the better move does about the reason;
- the question a beginner asks next, and its answer;
- one habit for the next game. A reason always has the same habit, because repeating it helps.
"""

from dataclasses import dataclass

import chess

from spot64.explanations.concepts import static_exchange
from spot64.explanations.motifs.change import (
    OPENS,
    SLIDERS,
    VALUES,
    Standing,
    attacked,
    standing,
    to_move,
    wins,
)
from spot64.explanations.motifs.lesson import Lesson
from spot64.explanations.motifs.lines import after
from spot64.explanations.motifs.plain import at

MINORS = (chess.KNIGHT, chess.BISHOP)
HOME = {chess.WHITE: chess.BB_RANK_1, chess.BLACK: chess.BB_RANK_8}


# Reasons about something that the better move can stop.
STOPS = ("left", "answer", "material", "piece")


@dataclass(frozen=True)
class Job:
    """What a move does: the key of its sentence, the facts in it and the squares it names."""

    key: str
    facts: dict[str, str]
    squares: tuple[chess.Square, ...] = ()


def idea(lesson: Lesson) -> tuple[str, Standing] | None:
    """The piece that the played move attacked, itself or by opening a line for another piece."""
    root, played = lesson.root, lesson.played
    if root.is_capture(played) or root.gives_check(played):
        return None
    now = after(root, (played,))
    for target in attacked(now, played.to_square):
        if target[0] != chess.PAWN and target[1] not in root.attacks(played.from_square):
            return "attacked", target
    for square in chess.SquareSet(now.occupied_co[root.turn]):
        if square == played.to_square or now.piece_type_at(square) not in SLIDERS:
            continue
        for target in attacked(now, square):
            if target[0] != chess.PAWN and target[1] not in root.attacks(square):
                return "uncovered", target
    return None


def job(lesson: Lesson, move: chess.Move) -> Job | None:
    """What a good move does about the reason, or else what it does for the player's pieces."""
    root = lesson.root
    if lesson.kind == "fine" or lesson.why == "mate":
        return None  # next to a mate, nothing else counts
    if root.is_castling(move):
        return None if root.is_castling(lesson.played) else Job("castles", {})
    return _keeps(lesson, move) or _stops(lesson, move) or _gains(lesson, move)


def _keeps(lesson: Lesson, move: chess.Move) -> Job | None:
    """The moved piece goes on doing what the played move gave up."""
    undone = lesson.undone if lesson.why == "undone" else None
    if undone is None or undone.what == "lines" or move.from_square == undone.about:
        return None
    start = undone.piece[1]
    if undone.what in ("line", "king"):
        return Job("still blocks", {"keeper": at(*undone.piece)})
    kind = lesson.root.piece_type_at(undone.about)
    square = chess.square_name(undone.about)
    guarded = square if kind is None else f"your {at(kind, undone.about)}"
    if move.from_square == start:
        return Job("guards", {"guarded": guarded})
    return Job("still guards", {"guarded": guarded, "keeper": at(*undone.piece)})


def falls(lesson: Lesson) -> chess.Square | None:
    """Where the first piece that the played line loses stands after the played move."""
    board = after(lesson.root, (lesson.played,))
    stood: dict[chess.Square, chess.Square] = {}
    for move in lesson.lost[1:]:
        if board.turn == lesson.root.turn:
            stood[move.to_square] = stood.pop(move.from_square, move.from_square)
        elif board.is_capture(move) and not board.is_en_passant(move):
            return stood.get(move.to_square, move.to_square)
        board.push(move)
    return None


def aimed_at(lesson: Lesson) -> chess.Square | None:
    """The first piece that the played line loses, if the reply is what puts it in danger."""
    first = falls(lesson)
    if first is None or len(lesson.played_line) < 2:
        return None
    before, reply = after(lesson.root, lesson.played_line[:1]), lesson.played_line[1]
    there = after(before, (reply,))
    if first == reply.to_square:
        return first
    foe = to_move(there, not lesson.root.turn)
    for start in there.attackers(not lesson.root.turn, first):
        stood = reply.from_square if start == reply.to_square else start
        if first not in before.attacks(stood) and wins(foe, chess.Move(start, first)):
            return first
    return None


def _target(lesson: Lesson) -> Standing | None:
    """The player's piece that the reason is about, if it stands there before the move too."""
    threat = {"left": lesson.left, "answer": lesson.answer}.get(lesson.why or "")
    target = threat.target if threat else None
    if lesson.why == "material":
        square = falls(lesson)
        if square is not None and square != lesson.played.to_square:
            target = standing(after(lesson.root, (lesson.played,)), square)
    if target is None or lesson.root.color_at(target[1]) != lesson.root.turn:
        return None
    return target


def _stops(lesson: Lesson, move: chess.Move) -> Job | None:
    """The move takes away what the opponent wanted to do."""
    if len(lesson.played_line) < 2 or lesson.why not in STOPS:
        return None
    if lesson.kind == "missed tactic" and lesson.why == "material":
        return None
    root, reply = lesson.root, lesson.played_line[1]
    there = after(root, (move,))
    if lesson.why == "piece":
        return _no_check(lesson, there, reply)
    danger = lesson.left if lesson.why == "left" else None
    if danger and move.to_square == danger.move.from_square:
        gone = at(danger.piece, move.to_square)
        return Job("removes", {"gone": gone})
    target = _target(lesson)
    if target and move.from_square == target[1]:
        safe = not any(
            wins(there, capture)
            for capture in there.generate_legal_captures(to_mask=chess.BB_SQUARES[move.to_square])
        )
        return Job("moves away", {}) if safe and not root.is_capture(move) else None
    if found := _blocks(lesson, move, reply, target):
        return found
    line = _line_of(lesson, move)
    if len(line) > 1 and line[1].to_square == move.to_square:
        return None  # it is taken at once, so it guards nothing
    if target and target[1] in there.attacks(move.to_square):
        if target[1] not in root.attacks(move.from_square):
            return Job("now guards", {"guarded": f"your {at(*target)}"})
    if lesson.why != "left" and reply.to_square in there.attacks(move.to_square):
        foe = to_move(there, not root.turn)
        if foe.is_legal(reply) and static_exchange(foe, reply) < 0:
            if static_exchange(to_move(root, not root.turn), reply) >= 0:
                return Job("now guards", {"guarded": chess.square_name(reply.to_square)})
    return None


def _no_check(lesson: Lesson, there: chess.Board, reply: chess.Move) -> Job | None:
    """The same reply gave check after the played move and gives none now."""
    if not after(lesson.root, (lesson.played,)).gives_check(reply):
        return None
    if not there.is_legal(reply) or there.gives_check(reply):
        return None
    piece = at(standing(there, reply.from_square)[0], reply.to_square)
    return Job("no check", {"piece": piece})


def _blocks(
    lesson: Lesson, move: chess.Move, reply: chess.Move, target: Standing | None
) -> Job | None:
    """The moved piece stands in the way of the reply or of the capture that it prepares."""
    root = lesson.root
    paths = [reply]
    if lesson.answer and lesson.why == "answer":
        paths.append(lesson.answer.move)
    if target:
        paths += (
            chess.Move(start, target[1])
            for start in root.attackers(not root.turn, target[1])
            if root.piece_type_at(start) in SLIDERS
        )
    for path in paths:
        between = chess.SquareSet(chess.between(path.from_square, path.to_square))
        pawn = root.piece_type_at(path.from_square) == chess.PAWN
        ahead = (
            pawn
            and path == reply
            and chess.square_file(path.from_square) == chess.square_file(path.to_square)
        )
        if ahead and (move.to_square == path.to_square or move.to_square in between):
            return Job("stands before", {"pawn": at(chess.PAWN, path.from_square)})
        if move.to_square in between and root.piece_at(move.to_square) is None:
            ends = (chess.square_name(square) for square in (path.from_square, path.to_square))
            return Job("blocks way", dict(zip(("start", "end"), ends, strict=True)))
    return None


def _gains(lesson: Lesson, move: chess.Move) -> Job | None:
    """What the move does for the player's own plans."""
    root, line = lesson.root, _line_of(lesson, move)
    there = after(root, (move,))
    targets = attacked(there, move.to_square)
    taken = len(line) > 1 and line[1].to_square == move.to_square
    if targets and targets[0][0] != chess.PAWN and not taken:
        target = targets[0]
        leaves = (
            len(line) > 1
            and line[1].from_square == target[1]
            and not there.is_capture(line[1])
            and not there.gives_check(line[1])
        )
        key = "attacks and gains time" if leaves else "attacks"
        return Job(key, {"target": f"the {at(*target)}"}, (target[1],))
    kind = root.piece_type_at(move.from_square)
    if taken and root.is_capture(move) and not root.is_en_passant(move):
        assert kind is not None
        other = standing(root, move.to_square)
        if VALUES[kind] == VALUES[other[0]]:
            return Job("trades", {"yours": chess.piece_name(kind), "theirs": at(*other)})
    home = chess.BB_SQUARES[move.from_square] & HOME[root.turn]
    if lesson.why == "left":
        return None  # the piece in danger comes first
    if kind in MINORS and home and not root.is_capture(move):
        return Job("develops", {})
    if kind == chess.PAWN:
        for square in chess.SquareSet(root.occupied_co[root.turn] & HOME[root.turn]):
            if root.piece_type_at(square) != chess.BISHOP:
                continue
            if not root.attacks(square) & ~root.occupied_co[root.turn]:
                if len(there.attacks(square)) - len(root.attacks(square)) >= OPENS:
                    return Job("opens way", {"bishop": at(chess.BISHOP, square)})
    return None


def _line_of(lesson: Lesson, move: chess.Move) -> tuple[chess.Move, ...]:
    lines = (lesson.best_line, *lesson.others)
    return next((line for line in lines if line[0] == move), (move,))


def question(lesson: Lesson) -> tuple[str, dict[str, str]] | None:
    """What a beginner asks next, if the board has the answer."""
    if len(lesson.played_line) < 2 or lesson.why in (None, "threat", "motif", "mate", "piece"):
        return None
    root, reply = lesson.root, lesson.played_line[1]
    if lesson.kind == "missed tactic" or (lesson.undone and lesson.undone.what == "lines"):
        return None
    now, there = after(root, (lesson.played,)), after(root, lesson.played_line[:2])
    tries = [
        move
        for move in there.generate_legal_captures(to_mask=chess.BB_SQUARES[reply.to_square])
        if not there.is_en_passant(move)
    ]
    if not tries or lesson.played_line[2:3] and lesson.played_line[2] in tries:
        return None
    first = max(tries, key=lambda move: static_exchange(there, move))
    if static_exchange(there, first) >= 0:
        return None
    taken = after(there, (first,))
    # A guard that is pinned to its king can't take back.
    back = [
        standing(taken, move.from_square)
        for move in taken.generate_legal_captures(to_mask=chess.BB_SQUARES[reply.to_square])
    ]
    if not back:
        return None
    guard = min(back, key=lambda piece: (VALUES[piece[0]], piece[1]))
    piece = standing(there, reply.to_square)
    facts = {
        "piece": at(*piece),
        "guard": at(*guard),
        "yours": at(*standing(there, first.from_square)),
    }
    return ("take back" if now.is_capture(reply) else "take it"), facts


def habit(lesson: Lesson) -> str | None:
    """The key of the habit that goes with the reason. Without a reason there is none."""
    why = lesson.why
    if why is None or why == "motif":
        return None
    root = lesson.root
    if why == "mate":
        return "king" if lesson.kind == "tactical" else "checks"
    if why == "undone" and lesson.undone:
        return {"guard": "guarding", "lines": "other piece"}.get(lesson.undone.what, "behind")
    if why == "answer":
        reply = lesson.played_line[1]
        found = idea(lesson)
        if found and found[1][1] == reply.from_square:
            return "got away"
        now = after(root, (lesson.played,))
        if now.is_capture(reply):
            if reply.to_square != lesson.played.to_square:
                return "next attack"
            return "trade" if root.is_capture(lesson.played) else "count"
        return "pawn push" if now.piece_type_at(reply.from_square) == chess.PAWN else "next attack"
    if why == "escaped":
        taken_back = lesson.played_line[1].to_square == lesson.played.to_square
        return "trade" if taken_back else "captures"
    if why == "material":
        if lesson.kind == "tactical":
            return "next attack"
        if root.is_capture(lesson.best):
            return "captures"
        return "checks" if root.gives_check(lesson.best) else "reply"
    return HABITS[why]


HABITS = {
    "mate threat": "king",
    "left": "danger",
    "check": "check",
    "early": "early",
    "took": "protected",
    "into": "count",
    "piece": "other piece",
    "only guard": "only guard",
    "trade": "trade",
    "threat": "reply",
}
