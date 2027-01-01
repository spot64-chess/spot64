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
LATER = 6  # half-moves of a line in which a move counts as played later
TEMPTING = 2  # pawns that a good move seems to lose
OPENS = 3  # squares that a queen, rook or bishop gains when a line opens for it


@dataclass(frozen=True)
class Undone:
    """Something that the moved piece did where it stood, and does no longer.

    `guard`: it guarded `about`, a square or a piece there.
    `king`: it stood between its king and the check at the end of
    `shown`. `line`: it stood between an opposing piece and `about`. `lines`: another pawn could
    have taken instead, and that would have opened lines for `pieces`.
    """

    what: Literal["guard", "king", "line", "lines"]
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
    """The two or more pieces that the moved piece attacks at once; a pawn doesn't count.

    A piece that can be taken or traded there attacks nothing for long.
    """
    if move.promotion:
        return ()
    there = after(board, (move,))
    if any(
        static_exchange(there, capture) >= 0
        for capture in there.generate_legal_captures(to_mask=chess.BB_SQUARES[move.to_square])
    ):
        return ()
    targets = [
        piece for piece in attacked(there, move.to_square, king=True) if piece[0] != chess.PAWN
    ]
    targets += _left_alone(there, move.to_square, targets)
    return tuple(targets[:3]) if len(targets) > 1 else ()


def _left_alone(
    board: chess.Board, square: chess.Square, targets: Sequence[Standing]
) -> list[Standing]:
    """Pieces that the one on `square` can take as soon as an attacked guard moves away."""
    side = board.color_at(square)
    assert side is not None
    without = to_move(board, side)
    for kind, start in targets:
        if kind != chess.KING:
            without.remove_piece_at(start)
    return [
        standing(board, target)
        for target in board.attacks(square) & board.occupied_co[not side]
        if board.piece_type_at(target) not in (chess.PAWN, chess.KING)
        and standing(board, target) not in targets
        and wins(without, _capture(without, square, target))
    ]


def free_squares(board: chess.Board, square: chess.Square) -> tuple[chess.Move, ...]:
    """The moves that take the piece on `square` out of danger."""
    side = board.color_at(square)
    assert side is not None
    return tuple(
        move
        for move in to_move(board, side).generate_legal_moves(chess.BB_SQUARES[square])
        if static_exchange(board, move) >= 0
    )


def trapped(board: chess.Board, square: chess.Square) -> bool:
    """Whether the piece can be taken with a gain and has no safe square to go to."""
    side = board.color_at(square)
    assert side is not None
    foe = to_move(board, not side)
    return any(
        wins(foe, move) for move in foe.generate_legal_captures(to_mask=chess.BB_SQUARES[square])
    ) and not free_squares(board, square)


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
    replays: Sequence[Sequence[chess.Move]] = (),
) -> Undone | None:
    """A square that the moved piece guarded, on which the opponent now does something.

    `line` starts with the played move and ends where it shows what the move costs. The reply can
    use the square itself. What the opponent takes there later has to be all that the line loses.
    `replays` are the lines after each good move and the same reply.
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
        if move == line[1] and not now.is_capture(move) and static_exchange(now, move) >= 0:
            # The same reply after a good move runs into the piece that still guards the square.
            hits = attacked(there, square)
            useful = threat is not None or any(target[0] != chess.PAWN for target in hits)
            if replays and all(
                _catches(root, found, piece[1], square, useful=useful) for found in replays
            ):
                return Undone("guard", piece, square, shown)
            continue
        if not _guard_mattered(root, board, move, piece[1]):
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


def _catches(
    root: chess.Board,
    replay: Sequence[chess.Move],
    start: chess.Square,
    square: chess.Square,
    *,
    useful: bool,
) -> bool:
    """Whether the piece on `start` wins what the reply brings to `square`.

    An even trade counts too, if the reply is `useful` otherwise and the line makes that trade.
    """
    there, capture = after(root, replay[:2]), chess.Move(start, square)
    return wins(there, capture) or (
        useful and replay[2:3] == (capture,) and there.is_capture(capture)
    )


def _put_back(root: chess.Board, board: chess.Board, start: chess.Square) -> chess.Board:
    """The board with the moved piece also where it stood, to see what it did there."""
    board = board.copy(stack=False)
    if board.piece_at(start) is None:
        board.set_piece_at(start, root.piece_at(start))
    return board


def _guard_mattered(
    root: chess.Board, board: chess.Board, move: chess.Move, start: chess.Square
) -> bool:
    """Whether the move would win less if the piece still guarded the square.

    A pawn that takes a knight wins something however many pieces guard it.
    """
    with_guard = _put_back(root, board, start)
    if not with_guard.is_legal(move):
        return True
    return static_exchange(with_guard, move) < 1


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


def played_later(line: Sequence[chess.Move], move: chess.Move) -> bool:
    """Whether the player makes this move later in the line, before the line gets too long."""
    return move in line[2:LATER:2]


def played_next(root: chess.Board, line: Sequence[chess.Move], move: chess.Move) -> bool:
    """Whether the player could make this move right after the first one, and does so next."""
    return line[2:3] == (move,) and to_move(after(root, line[:1]), root.turn).is_legal(move)


def takes_protected(root: chess.Board, played: chess.Move, reply: chess.Move | None) -> bool:
    """Whether the played move takes a piece that is protected, and loses more than it wins."""
    return bool(
        reply
        and root.is_capture(played)
        and reply.to_square == played.to_square
        and static_exchange(root, played) < 0
    )


def walks_into(root: chess.Board, played: chess.Move, reply: chess.Move | None) -> bool:
    """Whether the played move puts a piece on a square where the opponent wins it."""
    return bool(
        reply
        and not root.is_capture(played)
        and not played.promotion
        and reply.to_square == played.to_square
        and wins(after(root, (played,)), reply)
    )


def other_piece(root: chess.Board, played: chess.Move, good: Sequence[chess.Move]) -> bool:
    """Whether every good move takes the same piece as the played one, with another piece."""
    return root.is_capture(played) and all(
        root.is_capture(move)
        and move.to_square == played.to_square
        and move.from_square != played.from_square
        and root.is_en_passant(move) == root.is_en_passant(played)
        for move in good
    )


def reply_hits(root: chess.Board, line: Sequence[chess.Move]) -> bool:
    """Whether the opponent's reply takes something or gives check."""
    if len(line) < 2:
        return False
    there = after(root, line[:1])
    return there.is_capture(line[1]) or there.gives_check(line[1])


