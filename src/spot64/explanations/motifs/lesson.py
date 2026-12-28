"""One lesson for one move: what it cost, what to play instead, and the reason.

The reason is the first of these that the lines show (`Why`):

1. a mate, allowed or missed;
2. a threat of mate that the played move allows;
3. a piece that was under attack before the move and stays there;
4. a check that the opponent blocks with an attack;
5. something that the moved piece did where it stood (`change.py`);
6. a capture that works only later, after the best move;
7. a protected piece that the played move takes, or a square where its piece is lost;
8. another piece that should have taken;
9. the only guard of a piece, which the best move takes;
10. material, won or lost;
11. what the opponent's reply to the played move threatens;
12. a trade that puts the opponent's piece on a better square;
13. a piece that the best move takes, and that gets away;
14. what the best move threatens;
15. a motif that is on the board after one of the two moves and not after the other.

What the played move allows is a reason only if no good move allows it too, and what the best move
does only if every good move does it. Without that test the coach named whatever the best move
happened to attack. A motif is the weakest reason, so it has to pass more tests (`_own`, `_themes`).

Pure: the caller searches the lines (`search.py`) and this module starts no engine.
"""

# The motif rules carry no type hints.
# mypy: disable-error-code="no-untyped-call"

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import chess

from spot64.explanations.motifs.change import (
    Standing,
    Undone,
    attacked,
    attacker,
    check_answered,
    escapes,
    hits_back,
    lost_guard,
    only_guard,
    opened_line,
    opens_lines,
    other_piece,
    played_later,
    played_next,
    reply_hits,
    still_works,
    takes_protected,
    to_move,
    too_early,
    walks_into,
    wins,
)
from spot64.explanations.motifs.commonness import SIDES_WITH_MOTIF
from spot64.explanations.motifs.lines import (
    COUNTED,
    FORCED_MATE,
    GOOD,
    OFFERED,
    Line,
    Lines,
    after,
    decided,
    is_mistake,
)
from spot64.explanations.motifs.material import balance, exchange, gain, proof
from spot64.explanations.motifs.motif_rules import NAMES as POSITIONAL
from spot64.explanations.motifs.motif_rules import Hit, View, names
from spot64.explanations.motifs.tactic_rules import NAMES as TACTICAL
from spot64.explanations.motifs.tactic_rules import classify
from spot64.explanations.motifs.threats import Threat, read_threat
from spot64.explanations.motifs.wording import NAMED, motif

PLIES = 2  # compare the boards after the move and the reply
SHOWN = 6  # half-moves of a line in which tactics are named
SAME = 0.02  # of the chance to win: doing nothing is as good as the played move
MATES = 3  # moves; a beginner can't see a longer mate coming
# Motifs that weigh one thing against another: 2 to 4 compare a knight and a bishop, the others
# judge the whole position. A player can't see that on the board, so no lesson names them.
JUDGEMENT = {2, 3, 4, *range(91, 101), *range(106, 116)}

UNPROTECTED = {1, 2}  # tactics about how well one piece is protected

type Kind = Literal["fine", "missed tactic", "tactical", "positional"]
type Why = Literal[
    "mate",
    "mate threat",
    "left",
    "undone",
    "check",
    "early",
    "took",
    "into",
    "piece",
    "only guard",
    "material",
    "answer",
    "trade",
    "escaped",
    "threat",
    "motif",
]
type MotifKey = tuple[int, bool]


@dataclass(frozen=True)
class Motif:
    number: int
    name: str
    yours: bool
    squares: str
    rank: tuple[int, ...] = ()  # the motif with the lowest rank gives the reason


