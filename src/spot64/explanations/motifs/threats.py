"""What a side threatens, read from its line on the board where the other side passes."""

from dataclasses import dataclass

import chess

from spot64.explanations.motifs.lines import FORCED_MATE, Line, after, threat_board
from spot64.explanations.motifs.material import difference, quiet_boards, won, worth


@dataclass(frozen=True)
class Threat:
    """What a side does next if nothing stops it: a mate, or a move that wins material."""

    move: chess.Move
    piece: chess.PieceType  # that makes the move
    target: tuple[chess.PieceType, chess.Square] | None  # that it takes
    promotes: chess.PieceType | None  # that a pawn becomes
    mate: int | None  # full moves
    won: str  # "a knight for a pawn"; empty for a mate
    worth: int  # of that, in pawns; a mate is worth more than anything

    def beats(self, other: "Threat | None") -> bool:
        """Whether this wins more than the other one, and something else."""
        return other is None or (self.worth > other.worth and self.target != other.target)


def read_threat(board: chess.Board, line: Line | None) -> Threat | None:
    """The threat of the side that just moved on `board`.

    The trades that follow the first move at once are counted too. A pawn that takes a protected
    knight is taken back, and it has still won a knight for a pawn. The rest of the line may win
    more. If it gives something back, only what is left at its end counts.
    """
    passed = threat_board(board)
    if passed is None or line is None or not line.moves:
        return None
    move = line.moves[0]
    piece, taken = passed.piece_type_at(move.from_square), passed.piece_type_at(move.to_square)
    assert piece is not None
    target = None if taken is None else (taken, move.to_square)
    if line.score >= FORCED_MATE:
        return Threat(move, piece, target, move.promotion, line.mate, "", FORCED_MATE)
    player = passed.turn
    start, *quiet = quiet_boards(passed, line.moves, player)
    if not quiet:
        return None
    at = min((quiet[0], quiet[-1]), key=lambda at: worth(difference(start.pieces, at.pieces)))
    value = worth(difference(start.pieces, at.pieces))
    if value < 1:
        return None
    end = after(passed, line.moves[: at.moves])
    return Threat(move, piece, target, move.promotion, None, won(passed, end, player), value)
