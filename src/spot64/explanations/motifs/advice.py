"""What a lesson adds to its reason, read from the board without an engine.

- the idea behind the played move, so the player knows that the coach saw it;
- what the better move does about the reason. The opponent makes the same reply after it, and
  whatever stops that reply from working is the better move's job;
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
    detour,
    forked,
    free_squares,
    reply_hits,
    standing,
    to_move,
    trapped,
    wins,
)
from spot64.explanations.motifs.lesson import MATES, Lesson, aimed_at, falls
from spot64.explanations.motifs.lines import MATE, Line, after
from spot64.explanations.motifs.plain import at, move_words

MINORS = (chess.KNIGHT, chess.BISHOP)
HOME = {chess.WHITE: chess.BB_RANK_1, chess.BLACK: chess.BB_RANK_8}


# Reasons about something that the opponent does, so the better move has to stop it.
ALLOWS = (
    "mate threat",
    "left",
    "exposed",
    "check",
    "undone",
    "took",
    "into",
    "answer",
    "trade",
)


@dataclass(frozen=True)
class Job:
    """What a move does: the key of its sentence, the facts in it and the squares it names."""

    key: str
    facts: dict[str, str]
    squares: tuple[chess.Square, ...] = ()


def allows(lesson: Lesson) -> bool:
    """Whether the reason is something that the played move lets the opponent do."""
    if lesson.undone and lesson.why == "undone" and lesson.undone.what == "lines":
        return False  # that is about the player's own lines
    return (
        lesson.why in ALLOWS
        or (lesson.why == "material" and lesson.kind == "tactical")
        or (lesson.why == "piece" and reply_hits(lesson.root, lesson.played_line))
    )


def idea(lesson: Lesson) -> tuple[str, Standing] | None:
    """What the played move threatened: mate, or a piece that it attacks itself or through a line
    that it opens."""
    root, played = lesson.root, lesson.played
    if root.is_capture(played) or root.gives_check(played):
        return None
    now = after(root, (played,))
    passed = to_move(now, root.turn)
    if not now.is_check():
        for move in passed.generate_legal_moves():
            if after(passed, (move,)).is_checkmate():
                if not (root.is_legal(move) and after(root, (move,)).is_checkmate()):
                    return "mate", (chess.KING, move.to_square)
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
    if lesson.kind == "fine":
        return None
    if lesson.why == "mate":
        return _saves(lesson, move) if lesson.kind == "tactical" else None
    if not allows(lesson):
        return _hits(lesson, move) or _helps(lesson, move)
    return (
        _keeps(lesson, move)
        or _stops(lesson, move)
        or _makes_room(lesson, move)
        or _punishes(lesson, move)
        or _fewer(lesson, move)
        or _direct(lesson, move)
        or _hits(lesson, move)
        or _stays_safe(lesson, move)
        or (_helps(lesson, move) if _is_gone(lesson) else None)
    )


def _is_gone(lesson: Lesson) -> bool:
    """Whether the reply takes the moved piece. Then any other move stops that, and what the better
    move does is something else."""
    return lesson.played_line[1].to_square == lesson.played.to_square


def _saves(lesson: Lesson, move: chess.Move) -> Job:
    """What stops a mate: two pieces attacked at once, or simply that there is none."""
    if MATE + lesson.score_played > MATES and not lesson.root.gives_check(move):
        there = after(lesson.root, (move,))
        targets = [p for p in attacked(there, move.to_square) if p[0] != chess.PAWN]
        if len(targets) > 1:
            both = f"the {at(*targets[0])} and the {at(*targets[1])}"
            return Job("attacks both", {"targets": both}, (targets[0][1], targets[1][1]))
    return Job("no mate", {})


def _replay(lesson: Lesson, move: chess.Move) -> tuple[chess.Move, ...]:
    """The line after this move and the same reply, if the reply is still possible."""
    return next((line for line in lesson.replays if line[0] == move), ())


def _keeps(lesson: Lesson, move: chess.Move) -> Job | None:
    """The moved piece goes on doing what the played move gave up."""
    undone = lesson.undone if lesson.why == "undone" else None
    if undone is None or undone.what == "lines" or move.from_square == undone.about:
        return None
    start = undone.piece[1]
    if undone.what in ("line", "king"):
        return Job("still blocks", {"keeper": at(*undone.piece)})
    kind = lesson.root.piece_type_at(undone.about)
    yours = kind is not None and lesson.root.color_at(undone.about) == lesson.root.turn
    square = chess.square_name(undone.about)
    guarded = f"your {at(kind, undone.about)}" if kind and yours else square
    if move.from_square == start:
        return Job("guards", {"guarded": guarded})
    return Job("still guards", {"guarded": guarded, "keeper": at(*undone.piece)})


def target_of(lesson: Lesson) -> Standing | None:
    """The player's piece that the reason is about, where it stands after the played move."""
    if lesson.why in ("exposed", "check"):
        return lesson.exposed if lesson.why == "exposed" else lesson.blocked
    threat = {"left": lesson.left, "answer": lesson.answer}.get(lesson.why or "")
    if threat:
        return threat.target
    if lesson.why == "material" and lesson.kind == "tactical":
        square = aimed_at(lesson.root, lesson.lost)
        if square is None:
            square = falls(lesson.root, lesson.lost)
        if square is not None:
            return standing(after(lesson.root, (lesson.played,)), square)
    return None