@dataclass(frozen=True)
class Lesson:
    """The checked facts about one move. `telling.py` puts them into words."""

    root: chess.Board
    kind: Kind
    why: Why | None  # the reason that the lesson gives; no reason is better than a wrong one
    decided: Literal["lost", "won"] | None  # the game, before the move
    played: chess.Move
    best: chess.Move
    win_best: float  # the player's chance to win after the best move, from 0 to 1
    win_played: float
    score_best: int
    score_played: int
    best_line: tuple[chess.Move, ...]
    played_line: tuple[chess.Move, ...]
    won: tuple[chess.Move, ...]  # the start of the best line that shows what it wins
    lost: tuple[chess.Move, ...]  # the start of the played line that shows what it loses
    # The opponent's piece that gave check before the move, or attacked the piece that moved.
    danger: tuple[Standing, Standing] | None
    left: Threat | None  # of the opponent before the move, on a piece that the reply takes
    undone: Undone | None
    blocked: Standing | None  # attacked by the piece that blocks the check of the played move
    early: bool  # the played capture works after the best move, and not before it
    guard: tuple[Standing, Standing] | None  # that the best move takes, and what it guarded alone
    trade: tuple[Standing, Standing] | None  # what took back, and what it attacks from there
    escaped: Standing | None  # what the best move takes and the reply saves
    late: bool  # the best move comes later in the played line
    threat: Threat | None  # of the best move, if the played move has none
    answer: Threat | None  # of the opponent's reply, if it threatens nothing after a good move
    others: tuple[tuple[chess.Move, ...], ...]  # lines of the other good moves that it offers
    tactics: tuple[Motif, ...]
    # What the opponent has only after the played move, and what is yours only after the best move.
    # The first one is the reason.
    reasons: tuple[Motif, ...]


def _present(motif: Hit, hits: Sequence[Hit]) -> bool:
    """The same motif for the same side, on at least one of the same squares."""
    return any(
        hit.number == motif.number
        and hit.side == motif.side
        and (not motif.focus or not hit.focus or bool(motif.focus & hit.focus))
        for hit in hits
    )


def _own(
    root: chess.Board,
    moves: Sequence[chess.Move],
    other: Sequence[chess.Move],
    player: chess.Color,
) -> tuple[Motif, ...]:
    """Motifs on the board after the reply, two half-moves later and at the end of the line.

    A motif that the other line's board shows too, after its reply or at its end, is no difference
    between the two moves.

    One of the two moves must have made it, on a square that they touch. Their rank puts first what
    the line's first move changed, then what is nearest to the two moves, then what is rarest on
    real boards.
    """
    before, at_once, now, later, end = (
        tuple(View(after(root, moves[:plies])).hits())
        for plies in (0, 1, PLIES, PLIES + 2, COUNTED)
    )
    shared = {
        (hit.number, hit.side)
        for plies in (PLIES, COUNTED)
        for hit in View(after(root, other[:plies])).hits()
    }
    touched = chess.SquareSet({moves[0].from_square, *(m.to_square for m in moves[:PLIES])})
    found: dict[MotifKey, Motif] = {}
    for hit in now:
        key = (hit.number, hit.side)
        if key in shared or key in found or hit.number in JUDGEMENT:
            continue
        if not (_present(hit, later) and _present(hit, end)):
            continue
        # A rook that moves along its open file has nothing new.
        if any((was.number, was.side) == key for was in before) or not touched & hit.focus:
            continue
        found[key] = Motif(
            hit.number,
            POSITIONAL[hit.number],
            hit.side == player,
            names(hit.focus),
            rank=(
                int(not _present(hit, at_once)),
                -len(touched & hit.focus),
                SIDES_WITH_MOTIF.get(hit.number, 0),
            ),
        )
    return tuple(found.values())


