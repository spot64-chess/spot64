"""The engine lines that a coach lesson reads."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import chess

from spot64.learning.tolerance import win_probability

MATE = 10_000
FORCED_MATE = MATE - 100
COUNTED = 10  # half-moves of a line that a lesson reads
# A move is a mistake when the chance to win drops by this much. Below the review's own limit
# (`SOUND_MOVE_WIN_PROBABILITY_LOSS`), because the review has already picked the move and the
# longer search here only takes back what it got wrong.
MISTAKE = 0.05
# Another move is good too when it is this close to the best one, both searched the same way.
GOOD = 0.04
# A lesson offers such a move only when a longer search still puts it this close.
OFFERED = 0.03
# A lesson needs an open game: with less than the first chance to win it was lost already, and with
# more than the second it was won, unless the move takes the chance below `STILL_WON`.
OPEN = (0.30, 0.90)
STILL_WON = 0.75


@dataclass(frozen=True)
class Line:
    """An engine line from one board, with its score for the side to move there."""

    moves: tuple[chess.Move, ...]
    cp: int | None = None  # in Stockfish's centipawns
    mate: int | None = None  # full moves; 0 or less: the side to move is mated

    @property
    def score(self) -> int:
        if self.mate is not None:
            return MATE - self.mate if self.mate > 0 else -MATE - self.mate
        if self.cp is None:
            raise ValueError("An engine line needs a score")
        return self.cp

    @property
    def win(self) -> float:
        """The chance to win for the side to move, from 0 to 1."""
        win = win_probability({"score_cp": self.cp, "score_mate": self.mate})
        if win is None:
            raise ValueError("An engine line needs a score")
        return win


@dataclass(frozen=True)
class Lines:
    """What the engine says about one played move.

    `best` starts on the board before the move and `reply` on the board after it. The best move is
    the one that a search of its own scores highest, because the played move is scored that way
    too. The rest is there only when a lesson can use it: `choices` for a mistake, `before` and
    `answer_played` unless the player missed a mate, and the others for a mistake that neither
    mate nor lost material explains.

    The threat lines start on `threat_board` of a board: of the one after the best move and after
    the played one, in the `answer` lines after the opponent's reply to each, and `before` on that
    of the board before the move. `choices` are the few best moves before the move, best first,
    each scored by a search of its own.
    """

    best: Line
    reply: Line
    threat_best: Line | None = None
    threat_played: Line | None = None
    answer_best: Line | None = None
    answer_played: Line | None = None
    before: Line | None = None
    choices: tuple[Line, ...] = ()
    offers: tuple[Line, ...] = ()  # of `choices`: what a lesson can offer, each searched longer
    # From the board before the move: the best line and the ones after other good replies to it.
    defences: tuple[tuple[chess.Move, ...], ...] = ()
    # The played line, and the ones after the player's other good answers to the reply.
    escapes: tuple[tuple[chess.Move, ...], ...] = ()
    # The opponent's reply when the player passes instead of moving.
    skipped: Line | None = None
    # The same reply after the best move and after each of `offers`, where it is still legal. Each
    # starts with the player's move, and its score is the player's.
    replays: tuple[Line, ...] = ()
    # The capture that makes one of those moves look like a blunder, in the same form.
    tempting: tuple[Line, ...] = ()


def after(root: chess.Board, moves: Sequence[chess.Move]) -> chess.Board:
    board = root.copy()
    for move in moves:
        board.push(move)
    return board


def threat_board(board: chess.Board) -> chess.Board | None:
    """The board if the side to move passed, to see what the other side threatens."""
    if board.is_check() or board.is_game_over():
        return None
    passed = chess.Board(board.fen())
    passed.turn = not passed.turn
    passed.ep_square = None
    return passed


def changes_a_mate(best: Line, reply: Line) -> bool:
    """Whether the played move missed a mate or allowed one that the best move doesn't."""
    return best.score >= FORCED_MATE > -reply.score or -reply.score <= -FORCED_MATE < best.score


def decided(best: Line, reply: Line) -> Literal["lost", "won"] | None:
    """Whether the game was over in all but name. A missed or allowed mate always counts."""
    if changes_a_mate(best, reply):
        return None
    if best.win < OPEN[0]:
        return "lost"
    return "won" if best.win > OPEN[1] and 1 - reply.win > STILL_WON else None


def is_mistake(played: chess.Move, best: Line, reply: Line) -> bool:
    """Whether the played move lowered the chance to win enough, or missed or allowed a mate."""
    if best.moves[0] == played:
        return False
    return changes_a_mate(best, reply) or best.win - (1 - reply.win) >= MISTAKE
