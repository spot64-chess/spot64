"""Display-only snapshots of the work in an unfinished analysis job."""

import asyncio
from collections.abc import Callable, Iterable, Iterator
from threading import Lock
from typing import TypeVar

from pydantic import BaseModel

from spot64.chess.analysis.review import LiveMoveVerdict

_SCORING_SHARE = 0.7
_DEEPER_SHARE = 0.29  # Only a committed completed job may be done.
_T = TypeVar("_T")


class AnalysisProgress(BaseModel, frozen=True):
    moves_total: int
    moves: tuple[LiveMoveVerdict, ...]
    initial_white_probability: float | None
    share: float


class LiveAnalysis:
    def __init__(
        self, player_id: str | None, moves_total: int, notify: Callable[["LiveAnalysis"], None]
    ) -> None:
        self.player_id = player_id
        self._moves_total = moves_total
        self._notify = notify
        self._loop = asyncio.get_running_loop()
        self._next_wake = 0.0
        self._wake: asyncio.TimerHandle | None = None
        self._lock = Lock()
        self._snapshot: AnalysisProgress | None = None
        self._moves: list[LiveMoveVerdict] = []
        self._initial_white_probability: float | None = None
        self._share = 0.0
        self._deeper_total = 0
        self._deeper_done = 0

    def snapshot(self) -> AnalysisProgress:
        with self._lock:
            if self._snapshot is None:
                self._snapshot = AnalysisProgress(
                    moves_total=self._moves_total,
                    moves=tuple(self._moves),
                    initial_white_probability=self._initial_white_probability,
                    share=self._share,
                )
            return self._snapshot

    def _changed(self) -> None:
        if self._wake is not None:
            return
        now = self._loop.time()
        if now >= self._next_wake:
            self._publish()
        else:
            self._wake = self._loop.call_at(self._next_wake, self._publish)

    def _publish(self) -> None:
        self._wake = None
        self._next_wake = self._loop.time() + 0.1
        self._notify(self)

    def close(self) -> None:
        if self._wake is not None:
            self._wake.cancel()

    def record_verdicts(
        self, verdicts: list[LiveMoveVerdict], initial_white_probability: float | None
    ) -> None:
        with self._lock:
            self._initial_white_probability = initial_white_probability
            self._moves.extend(verdicts)
            self._share = _SCORING_SHARE * len(self._moves) / self._moves_total
            self._snapshot = None
        self._changed()

    def start_deeper_checks(self, total: int) -> None:
        self._deeper_total = total

    def checked(self) -> None:
        self._deeper_done += 1
        self._set_deeper_share(self._deeper_done / self._deeper_total)

    def track_checks(self, items: Iterable[_T]) -> Iterator[_T]:
        for item in items:
            yield item
            self.checked()

    def finish_deeper_checks(self) -> None:
        self._set_deeper_share(1.0)

    def _set_deeper_share(self, fraction: float) -> None:
        with self._lock:
            self._share = _SCORING_SHARE + _DEEPER_SHARE * fraction
            self._snapshot = None
        self._changed()