def _tactics(
    root: chess.Board, moves: Sequence[chess.Move], shown: Sequence[chess.Move], *, decision: int
) -> tuple[Motif, ...]:
    """Tactics that explain a piece that the line's `decision`-th move wins.

    `shown` are the moves up to the point where the material is won. A fork or a pin explains
    only a capture that comes after it. That a piece had too little protection explains only the
    capture that the move makes itself, when nothing follows.
    """
    boards = [root.copy()]
    for move in moves[:SHOWN]:
        boards.append(after(boards[-1], (move,)))
    start = boards[decision]
    # Where each captured piece stood before the move that starts the tactic.
    stood = {square: square for square in chess.SquareSet(start.occupied_co[not start.turn])}
    board, at_once, later = start.copy(), chess.SquareSet(), chess.SquareSet()
    for move in shown[decision:]:
        if board.turn == start.turn:
            if board.is_capture(move) and move.to_square in stood:
                (at_once if board.ply() == start.ply() else later).add(stood.pop(move.to_square))
        elif move.from_square in stood:
            stood[move.to_square] = stood.pop(move.from_square)
        board.push(move)
    return tuple(
        Motif(event.number, TACTICAL[event.number], event.side == root.turn, names(event.focus))
        for event in classify(boards)
        if event.decision == decision
        and event.status != "potential"
        and event.side == start.turn
        and (at_once if event.number in UNPROTECTED else later) & event.focus
        and (event.number not in UNPROTECTED or len(shown) == decision + 1)
    )


def _targets(root: chess.Board, line: Sequence[chess.Move]) -> list[Standing]:
    """The pieces that the first move attacks, unless it is taken at once."""
    if len(line) > 1 and line[1].to_square == line[0].to_square:
        return []
    found = attacked(after(root, line[:1]), line[0].to_square)
    return [piece for piece in found if piece[0] != chess.PAWN]


def good_others(lines: Lines, played: chess.Move) -> tuple[tuple[chess.Move, ...], ...]:
    """The other moves that are about as good as the best one, best first."""
    top = max((line.win for line in lines.choices), default=0.0)
    mates = any(line.score >= FORCED_MATE for line in lines.choices)
    return tuple(
        line.moves
        for line in lines.choices
        if line.moves[0] not in (played, lines.best.moves[0])
        and top - line.win <= GOOD
        and (line.score >= FORCED_MATE or not mates)
    )


def describe(root: chess.Board, line: Sequence[chess.Move], reason: Motif) -> tuple[str, str]:
    """What the side with the motif has after the move and the reply, and why it matters."""
    side = root.turn if reason.yours else not root.turn
    squares = chess.SquareSet(chess.parse_square(name) for name in reason.squares.split())
    return motif(reason.number, after(root, line[:PLIES]), squares, side, root.turn)


def _themes(
    root: chess.Board,
    played_line: Sequence[chess.Move],
    best_line: Sequence[chess.Move],
    others: Sequence[Sequence[chess.Move]],
) -> tuple[Motif, ...]:
    """The motifs that can be the reason, the best one first.

    Each names a piece and its square, and every other good move changes it too. Without another
    good move nothing shows that it matters.
    """
    if not others:
        return ()
    player = root.turn
    found = [
        (reason, line)
        for line, other, yours in (
            (played_line, best_line, False),
            (best_line, played_line, True),
        )
        for reason in _own(root, line, other, player)
        if reason.yours == yours
    ]
    good = [
        {(hit.number, hit.side) for hit in View(after(root, line[:PLIES])).hits()}
        for line in (others if found else ())
    ]
    passed = (
        reason
        for reason, line in found
        if all(
            reason.yours == ((reason.number, player if reason.yours else not player) in there)
            for there in good
        )
        and NAMED.search(" ".join(describe(root, line, reason)))
    )
    return tuple(sorted(passed, key=lambda m: (m.rank, m.number, m.yours)))


