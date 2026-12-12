"""Development and piece placement in the first twelve displayed plies."""

from collections.abc import Sequence
from itertools import combinations

import chess

from spot64.explanations.reviewed_guards import guards
from spot64.explanations.reviewed_proof import IdeaMatch

GROUPS = frozenset({4, 5, 15, 16, 21, 33, 35, 43, 45, 49, 54})
type Line = Sequence[chess.Board]
sq = chess.square_name


def _name(board: chess.Board, square: chess.Square) -> str:
    piece = board.piece_at(square)
    assert piece is not None
    return chess.piece_name(piece.piece_type)


def _piece(board: chess.Board, square: chess.Square) -> str:
    return f"{_name(board, square)} on {sq(square)}"


def _side(color: chess.Color) -> str:
    return "White" if color else "Black"


def _move(boards: Line, ply: int) -> str:
    return boards[ply - 1].variation_san([boards[ply].peek()])


def _reach(board: chess.Board, square: chess.Square) -> chess.SquareSet:
    color = board.color_at(square)
    assert color is not None
    return board.attacks(square) & board.pin(color, square)


def _new_reach(before: chess.Board, after: chess.Board) -> chess.SquareSet:
    move = after.peek()
    return _reach(after, move.to_square) - _reach(before, move.from_square)


def _targets(board: chess.Board, squares: chess.SquareSet, color: chess.Color) -> list[int]:
    occupied = squares & board.occupied_co[color]
    return sorted(occupied, key=lambda s: board.piece_type_at(s) or 0, reverse=True)


def _home_minors(board: chess.Board, side: chess.Color) -> chess.SquareSet:
    homes = chess.BB_RANK_1 if side else chess.BB_RANK_8
    return chess.SquareSet(
        (
            (board.knights & (chess.BB_FILES[1] | chess.BB_FILES[6]))
            | (board.bishops & (chess.BB_FILES[2] | chess.BB_FILES[5]))
        )
        & board.occupied_co[side]
        & homes
    )


def _clear_for_castling(boards: Line, ply: int) -> IdeaMatch | None:
    if ply + 2 >= len(boards):
        return None
    before, after, reply, last = boards[ply - 1 : ply + 3]
    side = before.turn
    move, castle = after.peek(), last.peek()
    origin = move.from_square
    if origin not in _home_minors(before, side) or not reply.is_castling(castle):
        return None
    rank = chess.square_rank(castle.from_square)
    corner = chess.square(7 if reply.is_kingside_castling(castle) else 0, rank)
    path = chess.between(castle.from_square, corner)
    if before.occupied & path != chess.BB_SQUARES[origin] or after.occupied & path:
        return None
    rook = chess.square(5 if reply.is_kingside_castling(castle) else 3, rank)
    return IdeaMatch(
        ply - 1,
        ply + 2,
        f"{_side(side)}’s {_piece(before, origin)} is the last piece between "
        f"the king and the rook on {sq(corner)}.",
        f"{_move(boards, ply)} clears the way for {_move(boards, ply + 2)}, "
        f"bringing the king to {sq(castle.to_square)} and the rook to {sq(rook)}.",
    )


