"""Board-checked readings for the structure groups of the reviewed 56-group fit.

These groups have no written reviewer note. Each route tests a recurring
feature in the archived motif map and requires a move that puts it to use.
"""

from collections.abc import Sequence

import chess
from chess import square_name as square

from spot64.explanations.reviewed_guards import guards
from spot64.explanations.reviewed_proof import IdeaMatch
from spot64.explanations.reviewed_structure_moves import (
    Ply,
    bishop_against_knights,
    castle_in_centre,
    free_bishop,
    rook_for_minor,
    seventh_rank,
    shelter_check,
)

GROUPS = frozenset({8, 10, 12, 17, 18, 19, 22, 23, 24, 26, 29, 31, 39, 46, 47, 48, 50, 55})


def _passed(board: chess.Board, pawn: int, side: chess.Color) -> bool:
    """No enemy pawn ahead on this or either neighbouring file."""
    return not any(
        abs(chess.square_file(enemy) - chess.square_file(pawn)) <= 1
        and (chess.square_rank(enemy) - chess.square_rank(pawn)) * (1 if side else -1) > 0
        for enemy in board.pieces(chess.PAWN, not side)
    )


def _blockade(p: Ply, blockers: tuple[int, ...]) -> IdeaMatch | None:
    dest = p.move.to_square
    side = p.before.turn
    piece = p.after.piece_type_at(dest)
    pawn = dest + (8 if side else -8)
    if (
        piece not in blockers
        or not 0 <= pawn < 64
        or p.after.piece_at(pawn) != chess.Piece(chess.PAWN, not side)
        or chess.square_rank(pawn) not in (range(1, 5) if side else range(3, 7))
        or not _passed(p.after, pawn, not side)
    ):
        return None
    assert piece is not None
    name = chess.piece_name(piece)
    observation = (
        f"With {p.san}, {p.side}’s {name} steps in front of "
        f"{p.opponent}’s passed pawn on {square(pawn)}."
    )
    reply = p.following()
    if reply and reply.move.from_square == pawn and reply.before.is_capture(reply.move):
        return IdeaMatch(
            p.index,
            reply.index,
            observation,
            f"The {name} blocks the straight push to {square(dest)}, but the pawn advances "
            f"by capturing on {square(reply.move.to_square)} with {reply.san}.",
        )
    return IdeaMatch(
        p.index,
        p.index,
        observation,
        f"The pawn cannot move straight to {square(dest)} while the {name} stands there.",
    )


def _pawn_finish(p: Ply, favoured: chess.Color) -> tuple[int, str] | None:
    """Follow this particular pawn, including a capture after it promotes."""
    pawn = p.move.to_square
    for index in range(p.index + 1, len(p.boards)):
        later = Ply(p.boards, index)
        move = later.move
        if later.before.turn != p.before.turn:
            if move.to_square == pawn:
                taker = later.before.piece_at(move.from_square)
                assert taker is not None
                return (
                    index,
                    f"{later.side} stops that pawn with {later.san}, using the "
                    f"{chess.piece_name(taker.piece_type)} from {square(move.from_square)} "
                    "to take it.",
                )
        elif move.from_square == pawn:
            pawn = move.to_square
            if move.promotion:
                piece = chess.piece_name(move.promotion)
                reply = later.following()
                if reply and reply.move.to_square == pawn:
                    return (
                        reply.index,
                        f"The pawn becomes a {piece} with {later.san}, but "
                        f"{reply.side} immediately takes it with {reply.san}.",
                    )
                if p.before.turn != favoured:
                    return None
                return (
                    index,
                    f"The pawn reaches {square(pawn)} with {later.san} and becomes a {piece}.",
                )
    return None


def _advance(p: Ply, *, require_support: bool, favoured: chess.Color) -> IdeaMatch | None:
    side = p.before.turn
    dest = p.move.to_square
    rank = chess.square_rank(dest)
    if (
        p.before.piece_type_at(p.move.from_square) != chess.PAWN
        or p.move.promotion
        or rank not in ((5, 6) if side else (1, 2))
        or not _passed(p.after, dest, side)
    ):
        return None
    supporters = p.after.attackers(side, dest)
    support_pawns = supporters & p.after.pieces(chess.PAWN, side)
    support_rooks = (
        supporters & p.after.pieces(chess.ROOK, side) & chess.BB_FILES[chess.square_file(dest)]
    )
    rear_rooks = [r for r in support_rooks if (r < dest if side else r > dest)]
    aligned = [*support_pawns, *rear_rooks]
    if require_support and not aligned:
        return None
    guard = next((s for s in aligned if guards(p.after, s, dest)), None)
    obs = (
        f"{p.san} brings {p.side}’s pawn to {square(dest)}, with no enemy pawn ahead "
        "on its file or either neighbouring file."
    )
    reply = p.following()
    if require_support:
        advance = f"With {p.san}, {p.side} advances a passed pawn to {square(dest)}"
        if guard is not None:
            name = "pawn" if guard in support_pawns else "rook"
            obs = f"{advance} under the protection of the {name} on {square(guard)}."
        else:
            candidate = aligned[0]
            name = "pawn" if candidate in support_pawns else "rook"
            if (
                reply
                and reply.move.to_square == dest
                and not any(reply.after.is_legal(chess.Move(s, dest)) for s in aligned)
            ):
                return IdeaMatch(
                    p.index,
                    reply.index,
                    f"{advance}.",
                    f"{p.opponent} takes it with {reply.san}, and the {name} on "
                    f"{square(candidate)} cannot take back without leaving "
                    f"{p.side}’s king in check.",
                )
            where = "diagonally behind it" if candidate in support_pawns else "behind it"
            obs = (
                f"After {p.san}, {p.side}’s passed pawn is on {square(dest)}, "
                f"with the {name} on {square(candidate)} {where}."
            )
    finish = _pawn_finish(p, favoured)
    if finish:
        return IdeaMatch(p.index, finish[0], obs, finish[1])
    next_square = dest + (8 if side else -8)
    if reply and reply.move.to_square == next_square:
        blocker = reply.after.piece_at(next_square)
        assert blocker is not None
        return IdeaMatch(
            p.index,
            reply.index,
            obs,
            f"{reply.san} puts {p.opponent}’s {chess.piece_name(blocker.piece_type)} "
            f"on {square(next_square)}, blocking the pawn’s straight push.",
        )
    if side != favoured:
        return None
    if reply:
        rival = reply.move.to_square
        if (
            reply.after.piece_at(rival) == chess.Piece(chess.PAWN, not side)
            and chess.square_rank(rival) == (1 if side else 6)
            and _passed(reply.after, rival, not side)
        ):
            return IdeaMatch(
                p.index,
                reply.index,
                obs,
                f"{p.opponent} answers with {reply.san}, bringing its own passed pawn "
                f"to {square(rival)}, just one step from promotion.",
            )
    if guard is not None and not require_support:
        guard_name = "pawn" if guard in support_pawns else "rook"
        return IdeaMatch(
            p.index,
            p.index,
            obs,
            f"Even this close to promotion, the pawn has support from {p.side}’s "
            f"{guard_name} on {square(guard)}.",
        )
    if p.after.piece_at(next_square) is not None:
        return None
    promotion = chess.square(chess.square_file(dest), 7 if side else 0)
    if promotion == next_square:
        consequence = f"The pawn is one step from promotion, and {square(promotion)} is empty."
    else:
        consequence = (
            f"The square in front, {square(next_square)}, is empty and just one rank "
            "short of promotion."
        )
    return IdeaMatch(p.index, p.index, obs, consequence)


