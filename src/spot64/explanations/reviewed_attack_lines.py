"""Move and ray evidence for the reviewed attacking groups."""

from collections.abc import Sequence
from dataclasses import dataclass

import chess

from spot64.explanations.reviewed_proof import IdeaMatch

square = chess.square_name
SLIDERS = {chess.BISHOP, chess.ROOK, chess.QUEEN}


@dataclass(frozen=True)
class Ply:
    index: int
    before: chess.Board
    after: chess.Board
    move: chess.Move
    piece: chess.Piece

    @property
    def src(self) -> int:
        return self.move.from_square

    @property
    def dst(self) -> int:
        return self.move.to_square

    @property
    def side(self) -> str:
        return "White" if self.piece.color else "Black"

    @property
    def name(self) -> str:
        return chess.piece_name(self.move.promotion or self.piece.piece_type)

    @property
    def san(self) -> str:
        return self.before.copy(stack=False).san(self.move)

    @property
    def victim(self) -> chess.PieceType | None:
        if self.before.is_en_passant(self.move):
            return chess.PAWN
        return self.before.piece_type_at(self.dst)

    def attacks(self, target: int) -> bool:
        """Check that the moved piece can legally capture the target given a turn."""
        if self.after.color_at(target) != self.after.turn:
            return False
        board = self.after.copy(stack=False)
        board.turn = self.piece.color
        promotion = None
        if self.piece.piece_type == chess.PAWN and chess.square_rank(target) in (0, 7):
            promotion = chess.QUEEN
        return board.is_legal(chess.Move(self.dst, target, promotion))

    def direct_check(self) -> bool:
        return self.dst in self.after.checkers()

    def starts_attack(self, target: int) -> bool:
        return target not in self.before.attacks(self.src) and self.attacks(target)


def shelter(board: chess.Board, side: bool) -> list[int]:
    """Own pawns directly ahead of a wing king on its home rank."""
    king = board.king(side)
    if king is None or chess.square_file(king) in (3, 4):
        return []
    if chess.square_rank(king) != (0 if side else 7):
        return []
    return list(
        board.attacks(king)
        & board.pieces(chess.PAWN, side)
        & chess.SquareSet(chess.BB_RANK_2 if side else chess.BB_RANK_7)
    )


def sheltered_check(line: Sequence[Ply], side: bool) -> IdeaMatch | None:
    check = line[-1]
    board = check.before
    king = board.king(not side)
    own = board.king(side)
    pawns = shelter(board, side)
    if (
        king is None
        or own is None
        or chess.square_file(king) not in (3, 4)
        or check.piece.color != side
        or not check.direct_check()
        or len(pawns) < 2
    ):
        return None
    return IdeaMatch(
        check.index - 1,
        check.index,
        f"{check.side}’s king on {square(own)} has pawns on {square(pawns[0])} "
        f"and {square(pawns[1])} in front of it.",
        f"The other king is on {square(king)}, where {check.side}’s {check.name} "
        f"checks it from {square(check.dst)} with {check.san}.",
    )


def castle(line: Sequence[Ply], side: bool) -> IdeaMatch | None:
    if len(line) < 3:
        return None
    tuck, attack, reply = line[-3:]
    if (
        tuck.piece.color == side
        or not tuck.before.is_castling(tuck.move)
        or len(shelter(tuck.after, not side)) < 2
        or reply.piece.piece_type in (chess.PAWN, chess.KING)
        or not attack.starts_attack(reply.src)
        or reply.dst == attack.dst
        or reply.victim
    ):
        return None
    return IdeaMatch(
        tuck.index,
        reply.index,
        f"{tuck.side} castles ({tuck.san}), taking the king from {square(tuck.src)} "
        f"to {square(tuck.dst)} behind its pawns.",
        f"{attack.side} attacks the {reply.name} on {square(reply.src)} with {attack.san}, "
        f"and the {reply.name} moves to {square(reply.dst)}.",
    )


def _clearance(line: Sequence[Ply], start: int, end: int) -> Ply | None:
    """Find the pawn that left this exact stretch of line clear until it was used."""
    between = chess.between(start, end)
    for earlier in reversed(line[:-1]):
        if earlier.after.occupied & between:
            break
        if earlier.piece.piece_type == chess.PAWN and between & chess.BB_SQUARES[earlier.src]:
            return earlier
    return None


def open_line(line: Sequence[Ply], side: bool, *, repeated_check: bool) -> IdeaMatch | None:
    last = line[-1]
    if last.piece.color != side or last.piece.piece_type not in SLIDERS:
        return None
    king = last.after.king(not side)
    checking = last.direct_check()
    if repeated_check:
        if len(line) < 3 or not checking or king is None:
            return None
        first, block = line[-3:-1]
        if (
            not first.direct_check()
            or not (chess.between(first.dst, king) & chess.BB_SQUARES[block.dst])
            or block.piece.piece_type == chess.KING
            or (chess.ray(first.dst, king) == chess.ray(last.dst, king))
        ):
            return None
    if not checking and last.victim not in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
        return None
    # Either the slider crosses the cleared square or its check passes through it.
    routes = [(last.src, last.dst)]
    if checking and king is not None:
        routes.append((last.dst, king))
    for start, end in routes:
        earlier = _clearance(line, start, end)
        if earlier is None:
            continue
        if repeated_check:
            assert king is not None
            return IdeaMatch(
                max(block.index, earlier.index),
                last.index,
                f"{block.side}’s {block.name} blocks one check on {square(block.dst)}, "
                f"but the pawn move {earlier.san} left {square(earlier.src)} open.",
                f"{last.side}’s {last.name} uses that opening with {last.san}, "
                f"checking the king on {square(king)} from a new direction.",
            )
        if checking:
            assert king is not None
            effect = f"check the king on {square(king)}"
        else:
            assert last.victim is not None
            effect = f"take the {chess.piece_name(last.victim)} on {square(last.dst)}"
        return IdeaMatch(
            earlier.index,
            last.index,
            f"{earlier.san} moves {earlier.side}’s pawn off {square(earlier.src)}, "
            f"clearing the path from {square(start)} to {square(end)}.",
            f"With {last.san}, {last.side}’s {last.name} uses that opening to {effect}.",
        )
    return None
