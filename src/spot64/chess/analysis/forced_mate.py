"""Whether a move forces a short mate against every legal defence.

An engine line shows one defence. This check plays them all, within fixed limits,
and says ``UNKNOWN`` rather than guess when it can't finish.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

import chess

MAX_ATTACKING_MOVES = 3
# A position needs two earlier occurrences for a repetition draw, four plies apart.
_REPETITION_PLIES = 8
_FIFTY_MOVE_PLIES = 100


class MateVerdict(StrEnum):
    PROVED = "proved"
    # Some defence holds: it outlasts the bound or draws.
    REFUTED = "refuted"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class MateLimits:
    # Reached before the time limit on ordinary machines, so results don't depend on speed.
    positions: int = 20_000
    seconds: float = 2.0


DEFAULT_LIMITS = MateLimits()


class _LimitReached(Exception):
    pass


def check_forced_mate(
    board: chess.Board,
    line: Sequence[str],
    within: int,
    *,
    limits: MateLimits = DEFAULT_LIMITS,
    clock: Callable[[], float] = time.monotonic,
) -> MateVerdict:
    """Whether ``line[0]`` mates within ``within`` moves by its side, whatever the reply.

    ``within`` counts ``line[0]`` and is an upper bound: a shorter mate can exist.
    The rest of ``line`` only decides what to try first. Give ``board`` the moves
    that led to it: without them, a possible repetition draw makes the result unknown.
    """
    if (
        not 1 <= within <= MAX_ATTACKING_MOVES
        or type(board) is not chess.Board
        or board.chess960
        or not board.is_valid()
    ):
        return MateVerdict.UNKNOWN
    replay, moves = board.copy(stack=False), []
    try:
        for uci in line:
            moves.append(replay.push_uci(uci))
    except ValueError:
        # The line belongs to another position.
        return MateVerdict.UNKNOWN
    if not moves or not all(moves):
        return MateVerdict.UNKNOWN
    search = _Search(board.copy(), tuple(moves), limits.positions, clock() + limits.seconds, clock)
    try:
        return search.after_attack(moves[0], within, 0)
    except _LimitReached:
        return MateVerdict.UNKNOWN


@dataclass
class _Search:
    board: chess.Board
    line: tuple[chess.Move, ...]
    positions: int
    deadline: float
    clock: Callable[[], float]
    visited: int = field(default=0, init=False)

    def _push(self, move: chess.Move) -> None:
        self.visited += 1
        if self.visited > self.positions or self.clock() >= self.deadline:
            raise _LimitReached
        self.board.push(move)

    def after_attack(self, move: chess.Move, within: int, ply: int) -> MateVerdict:
        self._push(move)
        try:
            if self.board.is_checkmate():
                return MateVerdict.PROVED
            replies = list(self.board.legal_moves)
            if within == 1 or not replies:
                return MateVerdict.REFUTED
            if (drawn := self._drawn()) is not None:
                return drawn
            verdict = MateVerdict.PROVED
            for reply in replies:
                self._push(reply)
                try:
                    result = self._drawn() or self._attack(within - 1, ply + 2)
                finally:
                    self.board.pop()
                if result == MateVerdict.REFUTED:
                    return result
                if result == MateVerdict.UNKNOWN:
                    verdict = result
            return verdict
        finally:
            self.board.pop()

    def _attack(self, within: int, ply: int) -> MateVerdict:
        verdict = MateVerdict.REFUTED
        for move in self._candidates(within, ply):
            result = self.after_attack(move, within, ply)
            if result == MateVerdict.PROVED:
                return result
            if result == MateVerdict.UNKNOWN:
                verdict = result
        return verdict

    def _candidates(self, within: int, ply: int) -> list[chess.Move]:
        checks: list[chess.Move] = []
        others: list[chess.Move] = []
        for move in self.board.legal_moves:
            (checks if self.board.gives_check(move) else others).append(move)
        # The last move has to mate, so it has to check.
        moves = checks if within == 1 else checks + others
        if ply < len(self.line) and self.line[ply] in moves:
            moves.remove(self.line[ply])
            moves.insert(0, self.line[ply])
        return moves

    def _drawn(self) -> MateVerdict | None:
        """Whether the defender can claim a draw here; ``UNKNOWN`` if only the game tells."""
        reversible = self.board.halfmove_clock
        if reversible >= _FIFTY_MOVE_PLIES or self.board.is_repetition(3):
            return MateVerdict.REFUTED
        if reversible >= _REPETITION_PLIES and len(self.board.move_stack) < reversible:
            return MateVerdict.UNKNOWN
        return None