def _french_centre(p: Ply) -> IdeaMatch | None:
    b = p.before
    if not (
        {chess.D4, chess.E5} <= set(b.pieces(chess.PAWN, chess.WHITE))
        and {chess.D5, chess.E6} <= set(b.pieces(chess.PAWN, chess.BLACK))
        and b.piece_type_at(p.move.from_square) == chess.PAWN
    ):
        return None
    central = (chess.D5, chess.E6) if b.turn else (chess.D4, chess.E5)
    dest = p.move.to_square
    if dest in central:
        return IdeaMatch(
            p.index - 1,
            p.index,
            "The pawns on d4 and d5 block each other, as do the pawns on e5 and e6.",
            f"With {p.san}, {p.side}’s pawn from {square(p.move.from_square)} takes the pawn "
            f"on {square(dest)} from the side, breaking that pair apart.",
        )
    reply = p.following()
    if reply and reply.move.from_square in central and reply.move.to_square == dest:
        return IdeaMatch(
            p.index,
            reply.index,
            f"With the pawns locked on the d- and e-files, {p.san} puts {p.side}’s pawn "
            f"on {square(dest)} beside the centre.",
            f"{p.opponent} takes it with {reply.san}, drawing the pawn off "
            f"{square(reply.move.from_square)} and breaking the deadlock on that file.",
        )
    return None


def _isolated_pair(p: Ply) -> IdeaMatch | None:
    dest = p.move.to_square
    b = p.before
    pawns = b.pieces(chess.PAWN, not b.turn)
    if dest not in pawns:
        return None
    file = chess.square_file(dest)
    if any(abs(chess.square_file(s) - file) == 1 for s in pawns):
        return None
    others = pawns & chess.BB_FILES[file]
    others.discard(dest)
    if not others:
        return None
    piece = b.piece_at(p.move.from_square)
    assert piece is not None
    return IdeaMatch(
        p.index - 1,
        p.index,
        f"{p.opponent}’s pawns on {square(dest)} and {square(next(iter(others)))} stand "
        "on the same file with no friendly pawn on either neighbouring file.",
        f"After {p.san} takes the pawn on {square(dest)}, no pawn can take {p.side}’s "
        f"{chess.piece_name(p.move.promotion or piece.piece_type)} back there.",
    )


def find(group: int, boards: Sequence[chess.Board], cp_white: int) -> IdeaMatch | None:
    """Return the last evidence ply and two sentences for a legal displayed PV."""
    if group not in GROUPS or abs(cp_white) < 50:
        return None
    boards = boards[:13]
    favoured = cp_white > 0
    for i in range(1, len(boards)):
        p = Ply(boards, i)
        evidence = None
        if group in (18, 19, 23, 24, 46):
            evidence = _advance(p, require_support=group in (19, 24), favoured=favoured)
        elif p.before.turn != favoured:
            continue
        elif group in (8, 50):
            evidence = _blockade(p, (chess.BISHOP, chess.KNIGHT))
        elif group == 26:
            evidence = _blockade(p, (chess.BISHOP, chess.KING))
        elif group == 10:
            evidence = rook_for_minor(p)
        elif group in (12, 48):
            evidence = seventh_rank(p)
        elif group == 22:
            b = p.before
            if not (b.queens | b.bishops | b.knights) and all(
                b.pieces(chess.ROOK, side) for side in chess.COLORS
            ):
                evidence = seventh_rank(p) or _advance(p, require_support=True, favoured=favoured)
        elif group == 17:
            evidence = _french_centre(p)
        elif group == 29:
            evidence = _isolated_pair(p)
        elif group == 31:
            evidence = castle_in_centre(p)
        elif group == 39:
            evidence = bishop_against_knights(p)
        elif group == 47:
            evidence = free_bishop(p)
        elif group == 55:
            evidence = shelter_check(p)
        if evidence:
            return evidence
    return None
