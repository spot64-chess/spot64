"""What a line wins or loses, read where no capture follows."""

from collections.abc import Sequence
from dataclasses import dataclass

import chess

from spot64.explanations.motifs.lines import COUNTED, after
from spot64.explanations.motifs.wording import listed

MINOR = chess.BISHOP  # stands for a knight too: a lesson calls both "a piece"
VALUE = {chess.PAWN: 1, MINOR: 3, chess.ROOK: 5, chess.QUEEN: 9}
NUMBER = {1: "a", 2: "two", 3: "three"}
MOST_TRADED = 3  # pieces; a beginner can't judge "a rook and two pawns for two pieces"


@dataclass(frozen=True)
class Balance:
    """The player's pieces minus the opponent's, by kind, after a number of moves of a line."""

    moves: int
    pieces: dict[int, int]


def pieces_ahead(board: chess.Board, player: chess.Color) -> dict[int, int]:
    def ahead(kind: int) -> int:
        return len(board.pieces(kind, player)) - len(board.pieces(kind, not player))

    return {k: ahead(k) + (ahead(chess.KNIGHT) if k == MINOR else 0) for k in VALUE}


def settled(root: chess.Board, moves: Sequence[chess.Move]) -> int:
    """How many moves of the line to count, so that it doesn't stop in the middle of an exchange."""
    board = root.copy()
    for i, move in enumerate(moves):
        if i + 1 > COUNTED and not board.is_capture(move):
            return i
        board.push(move)
        if i + 1 == COUNTED and (i + 1 == len(moves) or not board.is_capture(moves[i + 1])):
            return COUNTED
    return len(moves)


def quiet_boards(
    root: chess.Board, moves: Sequence[chess.Move], player: chess.Color
) -> list[Balance]:
    """The player's material after each move of a line that no capture answers, first to last.

    An exchange that is still going on after the counted moves is read to its end.
    """
    board, line = root.copy(), moves[: settled(root, moves)]
    captures, counts = [], []
    for move in line:
        captures.append(board.is_capture(move) or move.promotion is not None)
        board.push(move)
        counts.append(pieces_ahead(board, player))
    quiet = [Balance(0, pieces_ahead(root, player))]
    for i, capture in enumerate(captures):
        last = i + 1 == len(line)
        if (last and not capture) or (not last and not captures[i + 1]):
            quiet.append(Balance(i + 1, counts[i]))
        elif last and len(line) < len(moves):
            # The next move takes nothing, so the exchange is over. But a pawn so far down the line
            # proves little: it would hide what happened on the board.
            if abs(worth(difference(quiet[-1].pieces, counts[i]))) > 1:
                quiet.append(Balance(i + 1, counts[i]))
    return quiet


def change(
    root: chess.Board,
    moves: Sequence[chess.Move],
    player: chess.Color,
    within: int | None = None,
) -> dict[int, int]:
    """Pieces won (or lost, below zero) by the player in the first moves of a line, by kind."""
    quiet = quiet_boards(root, moves, player)
    counted = [at.pieces for at in quiet if within is None or at.moves <= within]
    return difference(quiet[0].pieces, counted[-1])


def difference(first: dict[int, int], last: dict[int, int]) -> dict[int, int]:
    return {k: last[k] - first[k] for k in VALUE}


def worth(pieces: dict[int, int]) -> int:
    return sum(VALUE[k] * n for k, n in pieces.items())


def proof(
    root: chess.Board, moves: tuple[chess.Move, ...], player: chess.Color
) -> tuple[chess.Move, ...]:
    """The start of a line, up to the first quiet board with the material of the last one."""
    quiet = quiet_boards(root, moves, player)
    return moves[: next(at.moves for at in quiet if at.pieces == quiet[-1].pieces)]


def exchange(
    root: chess.Board, moves: Sequence[chess.Move], player: chess.Color
) -> tuple[chess.Move, ...]:
    """The start of a line, up to the end of the exchange that the second move belongs to."""
    quiet = quiet_boards(root, moves, player)
    return tuple(moves[: next((at.moves for at in quiet if at.moves >= 2), len(moves))])


def balance(root: chess.Board, moves: Sequence[chess.Move], player: chess.Color) -> int:
    """What these moves win for the player, counted right after the last one."""
    end = after(root, moves)
    return worth(difference(pieces_ahead(root, player), pieces_ahead(end, player)))


def gain(
    root: chess.Board,
    moves: Sequence[chess.Move],
    player: chess.Color,
    within: int | None = None,
) -> int:
    return worth(change(root, moves, player, within))


def material(root: chess.Board, moves: Sequence[chess.Move], player: chess.Color) -> str:
    """What the line wins for the player: "a pawn", "a rook for a knight", "a new queen"."""
    return won(root, after(root, moves[: quiet_boards(root, moves, player)[-1].moves]), player)


def won(root: chess.Board, end: chess.Board, player: chess.Color) -> str:
    """What the player has won on the way from one board to the other."""
    gained = difference(pieces_ahead(root, player), pieces_ahead(end, player))
    if gained[chess.QUEEN] > 0 and end.promoted & end.queens & end.occupied_co[player]:
        return "a new queen"
    names = {kind: chess.piece_name(kind) for kind in VALUE} | {MINOR: _minor(root, end, player)}

    def say(sign: int) -> str:
        return listed(
            "the queen"
            if kind == chess.QUEEN
            else f"{NUMBER.get(n, str(n))} {names[kind]}{'s' if n > 1 else ''}"
            for kind in sorted(gained, key=lambda kind: -VALUE[kind])
            if (n := gained[kind] * sign) > 0
        )

    if min(gained.values()) >= 0:
        return say(1)
    if sum(abs(n) for n in gained.values()) > MOST_TRADED:
        most = next(kind for kind in sorted(gained, key=lambda kind: -VALUE[kind]) if gained[kind])
        given = -sum(VALUE[kind] * n for kind, n in gained.items() if n < 0)
        if gained[most] < 1 or VALUE[most] <= given:
            return "the better side of a trade"
        return f"{'the queen' if most == chess.QUEEN else 'a ' + names[most]} for less"
    return f"{say(1)} for {say(-1)}"


def _minor(root: chess.Board, end: chess.Board, player: chess.Color) -> str:
    """Whether a won or lost minor piece is a knight or a bishop; "piece" when it is both."""

    def ahead(board: chess.Board, kind: int) -> int:
        return len(board.pieces(kind, player)) - len(board.pieces(kind, not player))

    knights, bishops = (
        ahead(end, kind) - ahead(root, kind) for kind in (chess.KNIGHT, chess.BISHOP)
    )
    if knights * bishops > 0 or not knights + bishops:
        return "piece"
    return "knight" if abs(knights) > abs(bishops) else "bishop"
