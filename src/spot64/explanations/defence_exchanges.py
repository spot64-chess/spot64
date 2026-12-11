"""What two consecutive captures exchanged, and which attack disappeared with them."""

from collections.abc import Sequence
from dataclasses import dataclass

import chess

from spot64.explanations.reviewed_proof import IdeaMatch

sq = chess.square_name


def side(colour: chess.Color) -> str:
    return "White" if colour else "Black"


def piece(board: chess.Board, square: chess.Square) -> str:
    kind = board.piece_type_at(square)
    assert kind is not None
    return chess.piece_name(kind)


def san(board: chess.Board, move: chess.Move) -> str:
    # python-chess pushes and pops the move to determine the check suffix.
    return board.copy(stack=False).san(move)


def passed(board: chess.Board, square: chess.Square, colour: chess.Color) -> bool:
    """No opposing pawn ahead on this or either neighbouring file."""
    return not any(
        abs(chess.square_file(enemy) - chess.square_file(square)) <= 1
        and (chess.square_rank(enemy) - chess.square_rank(square)) * (1 if colour else -1) > 0
        for enemy in board.pieces(chess.PAWN, not colour)
    )


def balance(board: chess.Board, colour: chess.Color) -> tuple[int, ...]:
    return tuple(
        len(board.pieces(kind, colour)) - len(board.pieces(kind, not colour))
        for kind in range(chess.PAWN, chess.KING)
    )


@dataclass(frozen=True)
class Exchange:
    before: chess.Board
    taken: chess.Board
    after: chess.Board
    ply: int  # The recapture.
    first: chess.Move
    reply: chess.Move

    def observation(self) -> str:
        target = self.first.to_square
        move = san(self.before, self.first)
        return (
            f"{side(self.before.turn)}’s {piece(self.before, self.first.from_square)} takes "
            f"the {piece(self.before, target)} on {sq(target)} with {move}, "
            f"and {side(self.taken.turn)}’s {piece(self.taken, self.reply.from_square)} takes back."
        )

    def pressure(self, defender: chess.Color, *, king_only: bool) -> chess.Square | None:
        """An actual check or a target of the traded opponent, before it disappears."""
        if self.before.turn == defender:
            board, attacker = self.before, self.first.to_square
        else:
            board, attacker = self.taken, self.first.to_square
        king = board.king(defender)
        assert king is not None
        if attacker in board.checkers():
            return king
        targets = board.attacks(attacker) & board.occupied_co[defender]
        if king_only:
            targets &= board.attacks(king)
        else:
            targets &= board.rooks | board.queens
        for target in targets:
            if (
                target in board.pin(not defender, attacker)
                and self.after.piece_at(target) == board.piece_at(target)
                and target not in (self.reply.from_square, self.first.from_square)
            ):
                return target
        return None


def exchange(boards: Sequence[chess.Board], ply: int) -> Exchange | None:
    before, taken, after = boards[ply - 2 : ply + 1]
    first, reply = taken.peek(), after.peek()
    if first.to_square != reply.to_square or not taken.is_capture(reply) or reply.promotion:
        return None
    # Named pairs of comparable pieces. En passant and promotions are not piece trades here.
    mover = before.piece_type_at(first.from_square)
    victim = before.piece_type_at(first.to_square)
    if victim not in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
        return None
    if mover != victim and {mover, victim} != {chess.KNIGHT, chess.BISHOP}:
        return None
    return Exchange(before, taken, after, ply, first, reply)