def _development(group: int, boards: Line, ply: int) -> IdeaMatch | None:
    before, after = boards[ply - 1], boards[ply]
    side = before.turn
    move = after.peek()
    dest = move.to_square
    # Compare the same pieces at the root and at the move. A trade during the
    # line must not manufacture a development lead.
    own = _home_minors(before, side)
    waiting = _home_minors(before, not side) & _home_minors(boards[0], not side)
    gap = len(waiting) - len(own)
    if gap <= 0 or len(_home_minors(boards[0], side)) >= len(_home_minors(boards[0], not side)):
        return None
    if group == 43 and gap != 1:
        return None
    piece = before.piece_type_at(move.from_square)
    file = chess.BB_FILES[chess.square_file(dest)]
    central_file = chess.square_file(dest) in (3, 4)
    if group == 5 and (
        not central_file or piece != chess.ROOK or file & after.pieces_mask(chess.PAWN, side)
    ):
        return None
    if piece not in (chess.KNIGHT, chess.BISHOP, chess.ROOK):
        return None
    if group != 5 and dest in after.checkers():
        king = after.king(not side)
        assert king is not None
        effect = f"gives check to the king on {sq(king)}"
    elif (
        piece == chess.ROOK
        and central_file
        and chess.square_file(move.from_square) != chess.square_file(dest)
    ):
        targets = _targets(after, _new_reach(before, after) & file, not side)
        if targets:
            effect = f"attacks the {_piece(after, targets[0])} along the {sq(dest)[0]}-file"
        else:
            supported = _new_reach(before, after) & file & after.pieces(chess.PAWN, side)
            if not supported or group == 5:
                return None
            pawn = next(iter(supported))
            if not guards(after, dest, pawn):
                return None
            effect = f"backs the pawn on {sq(pawn)} along the {sq(dest)[0]}-file"
    else:
        return None
    for rook in before.pieces(chess.ROOK, not side):
        for idle in waiting & before.attacks(rook):
            if chess.square_rank(rook) != chess.square_rank(idle) or dest in (rook, idle):
                continue
            observation = (
                f"{_side(not side)}’s {_piece(before, idle)} blocks the rook on {sq(rook)} "
                "along the back rank."
            )
            action = f"With {_move(boards, ply)}, {_side(side)}’s {_piece(after, dest)} {effect}"
            if group == 5:
                if ply + 1 >= len(boards):
                    continue
                reply = boards[ply + 1].peek()
                if (
                    reply.from_square != idle
                    or after.is_capture(reply)
                    or chess.square_rank(reply.to_square) == chess.square_rank(idle)
                ):
                    continue
                return IdeaMatch(
                    ply - 1,
                    ply + 1,
                    observation,
                    f"{action} while {_side(not side)} brings the {_name(before, idle)} "
                    f"out with {_move(boards, ply + 1)}.",
                )
            return IdeaMatch(ply - 1, ply, observation, f"{action}.")
    return None


def _back_wing_pawn(boards: Line, ply: int) -> IdeaMatch | None:
    before, after = boards[ply - 1], boards[ply]
    queen_move = after.peek()
    q = queen_move.to_square
    file = chess.square_file(q)
    side = before.turn
    if file in (3, 4) or file == chess.square_file(queen_move.from_square):
        return None
    pawns = _reach(after, q) & chess.BB_FILES[file] & after.pieces(chess.PAWN, side)
    for pawn in pawns:
        if (pawn > q) != side:
            continue
        for end in range(ply + 2, len(boards), 2):
            middle, last = boards[end - 1], boards[end]
            move = last.peek()
            if middle.color_at(pawn) != side or middle.color_at(q) != side:
                break
            if move.from_square == q:
                q = move.to_square
                if chess.square_file(q) != file:
                    break
            elif move.from_square == pawn:
                if chess.square_file(move.to_square) == file and guards(last, q, move.to_square):
                    return IdeaMatch(
                        ply,
                        end,
                        f"With {_move(boards, ply)}, {_side(side)} brings the queen "
                        f"behind the pawn on {sq(pawn)}.",
                        f"When the pawn advances with {_move(boards, end)}, "
                        f"the queen on {sq(q)} guards {sq(move.to_square)} along the file.",
                    )
                break
    return None