def _before(lesson: Lesson, target: Standing | None) -> Standing | None:
    """The same piece before the played move, if it stood there already."""
    if target is None or lesson.root.color_at(target[1]) != lesson.root.turn:
        return None
    return target if lesson.root.piece_type_at(target[1]) == target[0] else None


def _stops(lesson: Lesson, move: chess.Move) -> Job | None:
    """The move takes away what the opponent wanted to do."""
    if len(lesson.played_line) < 2:
        return None
    root, reply = lesson.root, lesson.played_line[1]
    there = after(root, (move,))
    attackers = [reply.from_square]
    if lesson.left and lesson.why == "left":
        attackers.append(lesson.left.move.from_square)
    if lesson.answer and lesson.why in ("answer", "mate threat", "exposed"):
        attackers.append(lesson.answer.move.from_square)
    if move.to_square in attackers and root.is_capture(move):
        return Job("removes", {"gone": at(*standing(root, move.to_square))})
    if there.is_check() and not there.is_legal(reply) and not root.gives_check(lesson.played):
        return Job("gives no time", {})
    if lesson.why == "piece" and there.is_legal(reply) and not there.gives_check(reply):
        if after(root, (lesson.played,)).gives_check(reply):
            kind = standing(there, reply.from_square)[0]
            return Job("no check", {"piece": at(kind, reply.to_square)})
    target = _before(lesson, target_of(lesson))
    if target and move.from_square == target[1]:
        safe = not any(
            wins(there, capture)
            for capture in there.generate_legal_captures(to_mask=chess.BB_SQUARES[move.to_square])
        )
        return Job("moves away", {}) if safe and not root.is_capture(move) else None
    if found := _blocks(lesson, move, reply, target):
        return found
    line = line_of(lesson, move)
    if len(line) > 1 and line[1].to_square == move.to_square:
        return None  # it is taken at once, so it guards nothing
    if target and target[1] in there.attacks(move.to_square):
        if target[1] not in root.attacks(move.from_square) and not _also_guards(lesson, target[1]):
            return Job("now guards", {"guarded": f"your {at(*target)}"})
    if lost := _lost_next(lesson):
        if lost[1] in there.attacks(move.to_square) and move.from_square != lost[1]:
            if lost[1] not in root.attacks(move.from_square):
                return Job("now guards", {"guarded": f"your {at(*lost)}"})
    if lesson.why != "left" and reply.to_square in there.attacks(move.to_square):
        foe = to_move(there, not root.turn)
        if foe.is_legal(reply) and static_exchange(foe, reply) < 0:
            if static_exchange(to_move(root, not root.turn), reply) >= 0:
                return Job("now guards", {"guarded": chess.square_name(reply.to_square)})
    return None


def _also_guards(lesson: Lesson, square: chess.Square) -> bool:
    """Whether the played move guards this square too, so it can't be the difference."""
    played = lesson.played
    return square in after(lesson.root, (played,)).attacks(played.to_square)


def _lost_next(lesson: Lesson) -> Standing | None:
    """What the opponent takes after chasing a piece away."""
    line = lesson.played_line
    if lesson.why != "answer" or len(line) < 4 or not wins(after(lesson.root, line[:3]), line[3]):
        return None
    piece = standing(after(lesson.root, line[:3]), line[3].to_square)
    return _before(lesson, piece)