def only_guard(root: chess.Board, line: Sequence[chess.Move]) -> tuple[Standing, Standing] | None:
    """The only guard of a piece, taken by the first move, and the piece that then falls.

    `line` ends where it shows what it wins.
    """
    if len(line) != 3 or not root.is_capture(line[0]) or root.is_en_passant(line[0]):
        return None
    guard, target = line[0].to_square, line[2].to_square
    if target == guard or line[1].from_square == target or line[1].to_square == target:
        return None
    if root.color_at(target) != (not root.turn) or guard not in root.attackers(
        not root.turn, target
    ):
        return None
    if len(root.attackers(not root.turn, target)) != 1:
        return None
    if not after(root, line[:2]).is_capture(line[2]) or wins(root, line[2]):
        return None
    return standing(root, guard), standing(root, target)


def hits_back(
    root: chess.Board, line: Sequence[chess.Move], good: Sequence[chess.Move]
) -> tuple[Standing, Standing] | None:
    """The piece that takes back after a trade, on its new square, and the piece that it attacks.

    The attacked piece has to move away in the line, and no good move makes the same trade.
    """
    if len(line) < 3 or not root.is_capture(line[0]) or line[1].to_square != line[0].to_square:
        return None
    if any(move.to_square == line[0].to_square for move in good):
        return None
    there = after(root, line[:2])
    square = line[1].to_square
    for target in attacked(there, square):
        if target[0] == chess.PAWN or target[1] in root.attacks(line[1].from_square):
            continue
        if any(move.from_square == target[1] for move in line[2:6:2]):
            return standing(there, square), target
    return None


def escapes(
    root: chess.Board, line: Sequence[chess.Move], good: Sequence[chess.Move]
) -> Standing | None:
    """The opposing piece that every good move takes, and that the reply moves out of reach."""
    if len(line) < 2:
        return None
    square, there = line[1].from_square, after(root, line[:2])
    if line[2:3] and line[2].to_square == line[1].to_square:
        return None  # it is taken there instead
    if any(
        wins(there, move)
        for move in there.generate_legal_captures(to_mask=chess.BB_SQUARES[line[1].to_square])
    ):
        return None
    if root.color_at(square) != (not root.turn) or root.piece_type_at(square) == chess.PAWN:
        return None
    if any(move.to_square != square or static_exchange(root, move) < 0 for move in good):
        return None
    return standing(root, square)


def looks_like_blunder(root: chess.Board, move: chess.Move) -> chess.Move | None:
    """The capture with which the opponent seems to win more than the move took."""
    taken = root.piece_type_at(move.to_square)
    earned = VALUES[taken] if taken else 0
    there = after(root, (move,))
    captures = [(static_exchange(there, reply), reply) for reply in there.generate_legal_captures()]
    if not captures:
        return None
    lost, reply = max(captures, key=lambda found: (found[0], found[1].uci()))
    return reply if lost - earned >= TEMPTING else None


def goes_back(line: Sequence[chess.Move]) -> bool:
    """Whether the moved piece returns to where it came from with the player's next move."""
    return line[2:3] == (chess.Move(line[0].to_square, line[0].from_square),)


def detour(root: chess.Board, line: Sequence[chess.Move], best: chess.Move) -> int:
    """How many moves the piece of the played move takes to the square that the best move reaches
    with the same piece in one. Zero if it doesn't get there."""
    if line[0].from_square != best.from_square or root.is_capture(best):
        return 0
    stands = best.from_square
    moves = 0
    for move in line[:LATER:2]:
        if move.from_square == stands:
            stands, moves = move.to_square, moves + 1
            if stands == best.to_square:
                return moves
    return 0