def _queen(group: int, boards: Line, ply: int) -> IdeaMatch | None:
    before, after = boards[ply - 1], boards[ply]
    move = after.peek()
    q = move.to_square
    if before.piece_type_at(move.from_square) != chess.QUEEN or before.is_capture(move):
        return None
    if group == 15 and (push := _back_wing_pawn(boards, ply)) is not None:
        return push
    side = before.turn
    wing = chess.square_file(q)
    new = _new_reach(before, after)
    for end in range(ply + 2, len(boards), 2):
        middle, last = boards[end - 1], boards[end]
        if middle.piece_at(q) != chess.Piece(chess.QUEEN, side):
            break
        follow = last.peek()
        target = follow.to_square
        if group == 15:
            # Both the queen and the action it supports must be on the same wing.
            if wing in (3, 4) or chess.square_file(target) not in (
                range(3) if wing < 3 else range(5, 8)
            ):
                if follow.from_square == q:
                    break
                continue
        opening = (
            f"{_side(side)} moves the queen from {sq(move.from_square)} to {sq(q)} "
            f"with {_move(boards, ply)}."
        )
        if follow.from_square == q:
            if (
                target in new
                and after.piece_at(target) == middle.piece_at(target)
                and middle.is_capture(follow)
            ):
                route = (
                    "along the file"
                    if chess.square_file(q) == chess.square_file(target)
                    else "along the rank"
                    if chess.square_rank(q) == chess.square_rank(target)
                    else "along the diagonal"
                )
                return IdeaMatch(
                    ply,
                    end,
                    opening,
                    f"That opens a path {route} to the {_piece(middle, target)}, "
                    f"which the queen takes with {_move(boards, end)}.",
                )
            break
        if group == 15 and target in new and target in last.checkers() and guards(last, q, target):
            return IdeaMatch(
                ply,
                end,
                opening,
                f"The queen now guards {sq(target)}, where the {_name(last, target)} "
                f"gives check with {_move(boards, end)}.",
            )
    return None


def _coordination(boards: Line, ply: int) -> IdeaMatch | None:
    if ply + 2 >= len(boards):
        return None
    before, after, reply, last = boards[ply - 1 : ply + 3]
    move, take, back = after.peek(), reply.peek(), last.peek()
    defended = take.to_square
    if (
        before.is_capture(move)
        or before.piece_type_at(move.from_square) == chess.KING
        or defended not in _new_reach(before, after)
        or before.color_at(defended) != before.turn
        or not before.is_attacked_by(not before.turn, defended)
        or not after.is_capture(take)
        or after.is_en_passant(take)
        or back.from_square != move.to_square
        or back.to_square != defended
    ):
        return None
    return IdeaMatch(
        ply,
        ply + 2,
        f"With {_move(boards, ply)}, {_side(before.turn)} uses the "
        f"{_piece(after, move.to_square)} to guard the {_piece(before, defended)}.",
        f"When the {_piece(after, take.from_square)} takes on {sq(defended)}, "
        f"the new defender takes it back with {_move(boards, ply + 2)}.",
    )


def _drive_off_attacker(boards: Line, ply: int) -> IdeaMatch | None:
    if ply + 1 >= len(boards):
        return None
    before, after, reply = boards[ply - 1 : ply + 2]
    push, retreat = after.peek(), reply.peek()
    pawn, attacker = push.to_square, retreat.from_square
    if (
        after.piece_type_at(pawn) != chess.PAWN
        or before.is_capture(push)
        or after.piece_type_at(attacker)
        not in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
        or attacker not in _new_reach(before, after)
        or retreat.to_square == pawn
        or retreat.to_square in _reach(reply, pawn)
        or after.is_capture(retreat)
        or after.is_check()
    ):
        return None
    for target in _targets(before, _reach(before, attacker), before.turn):
        if before.piece_type_at(target) in (
            chess.BISHOP,
            chess.KNIGHT,
            chess.ROOK,
            chess.QUEEN,
        ) and target in _reach(after, attacker) - _reach(reply, retreat.to_square):
            return IdeaMatch(
                ply - 1,
                ply + 1,
                f"The {_piece(before, attacker)} is attacking {_side(before.turn)}’s "
                f"{_piece(before, target)}.",
                f"The pawn attacks back with {_move(boards, ply)}, and after "
                f"{_move(boards, ply + 1)} the {_name(before, attacker)} "
                f"no longer attacks the {_name(before, target)}.",
            )
    return None