def _left(
    root: chess.Board,
    lines: Lines,
    played_line: Sequence[chess.Move],
    good: Sequence[chess.Move],
) -> Threat | None:
    """The opponent's threat before the move, if every good move deals with it at once.

    The opponent can carry it out with the reply or one move later.
    """
    threat = read_threat(root, lines.before)
    if threat is None or threat.target is None or len(played_line) < PLIES:
        return None
    square, played = threat.move.to_square, played_line[0]
    if square in (played.from_square, played.to_square):
        return None
    for i, move in enumerate(played_line[: PLIES + 2]):
        if i % 2 and move.to_square == square:
            break
        if square in (move.from_square, move.to_square):
            return None  # it has left, or something else stands there
    else:
        return None
    if i > 1 and not wins(after(root, played_line[:i]), played_line[i]):
        return None
    if i > 1 or threat.target[0] == chess.PAWN:
        return None if any(_still_threatens(root, move, threat) for move in good) else threat
    best = good[0]
    return (
        threat if best.from_square == square or best.to_square == threat.move.from_square else None
    )


def _still_threatens(root: chess.Board, move: chess.Move, threat: Threat) -> bool:
    return wins(to_move(after(root, (move,)), not root.turn), threat.move)


def _material_counts(
    root: chess.Board,
    kind: Kind,
    played_line: Sequence[chess.Move],
    others: Sequence[Sequence[chess.Move]],
) -> bool:
    """Whether no other good move loses as much, or every one of them wins something too."""
    if kind == "tactical":
        lost = gain(root, played_line, root.turn)
        return all(gain(root, line, root.turn) > lost for line in others)
    return kind == "missed tactic" and all(gain(root, line, root.turn) >= 1 for line in others)


def _answer(
    root: chess.Board,
    lines: Lines,
    played_line: Sequence[chess.Move],
    good: Sequence[chess.Move],
) -> Threat | None:
    """What the reply to the played move threatens, if it threatens that after no good move."""
    threat = read_threat(after(root, played_line[:PLIES]), lines.answer_played)
    if threat is None or (threat.mate or 0) > MATES:
        return None
    if not threat.beats(read_threat(after(root, lines.best.moves[:PLIES]), lines.answer_best)):
        return None
    played, reply = played_line[:PLIES]
    if len(played_line) > PLIES and played_line[PLIES].to_square == reply.to_square:
        return None  # the piece that attacks is taken
    takes = after(root, (played,)).is_capture(reply)
    if takes and threat.target and threat.target[0] == chess.PAWN:
        return None  # the capture is the point, not the next pawn
    if any(still_works(root, move, played, reply, threat) for move in good):
        return None
    if _was_there(root, reply, threat):
        return None
    if not threat.mate and _no_worse_than_passing(root, lines, reply, 1 - lines.reply.win):
        return None
    return threat


def _was_there(root: chess.Board, reply: chess.Move, threat: Threat) -> bool:
    """Whether the same piece attacked the same target before the move."""
    if threat.mate or threat.target is None:
        return False
    start = threat.move.from_square
    start = reply.from_square if start == reply.to_square else start
    return threat.target[1] in root.attacks(start) and root.color_at(start) != root.turn


def _no_worse_than_passing(
    root: chess.Board, lines: Lines, reply: chess.Move, win_played: float
) -> bool:
    """Whether doing nothing costs the player as much, without this reply.

    Then what the reply does isn't the reason: the player had to do something, and the played move
    didn't. A piece that was in danger already makes doing nothing bad for another reason.
    """
    before = lines.before
    if before is None or not before.moves or before.moves[0] == reply:
        return False
    return 1 - before.win <= win_played + SAME and read_threat(root, before) is None


def _threat(
    root: chess.Board,
    lines: Lines,
    played: chess.Move,
    best_line: Sequence[chess.Move],
    good: Sequence[chess.Move],
) -> Threat | None:
    """What the best move threatens, if the played move threatens nothing.

    Every other good move has to attack the same piece. It has to move away, without a capture or a
    check: an attack that the opponent can ignore gains nothing.
    """
    threat = read_threat(after(root, best_line[:1]), lines.threat_best)
    if threat is None or read_threat(after(root, (played,)), lines.threat_played):
        return None
    if threat.target is None:
        return None if len(good) > 1 else threat
    for move in good[1:]:
        if threat.target not in attacked(after(root, (move,)), move.to_square):
            return None
    if len(best_line) < PLIES or best_line[1].from_square != threat.target[1]:
        return None
    board = after(root, best_line[:1])
    return None if board.is_capture(best_line[1]) or board.gives_check(best_line[1]) else threat