def _material_trade(
    group: int, root: chess.Board, x: Exchange, better: chess.Color
) -> IdeaMatch | None:
    lead = balance(x.after, better)
    if any(balance(b, better) != lead for b in (root, x.before)):
        return None
    pawns, *pieces = lead
    if group == 0:
        if x.after.occupied != x.after.pawns | x.after.kings or pawns < 1:
            return None
        ours = len(x.after.pieces(chess.PAWN, better))
        reason = (
            f"Only kings and pawns remain, and {side(better)} leads the pawn count "
            f"{ours} to {ours - pawns}."
        )
    elif pawns >= 0 and min(pieces) >= 0 and sum(pieces) == 1:
        extra = chess.piece_name(chess.KNIGHT + pieces.index(1))
        reason = (
            f"With one fewer piece to defend against, {side(better)} still has an extra {extra}."
        )
        if not x.after.occupied_co[not better] & ~(x.after.kings | x.after.pawns):
            opposition = "king and pawns" if x.after.pieces(chess.PAWN, not better) else "king"
            reason = (
                f"{side(better)} still has a {extra} to use against "
                f"{side(not better)}’s {opposition}."
            )
    else:
        return None
    return IdeaMatch(x.ply, x.ply, x.observation(), reason)


def _boxed_bishop(x: Exchange, defender: chess.Color) -> str | None:
    for bishop in x.after.pieces(chess.BISHOP, not defender):
        exits = x.after.attacks(bishop)
        if exits and exits.issubset(x.after.pieces(chess.PAWN, not defender)):
            pawns = " and ".join(sq(s) for s in exits)
            return f"the bishop left on {sq(bishop)} is blocked by its own pawns on {pawns}"
    return None


def _offered_trade(
    boards: Sequence[chess.Board], x: Exchange, better: chess.Color
) -> IdeaMatch | None:
    # The defender offers a guarded piece. The attacker accepts with check
    # and is actually removed, rather than continuing checks elsewhere.
    if x.before.turn == better or x.ply < 3 or x.first.to_square not in x.taken.checkers():
        return None
    setup = boards[x.ply - 3]
    offer = x.before.peek()
    target = x.first.to_square
    if (
        offer.to_square != target
        or setup.is_capture(offer)
        or x.reply.from_square not in x.before.attackers(better, target)
    ):
        return None
    end = x.ply
    consequence = (
        f"{san(x.taken, x.reply)} removes {side(not better)}’s checking {piece(x.taken, target)}"
    )
    if end + 1 < len(boards) and boards[end + 1].is_check():
        next_board = boards[end + 1]
        check = next_board.peek()
        if check.to_square in next_board.checkers():
            consequence += (
                f", although {side(not better)}’s {piece(next_board, check.to_square)} "
                f"checks next with {san(x.after, check)}"
            )
            end += 1
    return IdeaMatch(
        x.ply - 2,
        end,
        (
            f"{side(better)} offers a trade with {san(setup, offer)}, putting the "
            f"{piece(x.before, target)} on {sq(target)} where the "
            f"{piece(x.taken, x.reply.from_square)} guards it."
        ),
        consequence + ".",
    )


def exchange_lead(
    group: int, boards: Sequence[chess.Board], x: Exchange, better: chess.Color
) -> IdeaMatch | None:
    if group in (0, 1):
        return _material_trade(group, boards[0], x, better)
    if group == 34:
        return _offered_trade(boards, x, better)
    # Either player can exchange to relieve pressure when worse (group 3).
    for defender in (better, not better) if group == 3 else (better,):
        threat = x.pressure(defender, king_only=group == 13)
        if threat is None or x.after.is_check():
            continue
        enemy = side(not defender)
        attacker = piece(
            x.before, x.first.to_square if x.before.turn == defender else x.first.from_square
        )
        target = piece(x.before if x.before.turn == defender else x.taken, threat)
        relieved = (
            f"That ends the {enemy.lower()} {attacker}’s attack on the {target} on {sq(threat)}"
        )
        if group == 13 and target != "king":
            relieved += f" beside {side(defender)}’s king"
        if group == 27:
            if any(balance(b, better) != (1, 0, 0, 0, 0) for b in (boards[0], x.before, x.after)):
                continue
            return IdeaMatch(
                x.ply,
                x.ply,
                x.observation(),
                f"{relieved}, and {side(better)} still has the extra pawn.",
            )
        if group == 53:
            boxed = _boxed_bishop(x, defender)
            if boxed:
                return IdeaMatch(x.ply, x.ply, x.observation(), f"{relieved}, while {boxed}.")
            continue
        return IdeaMatch(x.ply, x.ply, x.observation(), f"{relieved}.")
    return None