def _clear_path(boards: Line, ply: int) -> IdeaMatch | None:
    if ply + 2 >= len(boards):
        return None
    before, after, reply, last = boards[ply - 1 : ply + 3]
    move, follow = after.peek(), last.peek()
    origin = move.from_square
    slider = reply.piece_at(follow.from_square)
    if (
        slider is None
        or slider.piece_type not in (chess.ROOK, chess.BISHOP, chess.QUEEN)
        or before.piece_at(follow.from_square) != slider
        or follow.from_square == move.to_square
        or reply.color_at(move.to_square) != before.turn
        or not chess.between(follow.from_square, follow.to_square) & chess.BB_SQUARES[origin]
    ):
        return None
    targets = _targets(last, _new_reach(reply, last), not before.turn)
    if not targets:
        return None
    name = chess.piece_name(slider.piece_type)
    return IdeaMatch(
        ply,
        ply + 2,
        f"With {_move(boards, ply)}, {_side(before.turn)} moves the {_name(before, origin)} "
        f"out of the way of the {name} on {sq(follow.from_square)}.",
        f"That {name} goes through {sq(origin)} to {sq(follow.to_square)} "
        f"with {_move(boards, ply + 2)}, attacking the {_piece(last, targets[0])}.",
    )


def _initiative(boards: Line, ply: int) -> IdeaMatch | None:
    if ply + 1 >= len(boards):
        return None
    before, after, reply = boards[ply - 1 : ply + 2]
    move, escape = after.peek(), reply.peek()
    dest, target = move.to_square, escape.from_square
    if (
        before.piece_type_at(move.from_square) not in (chess.BISHOP, chess.KNIGHT, chess.ROOK)
        or after.piece_type_at(target) not in (chess.ROOK, chess.QUEEN)
        or target not in _new_reach(before, after)
        or after.is_capture(escape)
        or reply.is_check()
        or escape.to_square in _reach(reply, dest)
        or after.is_check()
    ):
        return None
    guard = next((s for s in after.attackers(before.turn, dest) if guards(after, s, dest)), None)
    if guard is None:
        return None
    return IdeaMatch(
        ply,
        ply + 1,
        f"With {_move(boards, ply)}, {_side(before.turn)} attacks the {_piece(after, target)} "
        f"with the {_piece(after, dest)}.",
        f"The {_piece(after, guard)} guards {sq(dest)}, and {_side(after.turn)} "
        f"moves the {_name(after, target)} out of the {_name(after, dest)}’s reach "
        f"with {_move(boards, ply + 1)}.",
    )


def _tie_down(boards: Line, ply: int) -> IdeaMatch | None:
    if ply + 1 >= len(boards):
        return None
    before, after, reply = boards[ply - 1 : ply + 2]
    move, defence = after.peek(), reply.peek()
    dest = move.to_square
    if (
        after.piece_type_at(dest) not in (chess.ROOK, chess.BISHOP, chess.QUEEN)
        or after.is_check()
        or after.is_capture(defence)
        or reply.is_check()
        or after.piece_type_at(defence.from_square) == chess.KING
    ):
        return None
    defended = _reach(reply, defence.to_square)
    if dest in defended:
        return None
    previous = _reach(after, defence.from_square)
    targets = _targets(reply, _reach(reply, dest) & defended, not before.turn)
    for a, b in combinations(targets, 2):
        if (
            a in previous
            and b in previous
            or not {a, b}.intersection(_new_reach(before, after))
            or not {a, b}.issubset(_reach(after, dest))
            or not all(guards(reply, defence.to_square, target) for target in (a, b))
        ):
            continue
        return IdeaMatch(
            ply,
            ply + 1,
            f"{_side(before.turn)} plays {_move(boards, ply)}, aiming the {_piece(after, dest)} "
            f"at the {_piece(reply, a)} and the {_piece(reply, b)}.",
            f"{_side(after.turn)} answers with {_move(boards, ply + 1)}, "
            f"putting the {_piece(reply, defence.to_square)} where it guards both.",
        )
    return None


