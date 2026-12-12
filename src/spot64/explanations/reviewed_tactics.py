"""Tactical readings for groups whose motif map records forks and loose pieces.

Each reading names the pieces and squares that the displayed moves use. A gain
counts only when the material lead it creates, counted from the board the player
sees, still stands on the last ply that the short explanation may cite.
"""

from collections.abc import Callable, Sequence

import chess
from chess import square_name as square

from spot64.explanations.reviewed_proof import IdeaMatch
from spot64.explanations.reviewed_structure_moves import Ply

_VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}


def _balance(board: chess.Board, side: chess.Color) -> int:
    return sum(
        _VALUE.get(piece.piece_type, 0) * (1 if piece.color == side else -1)
        for piece in board.piece_map().values()
    )


def _kept(boards: Sequence[chess.Board], start: int, end: int, side: chess.Color) -> bool:
    """Does the side keep at least a minor piece more from `end` to the last displayed ply?

    The gain counts from the shown board and from `start`, so neither an earlier
    trade in the line nor a recapture at `start` reads as a won piece.
    """
    floor = max(_balance(boards[0], side), _balance(boards[start], side)) + 2
    return all(_balance(board, side) >= floor for board in boards[end:])


def _name(board: chess.Board, at: int) -> str:
    piece = board.piece_at(at)
    assert piece is not None
    return chess.piece_name(piece.piece_type)


def _targets(board: chess.Board, at: int) -> list[int]:
    """Enemy pieces that this piece attacks and could take for profit or with check."""
    piece = board.piece_at(at)
    assert piece is not None
    found = []
    for target in board.attacks(at):
        enemy = board.piece_at(target)
        if enemy is None or enemy.color == piece.color or enemy.piece_type == chess.PAWN:
            continue
        if (
            enemy.piece_type == chess.KING
            or _VALUE[enemy.piece_type] > _VALUE.get(piece.piece_type, 99)
            or not board.attackers(enemy.color, target)
        ):
            found.append(target)
    return found


def _list(board: chess.Board, targets: Sequence[int]) -> str:
    # Name the king first: a check is the threat the opponent must meet.
    targets = sorted(targets, key=lambda t: board.piece_type_at(t) != chess.KING)
    named = [
        "the king"
        if board.piece_type_at(t) == chess.KING
        else f"the {_name(board, t)} on {square(t)}"
        for t in targets
    ]
    return " and ".join(named) if len(named) == 2 else ", ".join(named[:-1]) + " and " + named[-1]


def _take_back(boards: Sequence[chess.Board], index: int) -> str | None:
    reply = Ply(boards, index + 1) if index + 1 < len(boards) else None
    take = Ply(boards, index)
    if reply is None or reply.move.to_square != take.move.to_square:
        return None
    return f"{reply.side} takes back with {reply.san}."


def double_attack(boards: Sequence[chess.Board], favoured: chess.Color) -> IdeaMatch | None:
    """One move attacks two targets; the line shows which one the piece takes or loses."""
    for i in range(1, len(boards) - 1):
        attack = Ply(boards, i)
        at = attack.move.to_square
        targets = _targets(attack.after, at)
        if len(targets) < 2:
            continue
        mover = _name(attack.after, at)
        observation = (
            f"{attack.san} puts {attack.side}’s {mover} on {square(at)}, "
            f"where it attacks {_list(attack.after, targets)}."
        )
        reply = Ply(boards, i + 1)
        if attack.before.turn != favoured:
            # Only the side the engine favours can show a defence that works.
            # A capture taken back at once is an exchange, not a failed attack.
            # A target that takes the attacker back is a trade, not a defence.
            # A recapture on the next ply makes it a trade, not a defence.
            following = reply.following()
            if (
                reply.move.to_square == at
                and reply.move.from_square not in targets
                and not attack.before.is_capture(attack.move)
                and not (
                    following
                    and following.move.to_square == at
                    and following.before.is_capture(following.move)
                )
            ):
                return IdeaMatch(
                    attack.index,
                    reply.index,
                    observation,
                    f"{reply.side} takes the {mover} at once with {reply.san}, "
                    "before it can take anything.",
                )
            continue
        if len(boards) <= i + 2:
            return None
        take = Ply(boards, i + 2)
        target = take.move.to_square
        if (
            take.move.from_square != at
            or target not in targets
            or take.before.piece_at(target) != attack.after.piece_at(target)
            # Count from after the attacking move, so a recapture there is not a gain.
            or not _kept(boards, i, i + 2, favoured)
        ):
            continue
        victim = _name(take.before, target)
        if reply.move.from_square in targets:
            answer = f"{reply.san} moves the {_name(reply.after, reply.move.to_square)}"
        else:
            answer = f"{reply.side} plays {reply.san}"
        back = _take_back(boards, take.index)
        return IdeaMatch(
            attack.index,
            take.index + 1 if back else take.index,
            observation,
            f"{answer}, and the {mover} takes the {victim} with {take.san}.",
            recapture=back,
        )
    return None