def _blocks(
    lesson: Lesson, move: chess.Move, reply: chess.Move, target: Standing | None
) -> Job | None:
    """The moved piece stands in the way of the reply or of the capture that it prepares."""
    root = lesson.root
    paths = [reply]
    if lesson.answer and lesson.why in ("answer", "mate threat", "exposed"):
        paths.append(lesson.answer.move)
    if target:
        now = after(root, lesson.played_line[:2])
        paths += (
            chess.Move(start, target[1])
            for start in now.attackers(not root.turn, target[1])
            if now.piece_type_at(start) in SLIDERS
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


def _makes_room(lesson: Lesson, move: chess.Move) -> Job | None:
    """After the same reply, the attacked piece has a safe square that it lacks otherwise."""
    replay, target = _replay(lesson, move), _before(lesson, target_of(lesson))
    if len(replay) < 3 or target is None or move.from_square == target[1]:
        return None
    if not trapped(after(lesson.root, lesson.played_line[:2]), target[1]):
        return None
    there = after(lesson.root, replay[:2])
    if there.piece_type_at(target[1]) != target[0] or replay[2] not in free_squares(
        there, target[1]
    ):
        return None
    facts = {"piece": at(*target), "square": chess.square_name(replay[2].to_square)}
    return Job("makes room", facts, (replay[2].to_square,))


def _punishes(lesson: Lesson, move: chess.Move) -> Job | None:
    """After the same reply the player wins something that the played move doesn't win."""
    replay = _replay(lesson, move)
    if len(replay) < 3:
        return None
    there, played = after(lesson.root, replay[:2]), after(lesson.root, lesson.played_line[:2])
    capture = replay[2]
    if not wins(there, capture) or wins(played, capture):
        return None
    return Job("punishes", {"capture": move_words(there, capture, lesson.root.turn)})


def _fewer(lesson: Lesson, move: chess.Move) -> Job | None:
    """The reply attacks two pieces after the played move, and one or none after this one."""
    replay = _replay(lesson, move)
    if not replay:
        return None
    square = replay[1].to_square
    both = forked(after(lesson.root, lesson.played_line[:1]), replay[1])
    there = after(lesson.root, replay[:2])
    left = attacked(there, square, king=True)
    if len(both) < 2 or len(left) > 1:
        return None
    piece = at(*standing(there, square))
    if len(there.attacks(square) & there.occupied_co[lesson.root.turn]) != len(left):
        return None  # it attacks something else there too
    if not left:
        return Job("attacks nothing", {"piece": piece})
    name = "king" if left[0][0] == chess.KING else at(*left[0])
    return Job("attacks only", {"piece": piece, "target": f"your {name}"})


def _direct(lesson: Lesson, move: chess.Move) -> Job | None:
    """The chased piece reaches the same square without the detour."""
    moves = detour(lesson.root, lesson.played_line, move) if lesson.why == "answer" else 0
    if moves < 2:
        return None
    piece = lesson.root.piece_type_at(move.from_square)
    assert piece is not None
    return Job("direct", {"piece": chess.piece_name(piece)})


def _stays_safe(lesson: Lesson, move: chess.Move) -> Job | None:
    """The reply attacks the piece on its new square, and doesn't where it stood."""
    start = lesson.played.from_square
    if lesson.why in ("into", "took"):
        there = after(lesson.root, (move,))  # the reply was the capture of this piece
    else:
        replay, target = _replay(lesson, move), target_of(lesson)
        if not replay or target is None or target[1] != lesson.played.to_square:
            return None
        there = after(lesson.root, replay[:2])
    if move.from_square == start or there.color_at(start) != lesson.root.turn:
        return None
    foe = to_move(there, not lesson.root.turn)
    if any(wins(foe, m) for m in foe.generate_legal_captures(to_mask=chess.BB_SQUARES[start])):
        return None
    return Job("stays safe", {"piece": at(*standing(lesson.root, start))})


def _hits(lesson: Lesson, move: chess.Move) -> Job | None:
    """What the move attacks or takes."""
    root, line = lesson.root, line_of(lesson, move)
    there = after(root, (move,))
    taken = len(line) > 1 and line[1].to_square == move.to_square
    targets = [] if taken else [p for p in attacked(there, move.to_square) if p[0] != chess.PAWN]
    if len(targets) > 1:
        both = f"the {at(*targets[0])} and the {at(*targets[1])}"
        return Job("attacks both", {"targets": both}, (targets[0][1], targets[1][1]))
    if targets:
        prey = targets[0]
        leaves = (
            len(line) > 1
            and line[1].from_square == prey[1]
            and not there.is_capture(line[1])
            and not there.gives_check(line[1])
        )
        key = "attacks and gains time" if leaves else "attacks"
        if key == "attacks" and lesson.why in ("left", "exposed"):
            return None  # that doesn't help the piece in danger
        return Job(key, {"target": f"the {at(*prey)}"}, (prey[1],))
    kind = root.piece_type_at(move.from_square)
    if root.is_capture(move) and not root.is_en_passant(move):
        assert kind is not None
        other = standing(root, move.to_square)
        target = target_of(lesson) if allows(lesson) else None
        enough = target is None or VALUES[other[0]] >= VALUES[target[0]]
        if root.is_capture(lesson.played) and lesson.played.to_square == move.to_square:
            return None  # the played move takes it too
        whole = static_exchange(root, move) >= VALUES[other[0]]  # nothing worth it is given back
        if whole and tempting(lesson, move) is None and enough:
            return Job("wins it", {"prize": chess.piece_name(other[0])})
        if allows(lesson) and not _is_gone(lesson):
            return None
        if taken and VALUES[kind] == VALUES[other[0]]:
            return Job("trades", {"yours": chess.piece_name(kind), "theirs": at(*other)})
    return None


def _helps(lesson: Lesson, move: chess.Move) -> Job | None:
    """What the move does for the player's other pieces, and the played one doesn't."""
    root = lesson.root
    there, kind = after(root, (move,)), root.piece_type_at(move.from_square)
    if root.is_castling(move):
        return None if root.is_castling(lesson.played) else Job("castles", {})
    if lesson.why in ("left", "exposed"):
        return None  # the piece in danger comes first
    home = HOME[root.turn]
    if lesson.why in ("took", "into") and kind in MINORS and not root.is_capture(move):
        if chess.BB_SQUARES[move.from_square] & home and not (
            chess.BB_SQUARES[lesson.played.from_square] & home
        ):
            return Job("develops", {})
    if kind == chess.PAWN:
        for square in chess.SquareSet(root.occupied_co[root.turn] & home):
            if root.piece_type_at(square) != chess.BISHOP:
                continue
            if not root.attacks(square) & ~root.occupied_co[root.turn]:
                if len(there.attacks(square)) - len(root.attacks(square)) >= OPENS:
                    return Job("opens way", {"bishop": at(chess.BISHOP, square)})
    return None


def line_of(lesson: Lesson, move: chess.Move) -> tuple[chess.Move, ...]:
    lines = (lesson.best_line, *lesson.others)
    return next((line for line in lines if line[0] == move), (move,))


def tempting(lesson: Lesson, move: chess.Move) -> Line | None:
    """The line after the capture that makes this move look like a blunder."""
    return next((line for line in lesson.tempting if line.moves[0] == move), None)


def question(lesson: Lesson) -> tuple[str, dict[str, str]] | None:
    """What a beginner asks next about the opponent's reply, if the board has the answer."""
    if len(lesson.played_line) < 2 or not (allows(lesson) or lesson.why == "escaped"):
        return None
    root, reply = lesson.root, lesson.played_line[1]
    if lesson.undone and lesson.why == "undone" and lesson.undone.what == "lines":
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
    why, root = lesson.why, lesson.root
    if why is None or why == "motif":
        return None
    if why == "mate":
        if lesson.kind != "tactical":
            return "checks"
        found = job(lesson, lesson.best)
        return "save" if found and found.key == "attacks both" else "king"
    if why == "undone" and lesson.undone:
        if lesson.undone.what == "guard" and _shields(root, lesson.played.from_square):
            return "king pawn"
        return {"guard": "guarding", "lines": "other piece"}.get(lesson.undone.what, "behind")
    if why == "left":
        return "take first" if root.is_capture(lesson.best) else "danger"
    if why == "escaped":
        if lesson.played_line[1].to_square == lesson.played.to_square:
            return "trade"
        return "take first" if lesson.danger else "captures"
    if why in ("answer", "exposed") or (why == "material" and lesson.kind == "tactical"):
        return _attack_habit(lesson)
    if why == "material":
        if root.is_capture(lesson.best):
            return "captures"
        return "checks" if root.gives_check(lesson.best) else "reply"
    return HABITS[why]


def _shields(root: chess.Board, square: chess.Square) -> bool:
    """Whether a pawn on this square stands right in front of its king."""
    king = root.king(root.turn)
    return (
        king is not None
        and root.piece_type_at(square) == chess.PAWN
        and chess.square_distance(king, square) == 1
    )


def _attack_habit(lesson: Lesson) -> str:
    """The habit that would have shown the opponent's reply."""
    root, reply = lesson.root, lesson.played_line[1]
    now, there = after(root, (lesson.played,)), after(root, lesson.played_line[:2])
    target = target_of(lesson)
    if now.is_capture(reply):
        if reply.to_square != lesson.played.to_square:
            return "take first" if root.is_capture(lesson.best) else "danger"
        return "trade" if root.is_capture(lesson.played) else "count"
    if len(forked(now, reply)) > 1:
        return "two pieces"
    if target and reply.to_square not in there.attackers(not root.turn, target[1]):
        return "uncovers"
    if target and target[0] != chess.PAWN and trapped(there, target[1]):
        return "safe square"
    if now.piece_type_at(reply.from_square) == chess.PAWN:
        return "pawn push"
    wanted = idea(lesson)
    if target and target[1] == lesson.played.to_square:
        return "easy threat" if wanted else "new square"
    return "got away" if wanted and wanted[1][1] == reply.from_square else "danger"


HABITS = {
    "mate threat": "king",
    "check": "check",
    "early": "early",
    "took": "protected",
    "into": "count",
    "piece": "other piece",
    "wrong piece": "two things",
    "only guard": "only guard",
    "trade": "trade",
    "threat": "reply",
}