def _passed(board: chess.Board, pawn: chess.Square, side: chess.Color) -> bool:
    return not any(
        abs(chess.square_file(enemy) - chess.square_file(pawn)) <= 1
        and (chess.square_rank(enemy) - chess.square_rank(pawn)) * (1 if side else -1) > 0
        for enemy in board.pieces(chess.PAWN, not side)
    )


def _file_counterplay(boards: Line, ply: int) -> IdeaMatch | None:
    before, after = boards[ply - 1], boards[ply]
    side = before.turn
    move = after.peek()
    pawn = move.to_square
    rooks = after.pieces(chess.ROOK, not side) & chess.BB_FILE_D
    if (
        len(rooks) != 2
        or after.piece_type_at(pawn) != chess.PAWN
        or not before.is_capture(move)
        or not _passed(after, pawn, side)
        or _passed(before, move.from_square, side)
    ):
        return None
    for rook in after.pieces(chess.ROOK, side) & chess.BB_FILES[chess.square_file(pawn)]:
        if (rook > pawn) == side or not guards(after, rook, pawn):
            continue
        return IdeaMatch(
            ply,
            ply,
            f"{_side(not side)} has two rooks on the d-file, but {_move(boards, ply)} "
            f"gives {_side(side)} a passed pawn on {sq(pawn)}.",
            f"The rook on {sq(rook)} guards it from behind, and no opposing pawn "
            "is ahead of it on its own file or either neighbouring file.",
        )
    return None


def _contest_file(boards: Line, ply: int) -> IdeaMatch | None:
    before, after = boards[ply - 1], boards[ply]
    move = after.peek()
    d = move.to_square
    if (
        not (chess.BB_FILE_D & chess.BB_SQUARES[d])
        or after.pawns & chess.BB_FILE_D
        or before.piece_type_at(move.from_square) != chess.ROOK
    ):
        return None
    opponents = _reach(after, d) & after.pieces(chess.ROOK, after.turn) & chess.BB_FILE_D
    for opponent in opponents:
        for end in range(ply + 1, len(boards) - 1):
            reply, last = boards[end], boards[end + 1]
            take, back = reply.peek(), last.peek()
            if take.from_square == opponent and take.to_square == d:
                if back.to_square == d and reply.piece_type_at(back.from_square) == chess.ROOK:
                    return IdeaMatch(
                        ply,
                        end + 1,
                        f"With {_move(boards, ply)}, {_side(before.turn)} puts a rook on {sq(d)} "
                        f"facing the rook on {sq(opponent)} along the open d-file.",
                        f"When that rook takes on {sq(d)}, the other rook takes back with "
                        f"{_move(boards, end + 1)} and stays on the file.",
                    )
                break
            if take.from_square in (d, opponent) or take.to_square in (d, opponent):
                break
    return None


def find(group: int, boards: Sequence[chess.Board], cp_white: int) -> IdeaMatch | None:
    """Return the final evidence ply and the two sentences it supports."""
    if group not in GROUPS or abs(cp_white) < 50:
        return None
    line = boards[:13]
    side = cp_white > 0
    for ply in range(1, len(line)):
        if line[ply - 1].turn != side:
            continue
        if group == 4:
            evidence = _clear_for_castling(line, ply)
        elif group in (5, 43):
            evidence = _development(group, line, ply)
        elif group in (15, 35, 49):
            evidence = _queen(group, line, ply)
        elif group == 21:
            evidence = _file_counterplay(line, ply) or _contest_file(line, ply)
        elif group == 16:
            evidence = _coordination(line, ply) or _drive_off_attacker(line, ply)
        elif group == 33:
            evidence = _clear_path(line, ply)
        elif group == 45:
            evidence = _initiative(line, ply)
        else:
            evidence = _tie_down(line, ply)
        if evidence is not None:
            return evidence
    return None