def _cover_lost(boards: Sequence[chess.Board], k: int, target: int, name: str) -> str | None:
    """Name how ply `k` took the last defender away from the piece on `target`."""
    earlier = Ply(boards, k)
    piece = earlier.after.piece_at(target)
    if piece is None or earlier.before.piece_at(target) != piece:
        return None
    defenders = earlier.before.attackers(piece.color, target)
    if earlier.before.turn == piece.color and earlier.move.from_square in defenders:
        moved = _name(earlier.after, earlier.move.to_square)
        return (
            f"{earlier.san} takes {earlier.side}’s {moved} away from guarding "
            f"the {name} on {square(target)}."
        )
    gone = earlier.move.to_square
    if earlier.before.turn != piece.color and gone in defenders:
        return (
            f"{earlier.san} removes the {_name(earlier.before, gone)} on {square(gone)}, "
            f"which guarded the {name} on {square(target)}."
        )
    return None


def loose_piece(boards: Sequence[chess.Board], favoured: chess.Color) -> IdeaMatch | None:
    """The favoured side takes a piece that nothing guards and keeps the gain."""
    for i in range(1, len(boards)):
        take = Ply(boards, i)
        target = take.move.to_square
        piece = take.before.piece_at(target)
        if (
            take.before.turn != favoured
            or piece is None
            or piece.piece_type
            in (
                chess.PAWN,
                chess.KING,
            )
        ):
            continue
        if take.before.attackers(not favoured, target) or take.after.attackers(
            not favoured, target
        ):
            continue
        # Taking back a piece that has just captured is an exchange, not a loose piece.
        if (
            _balance(boards[0], favoured) < -1
            or any(
                boards[k].peek().to_square == target and boards[k - 1].is_capture(boards[k].peek())
                for k in range(1, i)
            )
            or not _kept(boards, i - 1, i, favoured)
        ):
            continue

        def loose(board: chess.Board) -> bool:
            return board.piece_at(target) == piece and not board.attackers(piece.color, target)

        # The sentence is true from board `k` to the capture: on the shown board,
        # or after the move that the text names.
        k = i - 1
        while k > 0 and loose(boards[k - 1]):
            k -= 1
        name = chess.piece_name(piece.piece_type)
        observation: str | tuple[str, ...] = (
            f"{take.opponent}’s {name} on {square(target)} has no defender."
        )
        if k > 0:
            cause = _cover_lost(boards, k, target, name)
            if cause:
                observation = (cause, f"From then on, the {name} has no defender.")
            else:
                observation = f"After {Ply(boards, k).san}, {observation}"
        return IdeaMatch(
            k,
            i,
            observation,
            f"{take.side} takes it with {take.san}, and no {take.opponent.lower()} piece "
            f"can take back on {square(target)}.",
        )
    return None


def discovered_check(boards: Sequence[chess.Board], favoured: chess.Color) -> IdeaMatch | None:
    """A piece steps aside with check from a piece behind it, then takes something."""
    for i in range(1, len(boards) - 2):
        reveal = Ply(boards, i)
        if reveal.before.turn != favoured:
            continue
        at = reveal.move.to_square
        checkers = reveal.after.checkers()
        if not checkers or at in checkers or reveal.before.is_castling(reveal.move):
            continue
        behind = next(iter(checkers))
        answer, take = Ply(boards, i + 1), Ply(boards, i + 2)
        victim = take.before.piece_type_at(take.move.to_square)
        if (
            take.move.from_square != at
            or victim in (None, chess.PAWN)
            or not _kept(boards, i - 1, i + 2, favoured)
        ):
            continue
        mover = _name(reveal.after, at)
        steps = f"{reveal.san} moves {reveal.side}’s {mover}"
        if taken := reveal.before.piece_type_at(at):
            steps = f"{reveal.san} takes the {chess.piece_name(taken)} on {square(at)} and moves"
            steps += f" {reveal.side}’s {mover}"
        # "Must" only when the reply is forced.
        forced = reveal.after.legal_moves.count() == 1
        verb = "must answer" if forced else "answers"
        return IdeaMatch(
            reveal.index,
            take.index,
            f"{steps} out of the way, so the "
            f"{_name(reveal.after, behind)} on {square(behind)} gives check.",
            f"{take.opponent} {verb} the check with {answer.san}, and the {mover} "
            f"takes the {chess.piece_name(victim)} on {square(take.move.to_square)} "
            f"with {take.san}.",
        )
    return None


Reading = Callable[[Sequence[chess.Board], chess.Color], IdeaMatch | None]

# The archived motif map lists these tactics among each group's recurring evidence:
# knight forks, removed defenders and discovered checks for 12, pawn forks for 24,
# and discovered checks for 1.
_READINGS: dict[int, tuple[Reading, ...]] = {
    1: (discovered_check,),
    12: (double_attack, discovered_check, loose_piece),
    24: (double_attack,),
}
GROUPS = frozenset(_READINGS)


def find(group: int, boards: Sequence[chess.Board], cp_white: int) -> IdeaMatch | None:
    """Try the group's tactical readings on the first twelve displayed plies."""
    if group not in _READINGS or abs(cp_white) < 50:
        return None
    displayed = boards[:13]
    for reading in _READINGS[group]:
        if evidence := reading(displayed, cp_white > 0):
            return evidence
    return None
