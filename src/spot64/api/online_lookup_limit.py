"""How many online exact-result lookups may run, per player and across the process.

Each lookup holds a worker thread through up to two requests to the public table
service. The counts live in this process, as the analysis stream limits do
(``spot64.chess.analysis.notifications``); docs/endgame-tables.md states them.
"""

from __future__ import annotations

import threading
import time
from collections import deque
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
        self._running: dict[str, int] = {}
        self._started: dict[str, deque[float]] = {}

    @contextmanager
    def slot(self, player_id: str) -> Iterator[None]:
        """Hold one of the player's lookup slots, or raise ``LookupLimitReached``."""
        with self._lock:
            now = self._clock()
            # Forget every start older than the window, so only players who started a
            # lookup in the last minute are held.
            for player, times in list(self._started.items()):
                while times and now - times[0] >= WINDOW_SECONDS:
                    times.popleft()
                if not times:
                    del self._started[player]
            if (
                sum(self._running.values()) >= MAX_RUNNING
                or self._running.get(player_id, 0) >= MAX_RUNNING_PER_PLAYER
                or len(self._started.get(player_id, ())) >= MAX_STARTED_PER_WINDOW
            ):
                raise LookupLimitReached
            self._started.setdefault(player_id, deque()).append(now)
            self._running[player_id] = self._running.get(player_id, 0) + 1
        try:
            yield
        finally:
            with self._lock:
                self._running[player_id] -= 1
                if not self._running[player_id]:
                    del self._running[player_id]


online_lookups = OnlineLookupLimit()
