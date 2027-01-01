"""What a player's two blind transfer tests say, once the second one is over (#648).

Both tests are counted for the same ideas. A change has a name only when the likely range
of the difference leaves out zero; docs/evaluation/transfer-probes.md explains the counts.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Literal

from sqlmodel import Session, col, select

from spot64.chess.games.clocks import as_utc
from spot64.learning.blind_test import REST, only_rest_ended, player_tests
from spot64.learning.blind_test_models import BlindTest, BlindTestPosition
from spot64.learning.result_rates import difference_bounds


@dataclass(frozen=True)
class Count:
    """Right answers among the positions answered in one test."""

    right: int
    answered: int

    @classmethod
    def of(cls, rows: Sequence[BlindTestPosition]) -> Count:
        return cls(sum(row.passed is True for row in rows), len(rows))


@dataclass(frozen=True)
class Comparison:
    first: Count
    second: Count

    @property
    def change(self) -> Literal["more", "fewer"] | None:
        """More or fewer right answers in the second test, when chance alone hardly explains it."""
        if not self.first.answered or not self.second.answered:
            return None
        low, high = difference_bounds(
            (self.first.right, self.first.answered), (self.second.right, self.second.answered)
        )
        return "more" if low > 0 else "fewer" if high < 0 else None


@dataclass(frozen=True)
class IdeaResult:
    idea: str
    trained: bool
    result: Comparison


@dataclass(frozen=True)
class BlindTestResult:
    trained: Comparison
    untrained: Comparison
    # Positions where nothing special is needed. They have no rating, so they count apart.
    safe: Comparison
    ideas: tuple[IdeaResult, ...]
    # Every answer of the two tests, in the order given.
    first: tuple[BlindTestPosition, ...]
    second: tuple[BlindTestPosition, ...]


def _answers(test: BlindTest, session: Session) -> tuple[BlindTestPosition, ...]:
    return tuple(
        session.exec(
            select(BlindTestPosition)
            .where(
                BlindTestPosition.test_id == test.id,
                col(BlindTestPosition.answered_at).is_not(None),
            )
            .order_by(col(BlindTestPosition.number))
        ).all()
    )


def _rested(row: BlindTestPosition) -> bool:
    """Whether the idea was untrained, or trained long enough before the answer."""
    return row.last_trained_at is None or (
        row.answered_at is not None
        and as_utc(row.last_trained_at) <= as_utc(row.answered_at) - REST
    )


def blind_test_result(player_id: str, session: Session) -> BlindTestResult | None:
    """The result, or None while a test can still come: its answers would be training."""
    tests = player_tests(player_id, session)
    last = next(
        (
            test
            for test in tests
            if test.kind == "second" and test.closed_at is not None and not only_rest_ended(test)
        ),
        None,
    )
    before = next((test for test in tests if test.kind == "first"), None)
    if last is None or before is None:
        return None
    first, second = _answers(before, session), _answers(last, session)
    # The first test measures an idea only before any training on it. Training during a part
    # is saved with the answers that follow, and those don't count.
    measured = [row for row in first if row.last_trained_at is None]
    again = [row for row in second if _rested(row)]

    def compared(ideas: Collection[str | None]) -> Comparison:
        return Comparison(
            Count.of([row for row in measured if row.idea in ideas]),
            Count.of([row for row in again if row.idea in ideas]),
        )

    both = {row.idea for row in measured if row.idea} & {row.idea for row in again if row.idea}
    trained = {row.idea for row in again if row.idea in both and row.last_trained_at is not None}
    return BlindTestResult(
        trained=compared(trained),
        untrained=compared(both - trained),
        safe=compared({None}),
        ideas=tuple(IdeaResult(idea, idea in trained, compared({idea})) for idea in sorted(both)),
        first=first,
        second=second,
    )
