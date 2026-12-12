"""Evidence for the reviewed group 25 theme along a legal engine line."""

from collections.abc import Sequence
from dataclasses import dataclass

import chess


@dataclass(frozen=True)
class WeakSquare:
    colour: str
    square: str
    side: str
    defender: str
    piece: str
    origin: str
    move: str
    consequence: str
    line: tuple[str, ...]

    def observation(self) -> str:
        return (
            f"With {self.move}, {self.side}’s {self.piece} moves from {self.origin} to the "
            f"{self.colour} square {self.square} and {self.consequence}."
        )

    def pawn_cover(self) -> str:
        return (
            f"After that move, no {self.defender.lower()} pawn guards {self.square}, "
            "and none can reach a square that guards it just by moving straight ahead."
        )

    def explanation(self) -> str:
        return f"{self.observation()} {self.pawn_cover()}"


def _pawn_can_cover(board: chess.Board, side: chess.Color, square: chess.Square) -> bool:
    """A pawn on a neighbouring file could attack the square after zero or more pushes."""
    forward = 1 if side else -1
    for pawn in board.pieces(chess.PAWN, side):
        if abs(chess.square_file(pawn) - chess.square_file(square)) != 1:
            continue
        if (chess.square_rank(square) - chess.square_rank(pawn)) * forward >= 1:
            return True
    return False


def find_weak_square(
    fen: str, line: Sequence[str], group: int | None, cp_white: int | None
) -> WeakSquare | None:
    """Use the assessed group, White-relative cp and UCI PV from the same position.

    Return the first supported entry in the first 12 plies. An illegal PV
    (including an illegal tail beyond the entry) raises ValueError.
    """
    if group != 25 or cp_white is None or abs(cp_white) < 50:
        return None
    board = chess.Board(fen)
    attacker = cp_white > 0
    found = None
    for ply, uci in enumerate(line):
        move = board.parse_uci(uci)
        if not move:
            raise ValueError("Null move in a principal variation")
        side = board.turn
        piece = board.piece_type_at(move.from_square)
        square = move.to_square
        candidate = (
            found is None
            and ply < 12
            and side == attacker
            and piece in (chess.BISHOP, chess.KNIGHT, chess.ROOK, chess.QUEEN)
            and chess.square_rank(square) in (range(4, 8) if side else range(4))
        )
        if not candidate:
            board.push(move)
            continue
        label = board.variation_san([move])
        previous_targets = board.attacks(move.from_square)
        board.push(move)
        if _pawn_can_cover(board, not side, square):
            continue
        if any(
            reply.to_square == square and board.is_capture(reply) for reply in board.legal_moves
        ):
            continue
        # A check by this piece or a new attack on a more valuable piece gives the
        # entry square a demonstrable purpose in this particular line.
        if square in board.checkers():
            king = board.king(not side)
            assert king is not None
            consequence = f"checks the king on {chess.square_name(king)}"
        elif piece != chess.QUEEN:
            heavier = board.pieces(chess.QUEEN, not side)
            if piece in (chess.BISHOP, chess.KNIGHT):
                heavier |= board.pieces(chess.ROOK, not side)
            targets = (board.attacks(square) - previous_targets) & heavier
            if not targets or board.is_pinned(side, square):
                continue
            target = next(iter(targets))
            target_piece = board.piece_at(target)
            assert target_piece is not None
            consequence = (
                f"attacks the {chess.piece_name(target_piece.piece_type)} "
                f"on {chess.square_name(target)}"
            )
        else:
            continue
        assert piece is not None
        found = WeakSquare(
            "light" if chess.BB_LIGHT_SQUARES & chess.BB_SQUARES[square] else "dark",
            chess.square_name(square),
            "White" if side else "Black",
            "Black" if side else "White",
            chess.piece_name(piece),
            chess.square_name(move.from_square),
            label,
            consequence,
            tuple(line[: ply + 1]),
        )
    return found
