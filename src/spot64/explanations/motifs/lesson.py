"""One lesson for one move: what it cost, what to play instead, and the reason.

The reason is the first of these that the lines show:

1. mate or material, won or lost;
2. a piece that was under attack before the move, if the best move deals with it and the reply to
   the played move takes it;
3. what the best move threatens, if the played move threatens nothing;
4. what the opponent's reply to the played move threatens, if the reply to the best move
   threatens nothing or less;
5. a motif that is on the board after one of the two moves and not after the other.

A motif is the weakest reason, so it has to pass more tests (`_own`, `_themes`).

Pure: the caller searches the lines (`search.py`) and this module starts no engine.
"""

# The motif rules carry no type hints.
# mypy: disable-error-code="no-untyped-call"

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import chess

from spot64.explanations.motifs.commonness import SIDES_WITH_MOTIF
from spot64.explanations.motifs.lines import (
    COUNTED,
    FORCED_MATE,
    MISTAKE,
    Line,
    Lines,
    after,
    is_mistake,
)
from spot64.explanations.motifs.material import gain, proof
from spot64.explanations.motifs.motif_rules import NAMES as POSITIONAL
from spot64.explanations.motifs.motif_rules import Hit, View, names
from spot64.explanations.motifs.tactic_rules import NAMES as TACTICAL
from spot64.explanations.motifs.tactic_rules import classify
from spot64.explanations.motifs.threats import Threat, read_threat
from spot64.explanations.motifs.wording import SQUARE, motif

DECIDED = 0.15  # with a smaller chance than this, the game is lost
RECOVERS = 0.7  # share of the lost chance to win that another move with the same motif takes back
PLIES = 2  # compare the boards after the move and the reply
OFFERED = 2  # other good moves that a lesson offers
SHOWN = 6  # half-moves of a line in which tactics are named
# Motifs that judge the whole position. The score already says that, so no lesson names them.
JUDGEMENT = {*range(91, 101), *range(106, 116)}

UNPROTECTED = {1, 2}  # tactics about how well one piece is protected

type Kind = Literal["fine", "missed tactic", "tactical", "positional"]
type MotifKey = tuple[int, bool]


@dataclass(frozen=True)
class Motif:
    number: int
    name: str
    yours: bool
    squares: str
    before: bool = False  # it was on the board before the move too
    rank: tuple[int, ...] = ()  # the motif with the lowest rank gives the reason


@dataclass(frozen=True)
class Lesson:
    """The checked facts about one move. `telling.py` puts them into words."""

    root: chess.Board
    kind: Kind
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
    left: Threat | None  # of the opponent before the move, on a piece that the reply takes
    threat: Threat | None  # of the best move, if the played move has none
    answer: Threat | None  # of the opponent's reply, if the reply to the best move has less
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

    Their rank puts first what the line's first move changed, then what was there before the
    reply, then what is nearest to the move and the reply, then what is rarest on real boards.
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
        was_there = _present(hit, before)
        found[key] = Motif(
            hit.number,
            POSITIONAL[hit.number],
            hit.side == player,
            names(hit.focus),
            before=was_there,
            rank=(
                int(was_there),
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
    """Up to two other moves of the first few that are about as good as the best of them."""
    top = max((line.win for line in lines.choices), default=0.0)
    mates = any(line.score >= FORCED_MATE for line in lines.choices)
    return tuple(
        line.moves
        for line in lines.choices
        if line.moves[0] not in (played, lines.best.moves[0])
        and top - line.win < MISTAKE
        and (line.score >= FORCED_MATE or not mates)
    )[:OFFERED]


def _good_boards(
    root: chess.Board, played: chess.Move, lines: Lines, lost: float
) -> tuple[set[MotifKey], ...]:
    """The motifs after each other move that takes back most of the lost chance to win."""
    top = max((line.win for line in lines.choices), default=0.0)
    return tuple(
        {(hit.number, hit.side) for hit in View(after(root, line.moves[:PLIES])).hits()}
        for line in lines.choices
        if line.moves[0] not in (played, lines.best.moves[0])
        and top - line.win <= (1 - RECOVERS) * lost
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
    lines: Lines,
    lost: float,
) -> tuple[Motif, ...]:
    """The motifs that can be the reason, the best one first.

    Each names a piece or a square, and at least one other move that changes it too is a good
    move. If such moves are all bad, the motif isn't what was wrong with the played move; if
    there are none, nothing shows that it was.
    """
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
    good = _good_boards(root, played_line[0], lines, lost) if found else ()
    passed = (
        reason
        for reason, line in found
        if any(
            reason.yours == ((reason.number, player if reason.yours else not player) in there)
            for there in good
        )
        and SQUARE.search(" ".join(describe(root, line, reason)))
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


def kind_of(root: chess.Board, played: chess.Move, best: Line, reply: Line) -> Kind:
    """Whether mate or material explains the move. The two lines alone decide that."""
    if not is_mistake(played, best, reply):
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
    won = gain(root, best_line, player)
    in_time = len(proof(root, best_line, player))
    if won >= 1 and won > gain(root, played_line, player, in_time):
        return "missed tactic"
    return "positional"


def explain_move(root: chess.Board, played: chess.Move, lines: Lines) -> Lesson:
    """The lesson for `played` on `root`."""
    player, best, reply = root.turn, lines.best, lines.reply
    best_line, played_line = best.moves, (played, *reply.moves)
    win_best, win_played = best.win, best.win if best_line[0] == played else 1 - reply.win
    gain_best = gain(root, best_line, player)
    gain_played = gain(root, played_line, player)
    won_line = proof(root, best_line, player)
    lost_line = proof(root, played_line, player)
    kind = kind_of(root, played, best, reply)
    tactics: tuple[Motif, ...] = ()
    if kind == "tactical":
        tactics = _tactics(root, played_line, lost_line, decision=1)
    elif kind == "missed tactic":
        tactics = _tactics(root, best_line, won_line, decision=0)
    threat = read_threat(after(root, best_line[:1]), lines.threat_best)
    if read_threat(after(root, played_line[:1]), lines.threat_played):
        threat = None
    answer = read_threat(after(root, played_line[:PLIES]), lines.answer_played)
    if answer and not answer.beats(read_threat(after(root, best_line[:PLIES]), lines.answer_best)):
        answer = None
    left = None if kind == "missed tactic" else _left(root, lines, played_line)
    # A lesson must not hide that the played move wins more. A pawn at the end of a line is no proof
    # against a threat, but it is against a motif.
    if gain_played - gain_best > 1:
        left = threat = answer = None
    reasons: tuple[Motif, ...] = ()
    concrete = left or threat or answer
    if kind == "positional" and not concrete and gain_played <= gain_best:
        reasons = _themes(root, played_line, best_line, lines, win_best - win_played)
    return Lesson(
        root=root.copy(),
        kind=kind,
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
        left=left,
        threat=threat,
        answer=answer,
        others=_others(lines, played),
        tactics=tactics,
        reasons=reasons,
    )
