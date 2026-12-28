"""What a move changed on the board, read without an engine.

A line says that something goes wrong. These facts say why the played move is to blame for it, so
each is checked against the moves that were good: what they do too is no reason.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import chess

from spot64.explanations.concepts import static_exchange
from spot64.explanations.motifs.lines import after
from spot64.explanations.motifs.material import difference, pieces_ahead, worth
from spot64.explanations.motifs.threats import Threat

type Standing = tuple[chess.PieceType, chess.Square]  # a piece and where it stands

VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 100,
}
SLIDERS = (chess.QUEEN, chess.ROOK, chess.BISHOP)
OPENS = 3  # squares that a queen, rook or bishop gains when a line opens for it


@dataclass(frozen=True)
class Undone:
    """Something that the moved piece did where it stood, and does no longer.

    `guard`: it guarded `about`. `king`: it stood between its king and the check at the end of
    `shown`. `line`: it stood between an opposing piece and `about`. `way out`: now it stands on the
    square that the piece on `about` needed. `lines`: another pawn could have taken instead, and
    that would have opened lines for `pieces`.
    """

    what: Literal["guard", "king", "line", "way out", "lines"]
    piece: Standing  # the moved piece, where it stood
    about: chess.Square
    shown: tuple[chess.Move, ...] = ()  # the moves that show it, from the played one on
    pieces: tuple[Standing, ...] = ()


def standing(board: chess.Board, square: chess.Square) -> Standing:
    kind = board.piece_type_at(square)
    assert kind is not None
    return kind, square


def to_move(board: chess.Board, side: chess.Color) -> chess.Board:
    """The board with `side` to move, also when the other side is in check."""
    board = board.copy(stack=False)
    if board.turn != side:
        board.turn = side
        board.ep_square = None
    return board


def wins(board: chess.Board, move: chess.Move) -> bool:
    """Whether this capture wins something once all the recaptures are done."""
    return board.is_capture(move) and board.is_legal(move) and static_exchange(board, move) >= 1


def attacked(
    board: chess.Board, square: chess.Square, *, king: bool = False
) -> tuple[Standing, ...]:
    """What the piece on `square` can take with a gain, the most valuable first."""
    side = board.color_at(square)
    assert side is not None
    passed = to_move(board, side)
    found = [
        standing(board, target)
        for target in board.attacks(square) & board.occupied_co[not side]
        if board.piece_type_at(target) != chess.KING
        and wins(passed, _capture(passed, square, target))
    ]
    found.sort(key=lambda piece: (-VALUES[piece[0]], piece[1]))
    their_king = board.king(not side)
    if king and their_king is not None and their_king in board.attacks(square):
        found.insert(0, (chess.KING, their_king))
    return tuple(found)


def attacker(board: chess.Board, square: chess.Square) -> Standing:
    """The least valuable piece that attacks the piece on `square`."""
    side = board.color_at(square)
    return min(
        (standing(board, start) for start in board.attackers(not side, square)),
        key=lambda piece: (VALUES[piece[0]], piece[1]),
    )


def _capture(board: chess.Board, start: chess.Square, end: chess.Square) -> chess.Move:
    last_row = chess.square_rank(end) in (0, 7)
    queen = chess.QUEEN if last_row and board.piece_type_at(start) == chess.PAWN else None
    return chess.Move(start, end, queen)


def forked(board: chess.Board, move: chess.Move) -> tuple[Standing, ...]:
    """The two or more pieces that the moved piece attacks at once; a pawn doesn't count."""
    if move.promotion:
        return ()
    targets = [
        piece
        for piece in attacked(after(board, (move,)), move.to_square, king=True)
        if piece[0] != chess.PAWN
    ]
    return tuple(targets[:3]) if len(targets) > 1 else ()


