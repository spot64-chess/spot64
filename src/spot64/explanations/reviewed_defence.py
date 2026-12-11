"""Beginner coaching for reviewed exchanges, material and defence in a displayed line."""

from collections.abc import Sequence

import chess

from spot64.explanations.defence_exchanges import (
    exchange,
    exchange_lead,
    passed,
    piece,
    san,
    side,
    sq,
)
from spot64.explanations.reviewed_proof import IdeaMatch

GROUPS = frozenset({0, 1, 3, 11, 13, 14, 27, 28, 30, 34, 36, 41, 42, 53})


def _block_and_take(boards: Sequence[chess.Board], ply: int) -> IdeaMatch | None:
    before, after = boards[ply - 1], boards[ply]
    move = after.peek()
    if (
        len(before.checkers()) != 1
        or before.piece_type_at(move.from_square) != chess.PAWN
        or before.is_capture(move)
    ):
        return None
    checker = next(iter(before.checkers()))
    king = before.king(before.turn)
    assert king is not None
    label = piece(before, checker)
    player = side(before.turn)
    block = move.to_square
    if checker not in after.attacks(block):
        return None
    for end in range(ply + 1, len(boards)):
        at, result = boards[end - 1], boards[end]
        take = result.peek()
        if take.from_square == block and take.to_square == checker and at.turn == before.turn:
            blocker = piece(after, block)
            if move.promotion:
                observation = (
                    f"{player} blocks the {label}’s check with {san(before, move)}, promoting "
                    f"the pawn from {sq(move.from_square)} to a {blocker} on {sq(block)}."
                )
            else:
                observation = (
                    f"{player} meets the {label}’s check with {san(before, move)}, putting the "
                    f"pawn from {sq(move.from_square)} between the {label} and the king "
                    f"on {sq(king)}."
                )
            return IdeaMatch(
                ply,
                end,
                observation,
                f"From there the {blocker} also attacks the checking {label} "
                f"and takes it on {sq(checker)} with {san(at, take)}.",
            )
        if take.from_square in (block, checker) or take.to_square in (block, checker):
            break
    return None


def _clear_pawn_path(boards: Sequence[chess.Board], ply: int) -> IdeaMatch | None:
    """A capture draws the blocking pawn sideways, then the passed pawn actually advances."""
    before, after = boards[ply - 1], boards[ply]
    capture = after.peek()
    square = capture.to_square
    if before.piece_type_at(square) not in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
        return None
    if not before.is_capture(capture):
        return None
    for end in range(ply + 1, len(boards) - 1):
        at, recaptured, advanced = boards[end - 1 : end + 2]
        reply, push = recaptured.peek(), advanced.peek()
        if reply.to_square == square:
            blocker = reply.from_square
            if (
                at.turn == before.turn
                or at.piece_type_at(blocker) != chess.PAWN
                or push.to_square != blocker
                or recaptured.is_capture(push)
                or push.promotion
                or recaptured.piece_type_at(push.from_square) != chess.PAWN
                or not passed(advanced, blocker, before.turn)
            ):
                break
            # Both pawns must have faced each other at the time of the first capture.
            if before.piece_at(blocker) != at.piece_at(blocker) or before.piece_at(
                push.from_square
            ) != recaptured.piece_at(push.from_square):
                break
            return IdeaMatch(
                end,
                end + 1,
                (
                    f"{side(before.turn)}’s {piece(before, capture.from_square)} takes the "
                    f"{piece(before, square)} on {sq(square)} with {san(before, capture)}, "
                    f"drawing {side(at.turn)}’s pawn from {sq(blocker)} to take back."
                ),
                (
                    f"That clears the way for {side(before.turn)} to play {san(recaptured, push)}, "
                    f"advancing the pawn from {sq(push.from_square)} towards promotion."
                ),
            )
        if reply.from_square == square:
            break
    return None


def _shelter(before: chess.Board, after: chess.Board, ply: int) -> IdeaMatch | None:
    move = after.peek()
    if not before.is_castling(move):
        return None
    king = after.king(before.turn)
    assert king is not None
    pawn_rank = chess.square_rank(king) + (1 if before.turn else -1)
    pawns = after.pieces(chess.PAWN, before.turn) & chess.BB_RANKS[pawn_rank]
    shield = pawns & chess.BB_KING_ATTACKS[king]
    old_shield = pawns & chess.BB_KING_ATTACKS[move.from_square]
    if len(shield) < 2 or len(shield) <= len(old_shield):
        return None
    rook = chess.square(5 if before.is_kingside_castling(move) else 3, chess.square_rank(king))
    names = " and ".join(sq(s) for s in shield)
    return IdeaMatch(
        ply,
        ply,
        f"{side(before.turn)} castles with {san(before, move)}, bringing the king to {sq(king)}.",
        (
            f"The pawns on {names} now shelter the king, and the rook comes out to {sq(rook)} "
            f"in the same move."
        ),
    )


