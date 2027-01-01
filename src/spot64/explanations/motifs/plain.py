"""Moves and threats in words for someone who can't read chess notation.

"f4" names a move and a square, so a move is told as the piece, where it stands, where it goes and
what it takes. Everything is read from the board. A game file can leave out the sign for a check
or a mate, or get it wrong.
"""

import chess

from spot64.explanations.motifs.threats import Threat


def _whose(side: chess.Color, you: chess.Color) -> str:
    return "your" if side == you else f"{chess.COLOR_NAMES[side].capitalize()}'s"


def move_words(board: chess.Board, move: chess.Move, you: chess.Color) -> str:
    """The move as an instruction: "move your pawn from f5 to f4 with check"."""
    words = _move_words(board, move, you)
    after = board.copy(stack=False)
    after.push(move)
    return f"{words} with check" if after.is_check() and not after.is_checkmate() else words


def takes_back(board: chess.Board, move: chess.Move) -> str:
    """The capture of a piece that has just taken one: "take back on f3 with the bishop from b7"."""
    start, end = chess.square_name(move.from_square), chess.square_name(move.to_square)
    words = f"take back on {end} with the {_name(board, move.from_square)} from {start}"
    return words + (" with check" if board.gives_check(move) else "")


def _move_words(board: chess.Board, move: chess.Move, you: chess.Color) -> str:
    mine, theirs = ("your", "the") if board.turn == you else ("the", "your")
    if board.is_castling(move):
        return f"castle on the {'king' if board.is_kingside_castling(move) else 'queen'}side"
    start, end = chess.square_name(move.from_square), chess.square_name(move.to_square)
    piece = _name(board, move.from_square)
    queen = move.promotion and chess.piece_name(move.promotion)
    if board.is_en_passant(move):
        taken = chess.square_name(chess.square(move.to_square & 7, move.from_square >> 3))
        words = f"use {mine} pawn on {start} to take {theirs} pawn on {taken}"
        return f"{words} in passing, landing on {end}"
    if board.is_capture(move):
        words = f"use {mine} {piece} on {start} to take {theirs} {_name(board, move.to_square)}"
        return f"{words} on {end}" + (f" and become a {queen}" if queen else "")
    words = f"move {mine} {piece} from {start} to {end}"
    return words + (f" and turn it into a {queen}" if queen else "")


def _name(board: chess.Board, square: chess.Square) -> str:
    kind = board.piece_type_at(square)
    assert kind is not None
    return chess.piece_name(kind)


def at(piece: chess.PieceType, square: chess.Square) -> str:
    return f"{chess.piece_name(piece)} on {chess.square_name(square)}"


def mate_words(mate: int | None) -> str:
    return "" if mate in (None, 1) else f" in {mate} moves"


def deed(
    threat: Threat, by: chess.Move, runs: bool, side: chess.Color, you: chess.Color
) -> tuple[str, str]:
    """What `side` does with the move `by`: "chase your knight away" and "chased ...".

    `runs` says that the attacked piece leaves on the next move of the line.
    """
    if threat.mate:
        words = f"threaten{{}} checkmate{mate_words(threat.mate)}"
    elif threat.target is None:
        # A quiet move can win something too, such as a queen that has no way out.
        words = "threaten{} to " + (
            "get a new queen" if threat.promotes == chess.QUEEN else f"win {threat.won}"
        )
    else:
        target = f"{_whose(not side, you)} {chess.piece_name(threat.target[0])}"
        if threat.move.from_square != by.to_square:
            words = f"threaten{{}} {target}"
        elif runs:
            return f"chase {target} away", f"chased {target} away"
        else:
            words = f"attack{{}} {target}"
    return words.format(""), words.format("ed")


def effect(threat: Threat, by: chess.Move, side: chess.Color, you: chess.Color) -> str:
    """What the move `by` of `side` does on the board: "It attacks your knight on d5"."""
    if threat.mate:
        return f"It threatens checkmate{mate_words(threat.mate)}"
    mine, theirs = ("your", "the") if side == you else ("the", "your")
    first = "Then" if side == you else "If you don't stop it,"
    attacker = f"{first} {mine} {at(threat.piece, threat.move.from_square)}"
    if threat.target is None and threat.promotes:
        return f"{attacker} can become a {chess.piece_name(threat.promotes)}"
    if threat.target is None:
        return (
            f"{attacker} can go to {chess.square_name(threat.move.to_square)} and win {threat.won}"
        )
    target = f"{theirs} {at(*threat.target)}"
    if threat.move.from_square == by.to_square:
        return f"It attacks {target}"
    return f"{attacker} can take {target}"
