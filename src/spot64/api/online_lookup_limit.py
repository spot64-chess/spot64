"""How many online exact-result lookups may run, per player and across the process.

Each lookup holds a worker thread through up to two requests to the public table
service. The counts live in this process, as the analysis stream limits do
(``spot64.chess.analysis.notifications``); docs/endgame-tables.md states them.
"""

from __future__ import annotations

import threading
import time
from collections import Counter, deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager

MAX_RUNNING = 4
MAX_RUNNING_PER_PLAYER = 1
MAX_STARTED_PER_WINDOW = 10
WINDOW_SECONDS = 60.0


class LookupLimitReached(Exception):
    """The player, or the process, may not start another online lookup now."""


class OnlineLookupLimit:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._running: Counter[str] = Counter()
        # Starts of the last window, oldest first, and how many of them each player made.
        self._starts: deque[tuple[float, str]] = deque()
        self._started: Counter[str] = Counter()

    @contextmanager
    def slot(self, player_id: str) -> Iterator[None]:
        """Hold one of the player's lookup slots, or raise ``LookupLimitReached``."""
        with self._lock:
            now = self._clock()
            # Forget the starts older than the window, so only players who started a
            # lookup in the last minute are held.
            while self._starts and now - self._starts[0][0] >= WINDOW_SECONDS:
                _, player = self._starts.popleft()
                _drop(self._started, player)
            if (
                self._running.total() >= MAX_RUNNING
                or self._running[player_id] >= MAX_RUNNING_PER_PLAYER
                or self._started[player_id] >= MAX_STARTED_PER_WINDOW
            ):
                raise LookupLimitReached
            self._starts.append((now, player_id))
            self._started[player_id] += 1
            self._running[player_id] += 1
        try:
            yield
        finally:
            with self._lock:
                _drop(self._running, player_id)


def _drop(counts: Counter[str], player_id: str) -> None:
    """Count one less, and forget a player at zero."""
    counts[player_id] -= 1
    if not counts[player_id]:
        del counts[player_id]


online_lookups = OnlineLookupLimit()
