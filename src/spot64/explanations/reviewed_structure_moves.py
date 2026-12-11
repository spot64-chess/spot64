"""Move evidence for the pawn, rook and piece-contrast coaching groups."""

from collections.abc import Sequence
from dataclasses import dataclass

import chess
from chess import square_name as square

from spot64.explanations.reviewed_guards import guards
from spot64.explanations.reviewed_proof import IdeaMatch


@dataclass(frozen=True)
class Ply:
    boards: Sequence[chess.Board]
    index: int

    @property
    def before(self) -> chess.Board:
        return self.boards[self.index - 1]

    @property
    def after(self) -> chess.Board:
        return self.boards[self.index]

    @property
    def move(self) -> chess.Move:
        return self.after.peek()

    @property
    def san(self) -> str:
        return self.before.variation_san([self.move])

    @property
    def side(self) -> str:
        return chess.COLOR_NAMES[self.before.turn].title()

    @property
    def opponent(self) -> str:
        return chess.COLOR_NAMES[self.after.turn].title()

    def following(self, distance: int = 1) -> "Ply | None":
        index = self.index + distance
        return Ply(self.boards, index) if index < len(self.boards) else None


def seventh_rank(p: Ply) -> IdeaMatch | None:
    """Use the rook's sideways reach only when the line actually takes the pawn."""
    move = p.move
    rank = 6 if p.before.turn else 1
    if (
        p.before.piece_type_at(move.from_square) == chess.ROOK
        and chess.square_rank(move.from_square) == chess.square_rank(move.to_square) == rank
        and p.before.piece_type_at(move.to_square) == chess.PAWN
    ):
        obs = (
            f"{p.side}’s rook on {square(move.from_square)} has a clear path across "
            f"the board to {p.opponent}’s pawn on {square(move.to_square)}."
        )
        observation_ply = p.index - 1
        # If the line shows how this rook reached the pawn rank, explain the entry.
        for index in range(p.index - 2, 0, -2):
            entry = Ply(p.boards, index)
            if entry.move.to_square == move.from_square:
                if (
                    entry.before.piece_type_at(entry.move.from_square) == chess.ROOK
                    and chess.square_rank(entry.move.from_square) != rank
                    and move.to_square in entry.after.pieces(chess.PAWN, p.after.turn)
                ):
                    observation_ply = entry.index
                    obs = (
                        f"{entry.san} brings {p.side}’s rook to {square(move.from_square)}, "
                        f"on the same rank as {p.opponent}’s pawn on {square(move.to_square)}."
                    )
                break
        reply = p.following()
        if reply and reply.move.to_square == move.to_square:
            return IdeaMatch(
                observation_ply,
                reply.index,
                obs,
                f"The rook takes the pawn with {p.san}, but {p.opponent} takes "
                f"the rook in return with {reply.san}.",
            )
        return IdeaMatch(
            observation_ply, p.index, obs, f"With {p.san} the rook takes that pawn from the side."
        )
    return None


def rook_for_minor(p: Ply) -> IdeaMatch | None:
    target = p.move.to_square
    minor = p.before.piece_type_at(target)
    if (
        minor not in (chess.BISHOP, chess.KNIGHT)
        or p.before.piece_type_at(p.move.from_square) != chess.ROOK
    ):
        return None
    reply = p.following()
    if reply is None or reply.move.to_square != target:
        return None
    piece = chess.piece_name(minor)
    observation = f"With {p.san}, {p.side} gives up the rook for the {piece} on {square(target)}."
    if target in p.before.checkers():
        return IdeaMatch(
            reply.index,
            reply.index,
            observation,
            f"The rook removes the {piece} that was checking {p.side}’s king, "
            f"and {p.opponent} takes the rook back with {reply.san}.",
        )
    if reply.after.piece_type_at(target) == chess.PAWN:
        others = (
            reply.after.pieces(chess.PAWN, p.after.turn) & chess.BB_FILES[chess.square_file(target)]
        )
        others.discard(target)
        if others:
            other = next(iter(others))
            return IdeaMatch(
                reply.index,
                reply.index,
                observation,
                f"Taking the rook back with {reply.san} puts {p.opponent}’s pawns on "
                f"{square(target)} and {square(other)} on the same file, where they "
                "cannot guard each other.",
            )
    return None


