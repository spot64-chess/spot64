"""What a checkpoint position's explanation states about the board, checked without an engine.

An explanation is the author's text, but two kinds of statement in it can be checked:

- a move in notation (``Rxc7``, ``Bf3+``, ``Re1#``) is legal, and a ``+`` or ``#``
  matches the check or mate it gives, in a position the sentence can mean;
- a piece on a square ("the knight on e2", "White's rook on d3", "the a3-pawn")
  stands there in one of those positions.

A sentence can mean the checkpoint position, the position after an accepted answer,
either of them with the turn passed (a threat the other side makes), and the
positions its own moves reach in order, each one directly or after one reply the
prose gives in words. Everything else (plans, words such as "defends", moves written
in words) stays the author's.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator

import chess

from spot64.explanations.move_text import SAN_TOKEN

_MOVE = re.compile(SAN_TOKEN)
# A period after a move number ("2. Kd3", "1... Qxg1+") does not end a sentence.
_SENTENCE_END = re.compile(r"(?<!\d\.)(?<!\d\.\.\.)(?<=[.;!?])\s+")
_PIECES = {
    "king": chess.KING,
    "queen": chess.QUEEN,
    "rook": chess.ROOK,
    "bishop": chess.BISHOP,
    "knight": chess.KNIGHT,
    "pawn": chess.PAWN,
}
_SIDE = r"(?:(?P<side>white|black)(?:['’]s)?\s+(?:own\s+)?)?"
_PIECE = r"(?P<piece>king|queen|rook|bishop|knight|pawn)"
_SQUARE = r"(?P<square>(?-i:[a-h][1-8]))"
# "the knight on e2", "White's rook on d3", and "the a3-pawn".
_PIECE_ON_SQUARE = (
    re.compile(rf"(?i:(?<!\w){_SIDE}{_PIECE}\s+on\s+{_SQUARE}(?!\w))"),
    re.compile(rf"(?i:(?<!\w){_SIDE}{_SQUARE}-{_PIECE}(?!\w))"),
)


def explanation_problem(fen: str, answers: Iterable[str], text: str) -> str | None:
    """The first statement the explanation makes that no position it describes supports."""
    start = chess.Board(fen)
    roots = [start]
    # Answers are found by their text: a kept file may hold one no board can read.
    legal = {move.uci(): move for move in start.legal_moves}
    for uci in answers:
        if (move := legal.get(uci)) is not None:
            after = start.copy(stack=False)
            after.push(move)
            roots.append(after)
    roots += [passed for board in list(roots) if (passed := _passed(board)) is not None]
    for sentence in _SENTENCE_END.split(text):
        described = list(roots)
        last: chess.Board | None = None
        for token in _MOVE.finditer(sentence):
            reached = _play(token, last, roots)
            if reached is None:
                return (
                    f"The explanation names {token.group(0)}, but that move is not legal, "
                    "or does not give that check or mate, in any position it describes"
                )
            described.append(reached)
            last = reached
        for pattern in _PIECE_ON_SQUARE:
            for claim in pattern.finditer(sentence):
                if not any(_stands(board, claim) for board in described):
                    side = f"{claim['side'].capitalize()} " if claim["side"] else ""
                    return (
                        f"The explanation puts a {side}{claim['piece'].lower()} on "
                        f"{claim['square']}, but no position it describes has one there"
                    )
    return None


def _passed(board: chess.Board) -> chess.Board | None:
    """The board with the turn passed, for a threat the other side makes."""
    if board.is_check():
        return None
    passed = board.copy(stack=False)
    passed.push(chess.Move.null())
    return passed


def _play(
    token: re.Match[str], last: chess.Board | None, roots: list[chess.Board]
) -> chess.Board | None:
    for board in _candidates(last, roots):
        try:
            move = board.parse_san(token["san"])
        except ValueError:
            continue
        # Like the narrator's move check: a mark must be the move's own, and no mark claims nothing.
        if token["suffix"] and not board.san(move).endswith(token["suffix"]):
            continue
        reached = board.copy(stack=False)
        reached.push(move)
        return reached
    return None


def _candidates(last: chess.Board | None, roots: list[chess.Board]) -> Iterator[chess.Board]:
    if last is not None:
        yield last
    yield from roots
    if last is not None:
        # One reply between two named moves may be given in words ("drives the king back").
        for reply in last.legal_moves:
            after = last.copy(stack=False)
            after.push(reply)
            yield after


def _stands(board: chess.Board, claim: re.Match[str]) -> bool:
    piece = board.piece_at(chess.parse_square(claim["square"]))
    if piece is None or piece.piece_type != _PIECES[claim["piece"].lower()]:
        return False
    return claim["side"] is None or piece.color == (claim["side"].lower() == "white")