def still_works(
    root: chess.Board, good: chess.Move, played: chess.Move, reply: chess.Move, threat: Threat
) -> bool:
    """Whether the opponent's reply threatens the same after another move of the player.

    Not if the player can answer it by winning something first.
    """
    board, there = after(root, (good,)), after(root, (played,))
    if not board.is_legal(reply) or board.piece_at(reply.from_square) != there.piece_at(
        reply.from_square
    ):
        return False
    board.push(reply)
    if any(wins(board, move) for move in board.generate_legal_captures()):
        return False
    passed = to_move(board, not root.turn)
    if not passed.is_legal(threat.move):
        return False
    if threat.mate:
        return threat.mate > 1 or after(passed, (threat.move,)).is_checkmate()
    if threat.target:
        return passed.piece_type_at(threat.move.to_square) == threat.target[0] and wins(
            passed, threat.move
        )
    return True


def _guards(board: chess.Board, square: chess.Square, target: chess.Square) -> bool:
    return bool(board.piece_at(square)) and target in board.attacks(square)


def _stands(root: chess.Board, good: Sequence[chess.Move], square: chess.Square) -> bool:
    return all(move.from_square != square for move in good)


def lost_guard(
    root: chess.Board,
    played: chess.Move,
    good: Sequence[chess.Move],
    line: Sequence[chess.Move],
    threat: Threat | None,
) -> Undone | None:
    """A square that the moved piece guarded, on which the opponent now does something.

    `line` starts with the played move and ends where it shows what the move costs. The reply can
    use the square itself. What the opponent takes there later has to be all that the line loses.
    """
    piece = standing(root, played.from_square)
    if piece[0] == chess.KING or len(line) < 2:
        return None
    now, there = after(root, (played,)), after(root, line[:2])
    uses = [(line[1], now, tuple(line[:2]))]
    if threat:
        uses.append((threat.move, to_move(there, not root.turn), tuple(line[:2])))
    if len(line) > 3:
        uses.append((line[3], after(root, line[:3]), tuple(line[:4])))
    before = to_move(root, not root.turn)
    costs = -worth(
        difference(pieces_ahead(root, root.turn), pieces_ahead(after(root, line), root.turn))
    )
    for move, board, shown in uses:
        square = move.to_square
        if square not in root.attacks(piece[1]) or square == played.to_square:
            continue
        if _guards(now, played.to_square, square) or wins(before, move):
            continue
        if board.is_capture(move):
            # The piece must stand there from the start, or the guard was never about it.
            if root.color_at(square) != root.turn or not wins(board, move):
                continue
            if move != line[1] and VALUES[standing(board, square)[0]] < costs:
                continue
        elif move != line[1] or len(line) == 2 or not board.gives_check(move):
            continue  # a check that leads to nothing
        elif static_exchange(board, move) < 0:
            continue
        if all(_keeps(root, other, piece[1], move, board) for other in good):
            return Undone("guard", piece, square, shown)
    return None


def _keeps(
    root: chess.Board,
    good: chess.Move,
    start: chess.Square,
    move: chess.Move,
    there: chess.Board,
) -> bool:
    """Whether the piece from `start` still guards the square after a good move, and it matters."""
    board = after(root, (good,))
    guard = good.to_square if good.from_square == start else start
    if not _guards(board, guard, move.to_square):
        return False
    board = to_move(board, there.turn)
    if board.piece_at(move.from_square) != there.piece_at(move.from_square):
        return True
    # A line that is still closed opens only with the reply, so the square is what counts.
    return not board.is_legal(move) or static_exchange(board, move) < 1 - (
        not board.is_capture(move)
    )


