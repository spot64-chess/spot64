"""The foundations path: Spot64's own course of units, and the rules of its checkpoints.

The path is one format 3 lesson pack file shipped beside this module. Spot64
installs it for each player as a built-in pack and checks it with the engine
like any pack. This module holds the rules that do not need a database or an
engine: which positions an attempt draws, how an attempt is scored, when a
retry opens and what state a unit is in. The records are in
``curriculum_models``; the API is ``spot64.api.foundations``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Literal

from spot64.learning.concept_graph import load_concept_graph
from spot64.learning.curriculum_models import CheckpointAttempt
from spot64.learning.diagnosis.trust import TRUSTED_CODES
from spot64.lesson_packs.schema import (
    UnitChapter,
    UnitCoursePackDocument,
    UnitLessonPage,
    parse_pack,
    position_key,
)

PATH_FILE = Path(__file__).with_name("foundations-path.json")
PATH_PACK_ID = "spot64-foundations"
# How long after a failed attempt the next one may start.
RETRY_WAIT = timedelta(hours=24)

UnitState = Literal[
    "checking", "unavailable", "ready", "in_progress", "waiting", "passed", "used_up"
]


def read_path() -> tuple[bytes, UnitCoursePackDocument]:
    """The shipped path file and its document; a file that is not the path is a build error."""
    return _read_path(PATH_FILE)


@cache
def _read_path(path: Path) -> tuple[bytes, UnitCoursePackDocument]:
    raw = path.read_bytes()
    document = parse_pack(raw)
    if not isinstance(document, UnitCoursePackDocument) or document.id != PATH_PACK_ID:
        raise RuntimeError(f"{path} is not a format 3 pack with the id {PATH_PACK_ID!r}")
    return raw, document


@dataclass(frozen=True)
class Pools:
    """A unit's checkpoint positions, in file order: its own and those reviewing earlier units."""

    own: tuple[UnitLessonPage, ...]
    review: tuple[UnitLessonPage, ...]

    def enough_for(self, unit: UnitChapter) -> bool:
        numbers = unit.checkpoint
        if numbers is None:
            raise ValueError(f"Chapter {unit.id!r} is not a unit")
        return (
            len(self.own) >= numbers.positions - numbers.review
            and len(self.review) >= numbers.review
        )


def pools(
    unit: UnitChapter,
    usable: set[str] | None = None,
    seen_pages: set[str] | None = None,
    seen_positions: set[str] | None = None,
) -> Pools:
    """The unit's positions that are usable (checked on this computer) and not yet seen.

    ``None`` leaves that condition out. A position is seen when any attempt showed
    it, by page ID or by position, whether or not it was answered.
    """

    def keep(page: UnitLessonPage) -> bool:
        return (
            (usable is None or page.id in usable)
            and (seen_pages is None or page.id not in seen_pages)
            and (seen_positions is None or position_key(page.fen) not in seen_positions)
        )

    positions = [page for page in unit.checkpoint_positions() if keep(page)]
    return Pools(
        own=tuple(page for page in positions if unit.is_own(page)),
        review=tuple(page for page in positions if not unit.is_own(page)),
    )


def units_for_code(document: UnitCoursePackDocument, code: str) -> list[UnitChapter]:
    """The units teaching what a trusted diagnosis code is about, through the concept graph.

    Only a code that passed the measured trust gate may lead to a unit: any other
    raises. A trusted code whose concepts no unit teaches has none, said plainly.
    """
    if code not in TRUSTED_CODES:
        raise ValueError(f"{code!r} is not a trusted diagnosis code, so it suggests no unit")
    concepts = set(load_concept_graph().linked_concepts("diagnosis_codes", code))
    return [unit for unit in document.units() if concepts & set(unit.concepts)]


def review_places(positions: int, review: int) -> set[int]:
    """Where an attempt's review positions go: spread out, so review is not all at the end."""
    return {(index + 1) * positions // (review + 1) for index in range(review)}


def draw(unit: UnitChapter, unseen: Pools) -> list[tuple[UnitLessonPage, bool]]:
    """An attempt's positions in order, each with whether it reviews an earlier unit.

    It takes the first unseen positions of each pool in file order. The caller
    checks ``unseen.enough_for(unit)`` first.
    """
    numbers = unit.checkpoint
    if numbers is None or not unseen.enough_for(unit):
        raise ValueError(f"Unit {unit.id!r} has too few unseen positions for an attempt")
    own = iter(unseen.own)
    review = iter(unseen.review)
    places = review_places(numbers.positions, numbers.review)
    return [
        (next(review), True) if index in places else (next(own), False)
        for index in range(numbers.positions)
    ]


def finish(attempt: CheckpointAttempt, correct: int, now: datetime) -> None:
    """Close an attempt whose positions are all answered: passed, or failed with a retry date."""
    attempt.finished_at = now
    if correct >= attempt.pass_mark:
        attempt.state = "passed"
        attempt.retry_from = None
    else:
        attempt.state = "failed"
        attempt.retry_from = now + RETRY_WAIT


@dataclass(frozen=True)
class UnitStatus:
    state: UnitState
    # Why a checkpoint cannot start now, in the player's terms.
    reason: str | None = None
    passed_version: str | None = None
    retry_from: datetime | None = None
    open_attempt: str | None = None


def unit_status(
    unit: UnitChapter,
    pack_state: str,
    pack_reason: str | None,
    attempts: Sequence[CheckpointAttempt],
    usable: Pools,
    unseen: Pools,
    now: datetime,
) -> UnitStatus:
    """What a player can do with a unit's checkpoint now.

    ``attempts`` are the player's attempts at this unit, oldest first; ``usable``
    are the unit's positions checked on this computer and ``unseen`` those of them
    the player has not been shown. A passed unit stays passed, whatever version
    of the path it was passed on.
    """
    passed = [attempt for attempt in attempts if attempt.state == "passed"]
    if passed:
        return UnitStatus("passed", passed_version=passed[-1].pack_version)
    current = next((attempt for attempt in attempts if attempt.state == "open"), None)
    if current is not None:
        return UnitStatus("in_progress", open_attempt=current.id)
    if pack_state in ("pending", "verifying"):
        return UnitStatus("checking", reason="Spot64 is still checking the path's positions.")
    if pack_state != "verified":
        return UnitStatus("unavailable", reason=pack_reason or "The path could not be checked.")
    every = pools(unit)
    if not usable.enough_for(unit):
        missing = len(every.own) + len(every.review) - len(usable.own) - len(usable.review)
        return UnitStatus(
            "unavailable",
            reason=(
                f"{missing} of this unit's positions were not confirmed on this computer, "
                "so a checkpoint cannot start."
            ),
        )
    failed = [attempt for attempt in attempts if attempt.state == "failed"]
    retry_from = failed[-1].retry_from if failed else None
    if retry_from is not None and retry_from.tzinfo is None:
        # The database returns stored UTC times without their zone.
        retry_from = retry_from.replace(tzinfo=UTC)
    if retry_from is not None and now < retry_from:
        return UnitStatus("waiting", retry_from=retry_from)
    if not unseen.enough_for(unit):
        return UnitStatus(
            "used_up",
            reason=(
                "You have been shown every position this unit has for a checkpoint. A later "
                "version of the path will add more; until then, practise with the links below."
            ),
        )
    return UnitStatus("ready")