def kind_of(
    root: chess.Board,
    played: chess.Move,
    best: Line,
    reply: Line,
    defences: Sequence[Sequence[chess.Move]] = (),
    escapes: Sequence[Sequence[chess.Move]] = (),
) -> Kind:
    """Whether mate or material explains the move.

    `defences` are the best line and the ones after other good replies to the best move. The best
    move wins something only if it does in each of them, and the played move loses something only
    if it does in each of `escapes`.
    """
    if not is_mistake(played, best, reply) or decided(best, reply):
        return "fine"
    if -reply.score <= -FORCED_MATE:
        return "tactical"
    if best.score >= FORCED_MATE:
        return "missed tactic"
    player, best_line, played_line = root.turn, best.moves, (played, *reply.moves)
    # Material is the reason only if the other line hasn't the same after as many moves.
    for line in escapes or (played_line,):
        lost, in_time = gain(root, line, player), len(proof(root, tuple(line), player))
        if lost > -1 or lost >= gain(root, best_line, player, in_time):
            break
    else:
        return "tactical"
    for line in defences or (best_line,):
        won, in_time = gain(root, line, player), len(proof(root, tuple(line), player))
        if won < 1 or won <= gain(root, played_line, player, in_time):
            return "positional"
    return "missed tactic"


def _danger(root: chess.Board, played: chess.Move) -> tuple[Standing, Standing] | None:
    """What the player had to deal with: a check, or an attack on the piece that then moved."""
    king = root.king(root.turn)
    if root.is_check() and king is not None:
        return attacker(root, king), (chess.KING, king)
    piece = root.piece_type_at(played.from_square)
    if piece in (None, chess.PAWN, chess.KING):
        return None
    for square in root.attackers(not root.turn, played.from_square):
        target = next((t for t in attacked(root, square) if t[1] == played.from_square), None)
        if target:
            return attacker(root, played.from_square), target
    return None


def _undone(
    root: chess.Board,
    played_line: Sequence[chess.Move],
    good: Sequence[chess.Move],
    lost_line: Sequence[chess.Move],
    kind: Kind,
    answer: Threat | None,
) -> Undone | None:
    """What the moved piece did where it stood, if the lines show that the opponent uses it."""
    played = played_line[0]
    shown = lost_line if kind == "tactical" else played_line[:PLIES]
    if found := lost_guard(root, played, good, shown, answer):
        return found
    lost = kind == "tactical"
    found = opened_line(root, played, good, played_line, answer, lost=lost)
    if found and (found.what == "line" or not lost):
        return found
    return opens_lines(root, played, good[0]) if kind == "positional" and len(good) == 1 else None