def opened_line(
    root: chess.Board,
    played: chess.Move,
    good: Sequence[chess.Move],
    line: Sequence[chess.Move],
    threat: Threat | None,
    *,
    lost: bool,
) -> Undone | None:
    """A line to the king, or to a piece, that the moved piece kept closed.

    When the line loses material (`lost`), the reply has to use it; a threat isn't enough.
    """
    start = played.from_square
    if not _stands(root, good, start):
        return None
    piece = standing(root, start)
    board = root.copy()
    for i, move in enumerate(line[:4]):
        if i % 2 and len(line) > i + 1:
            king = board.king(root.turn)
            slides = board.piece_type_at(move.from_square) in SLIDERS
            if (
                slides
                and king is not None
                and board.gives_check(move)
                and start in chess.SquareSet(chess.between(move.to_square, king))
                and line[i + 1].from_square == king
                and static_exchange(board, move) >= 0
            ):
                return Undone("king", piece, king, tuple(line[: i + 1]))
        board.push(move)
    if len(line) < 2:
        return None
    uses = [line[1]]
    if threat and not lost:
        uses.append(threat.move)
    for move in uses:
        between = chess.SquareSet(chess.between(move.from_square, move.to_square))
        if start in between and root.color_at(move.to_square) == root.turn:
            return Undone("line", piece, move.to_square, tuple(line[:2]))
    return None


def blocked_way_out(
    root: chess.Board, played: chess.Move, reply: chess.Move, winning: Sequence[chess.Move]
) -> Undone | None:
    """A piece that the opponent's threat wins, whose only way out the played move took.

    `winning` is the line of the threat, from the board after the reply if the player passed.
    """
    board = to_move(after(root, (played, reply)), not root.turn)
    trapping = after(board, winning[:1])
    stood: dict[chess.Square, chess.Square] = {}
    for move in winning[:4]:
        if board.turn == root.turn:
            stood[move.to_square] = stood.pop(move.from_square, move.from_square)
        elif board.is_capture(move) and board.piece_type_at(move.to_square) != chess.PAWN:
            square = stood.get(move.to_square, move.to_square)
            break
        board.push(move)
    else:
        return None
    if square == played.to_square or root.color_at(square) != root.turn:
        return None
    if root.is_capture(played) or played.to_square not in root.attacks(square):
        return None
    if _safe_squares(trapping, square):
        return None
    trapping.remove_piece_at(played.to_square)
    if played.to_square not in _safe_squares(trapping, square):
        return None
    return Undone("way out", standing(root, played.from_square), square, (played, reply))


def _safe_squares(board: chess.Board, square: chess.Square) -> chess.SquareSet:
    return chess.SquareSet(
        move.to_square
        for move in board.generate_legal_moves(chess.BB_SQUARES[square])
        if static_exchange(board, move) >= 0
    )


def opens_lines(root: chess.Board, played: chess.Move, best: chess.Move) -> Undone | None:
    """Two pawns could take, and the better one opens lines for a queen, rook or bishop."""
    if played.to_square != best.to_square or not root.is_capture(played):
        return None
    pawns = root.pieces(chess.PAWN, root.turn)
    if played.from_square not in pawns or best.from_square not in pawns:
        return None
    there, here = after(root, (best,)), after(root, (played,))
    pieces = tuple(
        standing(root, square)
        for square in chess.SquareSet(root.occupied_co[root.turn])
        if root.piece_type_at(square) in SLIDERS
        and len(there.attacks(square)) - len(here.attacks(square)) >= OPENS
    )
    if not pieces:
        return None
    pieces = tuple(sorted(pieces, key=lambda piece: (-VALUES[piece[0]], piece[1])))
    return Undone("lines", standing(root, played.from_square), best.from_square, (best,), pieces)


def check_answered(
    root: chess.Board, played: chess.Move, reply: chess.Move | None
) -> Standing | None:
    """The piece that the opponent attacks by blocking the check of the played move."""
    board = after(root, (played,))
    if reply is None or not board.is_check() or board.is_capture(reply):
        return None
    if board.piece_type_at(reply.from_square) == chess.KING:
        return None
    targets = attacked(after(board, (reply,)), reply.to_square)
    return next((piece for piece in targets if piece[0] != chess.PAWN), None)


def too_early(root: chess.Board, played: chess.Move, best: chess.Move) -> bool:
    """Whether the played capture loses material now and wins some after the best move."""
    if not root.is_capture(played) or static_exchange(root, played) >= 0:
        return False
    if best.from_square == played.from_square or root.gives_check(best):
        return False
    return wins(to_move(after(root, (best,)), root.turn), played)
