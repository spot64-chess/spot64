"""One lesson for one move: what it cost, what to play instead, and the reason.

The reason is the first of these that the lines show (`Why`):

1. a mate, allowed or missed;
2. a threat of mate that the played move allows;
3. a piece that was under attack before the move and stays there;
4. a check that the opponent blocks with an attack;
5. something that the moved piece did where it stood (`change.py`);
6. a capture that works only after the best move;
7. material, won or lost;
8. what the opponent's reply to the played move threatens;
9. what the best move threatens;
10. a motif that is on the board after one of the two moves and not after the other.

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
    blocked_way_out,
    check_answered,
    lost_guard,
    opened_line,
    opens_lines,
    still_works,
    too_early,
)
from spot64.explanations.motifs.commonness import SIDES_WITH_MOTIF
from spot64.explanations.motifs.lines import (
    COUNTED,
    FORCED_MATE,
    GOOD,
    Line,
    Lines,
    after,
    decided,
    is_mistake,
)
from spot64.explanations.motifs.material import gain, proof
from spot64.explanations.motifs.motif_rules import NAMES as POSITIONAL
from spot64.explanations.motifs.motif_rules import Hit, View, names
from spot64.explanations.motifs.tactic_rules import NAMES as TACTICAL
from spot64.explanations.motifs.tactic_rules import classify
from spot64.explanations.motifs.threats import Threat, read_threat
from spot64.explanations.motifs.wording import NAMED, motif

PLIES = 2  # compare the boards after the move and the reply
OFFERED = 2  # other good moves that a lesson offers
SHOWN = 6  # half-moves of a line in which tactics are named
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
    "material",
    "answer",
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
    threat: Threat | None  # of the best move, if the played move has none
    answer: Threat | None  # of the opponent's reply, if it threatens nothing after a good move
    others: tuple[tuple[chess.Move, ...], ...]  # lines of other moves that are about as good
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
        if _present(hit, before) or not touched & hit.focus:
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


def _others(lines: Lines, played: chess.Move) -> tuple[tuple[chess.Move, ...], ...]:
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


def _left(root: chess.Board, lines: Lines, played_line: Sequence[chess.Move]) -> Threat | None:
    """The opponent's threat before the move, if only the best move deals with it at once."""
    threat, best = read_threat(root, lines.before), lines.best.moves[0]
    if threat is None or threat.target is None or len(played_line) < PLIES:
        return None
    square = threat.move.to_square
    taken = (
        played_line[1].to_square
        == square
        not in (
            played_line[0].from_square,
            played_line[0].to_square,
        )
    )
    deals = best.from_square == square or best.to_square == threat.move.from_square
    return threat if taken and deals else None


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
    if any(still_works(root, move, played, reply, threat) for move in good):
        return None
    return threat


def _threat(
    root: chess.Board,
    lines: Lines,
    played: chess.Move,
    best_line: Sequence[chess.Move],
    good: Sequence[chess.Move],
) -> Threat | None:
    """What the best move threatens, if the played move threatens nothing.

    Every other good move has to attack something too. The attacked piece must not get away with a
    capture or a check, and the piece that attacks must not be taken.
    """
    threat = read_threat(after(root, best_line[:1]), lines.threat_best)
    if threat is None or read_threat(after(root, (played,)), lines.threat_played):
        return None
    if not all(attacked(after(root, (move,)), move.to_square) for move in good[1:]):
        return None
    if len(best_line) > 1 and best_line[1].to_square == best_line[0].to_square:
        return None
    if threat.target and len(best_line) > 1 and best_line[1].from_square == threat.target[1]:
        board = after(root, best_line[:1])
        if board.is_capture(best_line[1]) or board.gives_check(best_line[1]):
            return None
    return threat


def kind_of(
    root: chess.Board,
    played: chess.Move,
    best: Line,
    reply: Line,
    defences: Sequence[Sequence[chess.Move]] = (),
) -> Kind:
    """Whether mate or material explains the move.

    `defences` are the best line and the ones after other good replies to the best move. The best
    move wins something only if it does in each of them.
    """
    if not is_mistake(played, best, reply) or decided(best, reply):
        return "fine"
    if -reply.score <= -FORCED_MATE:
        return "tactical"
    if best.score >= FORCED_MATE:
        return "missed tactic"
    player, best_line, played_line = root.turn, best.moves, (played, *reply.moves)
    # Material is the reason only if the other line hasn't the same after as many moves.
    lost = gain(root, played_line, player)
    in_time = len(proof(root, played_line, player))
    if lost <= -1 and lost < gain(root, best_line, player, in_time):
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
    lines: Lines,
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
    if answer and lines.answer_played:
        found = blocked_way_out(root, played, played_line[1], lines.answer_played.moves)
        if found:
            return found
    return opens_lines(root, played, good[0]) if kind == "positional" and len(good) == 1 else None


def explain_move(root: chess.Board, played: chess.Move, lines: Lines) -> Lesson:
    """The lesson for `played` on `root`."""
    player, best, reply = root.turn, lines.best, lines.reply
    best_line, played_line = best.moves, (played, *reply.moves)
    win_best, win_played = best.win, best.win if best_line[0] == played else 1 - reply.win
    kind = kind_of(root, played, best, reply, lines.defences)
    if kind == "missed tactic" and lines.defences:
        best_line = min(lines.defences, key=lambda line: gain(root, line, player))
    gain_best, gain_played = gain(root, best_line, player), gain(root, played_line, player)
    won_line = proof(root, best_line, player)
    lost_line = proof(root, played_line, player)
    others = _others(lines, played) if kind != "fine" else ()
    good = (best_line[0], *(line[0] for line in others))
    tactics: tuple[Motif, ...] = ()
    if kind == "tactical":
        tactics = _tactics(root, played_line, lost_line, decision=1)
    elif kind == "missed tactic":
        tactics = _tactics(root, best_line, won_line, decision=0)
    left = undone = blocked = threat = answer = None
    early = False
    # A lesson must not hide that the played move wins more. A pawn at the end of a line is no proof
    # against a threat, but it is against a motif.
    if kind in ("tactical", "positional") and gain_played - gain_best <= 1:
        left = _left(root, lines, played_line)
        answer = _answer(root, lines, played_line, good)
        undone = _undone(root, played_line, good, lost_line, kind, lines, answer)
        blocked = check_answered(root, played, played_line[1] if len(played_line) > 1 else None)
        early = too_early(root, played, best_line[0])
        threat = _threat(root, lines, played, best_line, good)
    reasons: tuple[Motif, ...] = ()
    concrete = left or undone or blocked or early or threat or answer
    if kind == "positional" and not concrete and gain_played <= gain_best:
        reasons = _themes(root, played_line, best_line, others)
    found: tuple[tuple[Why, object], ...] = (
        ("mate", max(best.score, reply.score) >= FORCED_MATE),
        ("mate threat", answer and answer.mate),
        ("left", left),
        ("check", blocked),
        ("undone", undone),
        ("early", early),
        ("material", _material_counts(root, kind, played_line, others)),
        ("answer", answer),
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
        threat=threat,
        answer=answer,
        others=others[:OFFERED],
        tactics=tactics,
        reasons=reasons,
    )