def explain_move(root: chess.Board, played: chess.Move, lines: Lines) -> Lesson:
    """The lesson for `played` on `root`."""
    player, best, reply = root.turn, lines.best, lines.reply
    best_line, played_line = best.moves, (played, *reply.moves)
    win_best, win_played = best.win, best.win if best_line[0] == played else 1 - reply.win
    kind = kind_of(root, played, best, reply, lines.defences, lines.escapes)
    if kind == "missed tactic" and lines.defences:
        best_line = min(lines.defences, key=lambda line: gain(root, line, player))
    if kind == "tactical" and lines.escapes:
        played_line = max(lines.escapes, key=lambda line: gain(root, line, player))
    others = good_others(lines, played) if kind != "fine" else ()
    if kind == "missed tactic" and best.score < FORCED_MATE:
        # A win that another good move doesn't share isn't what matters here.
        if not _material_counts(root, kind, played_line, others):
            kind, best_line = "positional", best.moves
    gain_best, gain_played = gain(root, best_line, player), gain(root, played_line, player)
    won_line = proof(root, best_line, player)
    lost_line = proof(root, played_line, player)
    good = (best_line[0], *(line[0] for line in others))
    tactics: tuple[Motif, ...] = ()
    if kind == "tactical":
        tactics = _tactics(root, played_line, lost_line, decision=1)
    elif kind == "missed tactic":
        tactics = _tactics(root, best_line, won_line, decision=0)
    left = undone = blocked = threat = answer = guard = trade = escaped = None
    took = into = False
    answered = played_line[1] if len(played_line) > 1 else None
    early = kind != "fine" and (
        too_early(root, played, best_line[0])
        or (played_next(root, best_line, played) and takes_protected(root, played, answered))
    )
    # A lesson must not hide that the played move wins more. A pawn at the end of a line is no proof
    # against a threat, but it is against a motif.
    if kind in ("tactical", "positional") and gain_played - gain_best <= 1:
        left = _left(root, lines, played_line, good)
        answer = _answer(root, lines, played_line, good)
        undone = _undone(root, played_line, good, lost_line, kind, answer)
        blocked = check_answered(root, played, answered)
        threat = _threat(root, lines, played, best_line, good)
        trade = hits_back(root, played_line, good) if kind == "positional" else None
        escaped = escapes(root, played_line, good) if kind == "positional" else None
    counts = _material_counts(root, kind, played_line, others)
    if kind == "tactical" and counts:
        first = balance(root, exchange(root, played_line, player), player) <= -1
        took = first and takes_protected(root, played, answered)
        into = first and walks_into(root, played, answered)
    elif kind == "missed tactic" and counts and not others:
        guard = only_guard(root, won_line)
    other = (
        kind != "fine"
        and gain_played - gain_best <= 1
        and other_piece(root, played, good)
        # Something has to show why it matters which piece takes.
        and (reply_hits(root, played_line) or bool(_targets(root, best_line)))
    )
    reasons: tuple[Motif, ...] = ()
    concrete = left or undone or blocked or early or threat or answer or trade or escaped or other
    if kind == "positional" and not concrete and gain_played <= gain_best:
        reasons = _themes(root, played_line, best_line, others)
    found: tuple[tuple[Why, object], ...] = (
        ("mate", max(best.score, reply.score) >= FORCED_MATE),
        ("mate threat", answer and answer.mate),
        ("left", left),
        ("check", blocked),
        ("undone", undone),
        ("early", early),
        ("took", took),
        ("into", into),
        ("piece", other),
        ("only guard", guard),
        ("material", counts),
        ("answer", answer),
        ("trade", trade),
        ("escaped", escaped),
        ("threat", threat),
        ("motif", reasons),
    )
    return Lesson(
        root=root.copy(),
        kind=kind,
        why=None if kind == "fine" else next((why for why, fact in found if fact), None),
        decided=decided(best, reply),
        played=played,
        best=best_line[0],
        win_best=win_best,
        win_played=win_played,
        score_best=best.score,
        score_played=-reply.score,
        best_line=best_line,
        played_line=played_line,
        won=won_line,
        lost=lost_line,
        danger=None if kind == "fine" else _danger(root, played),
        left=left,
        undone=undone,
        blocked=blocked,
        early=early,
        guard=guard,
        trade=trade,
        escaped=escaped,
        late=played_later(played_line, best_line[0]),
        threat=threat,
        answer=answer,
        others=tuple(
            line.moves
            for line in lines.offers
            if best.win - line.win <= OFFERED
            # The longer search can show that this move loses the same, or doesn't win it.
            and (
                kind == "positional"
                or line.score >= FORCED_MATE
                or _material_counts(root, kind, played_line, (line.moves,))
            )
        ),
        tactics=tactics,
        reasons=reasons,
    )