def _reinforce(
    before: chess.Board, after: chess.Board, reply: chess.Board, ply: int
) -> IdeaMatch | None:
    move = after.peek()
    if before.is_capture(move) or before.is_castling(move) or after.is_check():
        return None
    # Look for quiet reinforcement while most pieces are still on the board.
    if (
        (after.occupied & ~after.pawns & ~after.kings).bit_count() < 10
        or after.is_capture(reply.peek())
        or reply.is_check()
    ):
        return None
    for target in (
        after.attacks(move.to_square) & after.occupied_co[before.turn] & ~after.kings & ~after.pawns
    ):
        if before.attackers(before.turn, target) or target not in after.pin(
            before.turn, move.to_square
        ):
            continue
        # Verify both the attack and the new defender's ability to take back on that square.
        for attack in after.generate_legal_captures(to_mask=chess.BB_SQUARES[target]):
            if target not in before.attacks(attack.from_square) or target not in before.pin(
                not before.turn, attack.from_square
            ):
                continue
            trial = after.copy(stack=False)
            trial.push(attack)
            if not trial.is_legal(chess.Move(move.to_square, target)):
                continue
            defender = piece(after, move.to_square)
            response = reply.peek()
            next_action = (
                "castles"
                if after.is_castling(response)
                else f"moves the {piece(after, response.from_square)} to {sq(response.to_square)}"
            )
            return IdeaMatch(
                ply - 1,
                ply + 1,
                (
                    f"The {piece(after, attack.from_square)} on {sq(attack.from_square)} "
                    f"is attacking {side(before.turn)}’s {piece(after, target)} on {sq(target)}."
                ),
                (
                    f"With {san(before, move)}, {side(before.turn)} uses the {defender} to guard "
                    f"the {piece(after, target)}, which stays on {sq(target)} when "
                    f"{side(after.turn)} {next_action}."
                ),
            )
    return None


def _drive_off(
    group: int, before: chess.Board, after: chess.Board, reply: chess.Board, ply: int
) -> IdeaMatch | None:
    move, retreat = after.peek(), reply.peek()
    attacker = retreat.from_square
    if (
        before.piece_type_at(attacker) in (None, chess.PAWN, chess.KING)
        or after.is_capture(retreat)
        or reply.is_check()
    ):
        return None
    if (
        before.piece_type_at(move.from_square) == chess.KING
        or before.is_capture(move)
        or before.is_check()
    ):
        return None
    if attacker not in after.attacks(move.to_square) or attacker in before.attacks(
        move.from_square
    ):
        return None
    if attacker not in after.pin(before.turn, move.to_square):
        return None
    king = before.king(before.turn)
    assert king is not None
    targets = (before.queens | before.rooks) if group == 41 else before.attacks(king)
    for target in before.attacks(attacker) & targets & before.occupied_co[before.turn]:
        if target not in before.pin(not before.turn, attacker) or target == move.from_square:
            continue
        if reply.is_attacked_by(not before.turn, target):
            continue
        label = piece(before, attacker)
        if group == 11:
            if len(before.attackers(not before.turn, target)) != 1:
                continue
            observation = (
                f"The {label} on {sq(attacker)} is the only {side(not before.turn).lower()} "
                f"piece attacking the {piece(before, target)} on {sq(target)} beside the king."
            )
        else:
            observation = (
                f"The {label} on {sq(attacker)} is attacking {side(before.turn)}’s "
                f"{piece(before, target)} on {sq(target)}."
            )
        return IdeaMatch(
            ply - 1,
            ply + 1,
            observation,
            (
                f"With {san(before, move)}, {side(before.turn)}’s {piece(after, move.to_square)} "
                f"chases the {label} to {sq(retreat.to_square)}, leaving {sq(target)} "
                f"clear of attack."
            ),
        )
    return None


def find(group: int, boards: Sequence[chess.Board], cp_white: int) -> IdeaMatch | None:
    """Return the last supporting ply and two sentences, or abstain on this line."""
    if group not in GROUPS or abs(cp_white) < 50:
        return None
    better = cp_white > 0
    line = boards[:13]
    for ply in range(1, len(line)):
        before, after = line[ply - 1], line[ply]
        lead = None
        if group in (11, 14, 28, 30, 36, 41, 42):
            if before.turn != better:
                continue
            if group == 42:
                lead = _clear_pawn_path(line, ply)
            elif group == 36:
                lead = _block_and_take(line, ply)
            elif group == 14:
                lead = _shelter(before, after, ply)
            elif ply + 1 == len(line):
                continue
            elif group in (11, 28, 41):
                lead = _drive_off(group, before, after, line[ply + 1], ply)
            else:
                lead = _reinforce(before, after, line[ply + 1], ply)
        elif ply >= 2 and (trade := exchange(line, ply)):
            lead = exchange_lead(group, line, trade, better)
        if lead:
            return lead
    return None