def bishop_against_knights(p: Ply) -> IdeaMatch | None:
    b = p.before
    mover = b.piece_type_at(p.move.from_square)
    if mover not in (chess.BISHOP, chess.KNIGHT):
        return None
    side = b.turn if mover == chess.BISHOP else not b.turn
    bishops = b.pieces(chess.BISHOP, side)
    knights = b.pieces(chess.KNIGHT, not side)
    if (
        len(bishops) != 2
        or not bishops & chess.BB_LIGHT_SQUARES
        or not bishops & chess.BB_DARK_SQUARES
        or b.pieces(chess.KNIGHT, side)
        or len(knights) != 2
        or b.pieces(chess.BISHOP, not side)
    ):
        return None
    targets = knights if mover == chess.BISHOP else bishops
    if p.move.to_square in targets:
        return None
    reply = p.following()
    if reply is None or reply.move.from_square not in targets:
        return None
    target = reply.move.from_square
    dest = p.move.to_square
    if (
        target not in p.after.attacks(dest)
        or target in b.attacks(p.move.from_square)
        or chess.square_distance(dest, target) < 2
        or target not in p.after.pin(b.turn, dest)
        or reply.move.to_square == dest
        or reply.move.to_square in reply.after.attacks(dest)
    ):
        return None
    if mover == chess.KNIGHT:
        return IdeaMatch(
            p.index,
            reply.index,
            f"With {p.san}, {p.side}’s knight jumps to {square(dest)} and attacks one "
            f"of the two bishops, on {square(target)}.",
            f"{p.opponent} moves that bishop out of the knight’s reach with {reply.san}.",
        )
    return IdeaMatch(
        p.index,
        reply.index,
        f"{p.san} puts one of {p.side}’s two bishops on {square(dest)}, where its "
        f"diagonal reaches the knight on {square(target)}.",
        f"{p.opponent} moves that knight out of the bishop’s reach with {reply.san}.",
    )


def free_bishop(p: Ply) -> IdeaMatch | None:
    """Both forward exits were blocked; the bishop actually uses the cleared one."""
    b = p.before
    side = b.turn
    pawn = p.move.from_square
    if b.piece_type_at(pawn) != chess.PAWN:
        return None
    exit_move = p.following(2)
    if exit_move is None:
        return None
    origin, dest = exit_move.move.from_square, exit_move.move.to_square
    if (
        b.piece_at(origin) != chess.Piece(chess.BISHOP, side)
        or exit_move.before.piece_type_at(origin) != chess.BISHOP
    ):
        return None
    exits = chess.SquareSet(chess.BB_PAWN_ATTACKS[side][origin])
    if len(exits) != 2 or not exits.issubset(b.pieces(chess.PAWN, side)) or pawn not in exits:
        return None
    if pawn != dest and not chess.between(origin, dest) & chess.BB_SQUARES[pawn]:
        return None
    return IdeaMatch(
        p.index,
        exit_move.index,
        f"Both ways forward for {p.side}’s bishop on {square(origin)} are blocked "
        f"by its own pawns until {p.san} clears {square(pawn)}.",
        f"The bishop uses that opening to reach {square(dest)} with {exit_move.san}.",
    )


def castle_in_centre(p: Ply) -> IdeaMatch | None:
    b = p.before
    if not b.is_castling(p.move):
        return None
    if not all(
        b.pieces(chess.QUEEN, side)
        and b.pieces(chess.KING, side)
        & (chess.BB_FILE_D | chess.BB_FILE_E)
        & (chess.BB_RANK_1 if side else chess.BB_RANK_8)
        for side in chess.COLORS
    ):
        return None
    side = b.turn
    rank = chess.square_rank(p.move.to_square)
    rook = chess.square(5 if b.is_kingside_castling(p.move) else 3, rank)
    observation = (
        f"Both queens are still on the board when {p.san} takes {p.side}’s king "
        f"from {square(p.move.from_square)} to {square(p.move.to_square)}."
    )
    other = p.after.pieces(chess.ROOK, side) & p.after.attacks(rook)
    for partner in other:
        if not (guards(p.after, rook, partner) and guards(p.after, partner, rook)):
            continue
        return IdeaMatch(
            p.index,
            p.index,
            observation,
            f"The rook lands on {square(rook)}, where it and the rook on "
            f"{square(partner)} guard each other.",
        )
    next_move = p.following(2)
    if (
        next_move
        and next_move.move.from_square == rook
        and next_move.before.piece_at(rook) == chess.Piece(chess.ROOK, side)
        and chess.square_file(next_move.move.to_square) in (3, 4)
    ):
        return IdeaMatch(
            p.index,
            next_move.index,
            observation,
            f"Castling brings the rook out to {square(rook)}, ready to use the "
            f"{chess.FILE_NAMES[chess.square_file(next_move.move.to_square)]}-file "
            f"with {next_move.san}.",
        )
    return None


def shelter_check(p: Ply) -> IdeaMatch | None:
    b = p.before
    defender = p.after.turn
    king = b.king(defender)
    dest = p.move.to_square
    if king is None or not b.pieces(chess.QUEEN, b.turn) or dest not in p.after.checkers():
        return None
    file, rank = chess.square_file(king), chess.square_rank(king)
    if file not in (1, 2, 6) or rank not in ((0, 1) if defender else (6, 7)):
        return None
    step = 1 if defender else -1
    holes = []
    for f in range(file - 1, file + 2):
        front = chess.square(f, rank + step)
        further = chess.square(f, rank + 2 * step)
        if not {front, further}.intersection(b.pieces(chess.PAWN, defender)):
            holes.append(front)
    route = chess.between(dest, king)
    if len(holes) < 2 or not route:
        return None
    for hole in holes:
        if route & chess.BB_SQUARES[hole]:
            piece = p.after.piece_at(dest)
            assert piece is not None
            return IdeaMatch(
                p.index - 1,
                p.index,
                f"{p.opponent} has no pawn on {square(hole)} in front of its king "
                f"on {square(king)}.",
                f"With {p.san}, {p.side}’s {chess.piece_name(piece.piece_type)} checks "
                f"from {square(dest)} through that gap.",
            )
    return None
