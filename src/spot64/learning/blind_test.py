"""Which positions a blind transfer test shows, and whether an answer passes (#648).

Nothing here starts an engine: a position's accepted moves are in the shipped file.
The records are in ``blind_test_models`` and the API is ``spot64.api.blind_test``;
docs/evaluation/transfer-probes.md explains the test.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Literal

import chess
from sqlalchemy import func
from sqlmodel import Session, col, or_, select

from spot64.chess.analysis.models import PersistedLessonOpportunity
from spot64.chess.games.clocks import as_utc
from spot64.chess.games.models import Game
from spot64.chess.positions.models import Position
from spot64.content.models import ContentAttempt, LessonAttempt
from spot64.content.puzzle_mode_models import PuzzleModeBinding
from spot64.content.puzzle_practice import THEME_SKILLS
from spot64.content.puzzle_runs import PuzzleRun
from spot64.content.transfer_probes import ProbePosition, probe_positions
from spot64.learning.blind_test_models import TEST_SETS, BlindTest, BlindTestPosition
from spot64.learning.concept_graph import load_concept_graph
from spot64.learning.curriculum import PATH_PACK_ID, read_path, units_for_code
from spot64.learning.curriculum_models import CheckpointPosition, UnitOpening
from spot64.learning.scheduling.spaced_repetition import ReviewSchedule

# Every idea the shipped positions measure.
IDEAS = frozenset(position.idea for position in probe_positions() if position.idea is not None)
# What a part holds: positions for each idea, and safe ones.
IDEA_POSITIONS = 2
SAFE_POSITIONS = 4
# The second test measures an idea this long after the last training on it.
REST = timedelta(days=21)
# A rest is proposed only once the player has had this long to train after the first test.
TRAINING = timedelta(days=21)
# Lessons stay paused this long after the rest, for a player who comes back late.
GRACE = timedelta(days=14)


def last_trained(player_id: str, session: Session) -> dict[str, datetime]:
    """When the player last trained each idea; an idea that is missing is untrained.

    Training is a lesson answered on the idea, a puzzle in a theme the player chose for
    it, a Foundations unit opened about it, or a checkpoint position that tests it.
    """
    latest: dict[str, datetime] = {}

    def trained(codes: Iterable[str], at: datetime) -> None:
        for code in IDEAS.intersection(codes):
            latest[code] = max(latest.get(code, as_utc(at)), as_utc(at))

    diagnosis = col(PersistedLessonOpportunity.lesson_spec)[("diagnosis", "primary")].as_string()
    for code, at in session.exec(
        select(diagnosis, func.max(LessonAttempt.completed_at))
        .join(LessonAttempt, col(LessonAttempt.opportunity_id) == PersistedLessonOpportunity.id)
        .where(LessonAttempt.player_id == player_id)
        .group_by(diagnosis)
    ).all():
        trained([code], at)
    for theme, at in session.exec(
        select(PuzzleModeBinding.theme, func.max(PuzzleRun.started_at))
        .join(PuzzleRun, col(PuzzleRun.id) == PuzzleModeBinding.run_id)
        .where(PuzzleModeBinding.player_id == player_id, col(PuzzleModeBinding.theme).is_not(None))
        .group_by(col(PuzzleModeBinding.theme))
    ).all():
        trained(THEME_SKILLS.get(theme or "", ()), at)
    opened = {
        opening.unit_id: opening.last_opened_at
        for opening in session.exec(
            select(UnitOpening).where(
                UnitOpening.player_id == player_id, UnitOpening.pack_id == PATH_PACK_ID
            )
        ).all()
    }
    graph, document = load_concept_graph(), read_path()[1]
    for idea in IDEAS:
        for unit in units_for_code(document, idea):
            if unit.id in opened:
                trained([idea], opened[unit.id])
    concepts = {idea: set(graph.linked_concepts("diagnosis_codes", idea)) for idea in IDEAS}
    for tested, served_at, answered_at in session.exec(
        select(
            CheckpointPosition.concepts,
            CheckpointPosition.served_at,
            CheckpointPosition.answered_at,
        ).where(
            CheckpointPosition.player_id == player_id,
            col(CheckpointPosition.served_at).is_not(None),
        )
    ).all():
        seen_at = answered_at or served_at
        if seen_at is not None:
            trained([idea for idea in IDEAS if concepts[idea].intersection(tested)], seen_at)
    return latest


def unmet(
    player_id: str, positions: Sequence[ProbePosition], session: Session
) -> list[ProbePosition]:
    """The positions the player has not met in a puzzle, a checkpoint, a game or a blind test."""
    items = {position.id: f"lichess:{position.puzzle_id}" for position in positions}
    keys = {position.id: chess.Board(position.fen).epd() for position in positions}
    puzzles: set[str] = set()
    for model in (PuzzleRun, ContentAttempt):
        puzzles.update(
            session.exec(
                select(model.item_id).where(
                    model.player_id == player_id, col(model.item_id).in_(items.values())
                )
            ).all()
        )
    boards = set(
        session.exec(
            select(CheckpointPosition.position_key).where(
                CheckpointPosition.player_id == player_id,
                col(CheckpointPosition.served_at).is_not(None),
                col(CheckpointPosition.position_key).in_(keys.values()),
            )
        ).all()
    )
    # A game played against Spot64 stores the bare board as its canonical ID.
    placements = {key.split(" ")[0] for key in keys.values()}
    boards.update(
        chess.Board(fen).epd()
        for fen in session.exec(
            select(Position.fen)
            .join(Game, col(Game.id) == col(Position.game_id))
            .where(
                Game.owner_player_id == player_id,
                or_(
                    col(Position.canonical_id).in_(keys.values()),
                    col(Position.canonical_id).in_(placements),
                ),
            )
        ).all()
    )
    tested = set(
        session.exec(
            select(BlindTestPosition.position_id).where(BlindTestPosition.player_id == player_id)
        ).all()
    )
    return [
        position
        for position in positions
        if position.id not in tested
        and items[position.id] not in puzzles
        and keys[position.id] not in boards
    ]


def _order(test_id: str, name: str) -> str:
    """An arbitrary order that is fixed for a test and says nothing about a position."""
    return sha256(f"{test_id}:{name}".encode()).hexdigest()


def choose_set(
    test_id: str, used: Collection[int], ideas: Collection[str], positions: Sequence[ProbePosition]
) -> int | None:
    """The unused set with the most positions left for the ideas; ties are broken by the test."""
    left = {
        number: sum(
            position.test_set == number and position.idea in ideas for position in positions
        )
        for number in range(1, TEST_SETS + 1)
        if number not in used
    }
    best = max(left, key=lambda number: (left[number], _order(test_id, str(number))), default=None)
    return best if best is not None and left[best] else None


def next_part(
    test_id: str, test_set: int, ideas: Collection[str], positions: Sequence[ProbePosition]
) -> list[ProbePosition]:
    """A part's positions in the order shown; empty when no idea has a position left."""
    left = sorted(
        (position for position in positions if position.test_set == test_set),
        key=lambda position: _order(test_id, position.id),
    )
    measured = [
        position
        for idea in ideas
        for position in [one for one in left if one.idea == idea][:IDEA_POSITIONS]
    ]
    if not measured:
        return []
    safe = [position for position in left if position.idea is None][:SAFE_POSITIONS]
    # A second key, so that the order does not follow the one that chose the positions.
    return sorted(measured + safe, key=lambda position: _order(test_id, f"shown:{position.id}"))


def player_tests(player_id: str, session: Session) -> list[BlindTest]:
    return list(session.exec(select(BlindTest).where(BlindTest.player_id == player_id)).all())


def pause_end(rest_until: datetime) -> datetime:
    """When the lessons on resting ideas come back, unless the test ends before."""
    return as_utc(rest_until) + GRACE


def resting_ideas(player_id: str, now: datetime, session: Session) -> frozenset[str]:
    """The ideas whose lessons pause now, as the player agreed before the second test."""
    return frozenset(
        idea
        for test in player_tests(player_id, session)
        if test.closed_at is None
        and test.rest_until is not None
        and now < pause_end(test.rest_until)
        for idea in test.rest_ideas
    )


def _lesson_ideas(player_id: str, session: Session) -> set[str]:
    """The ideas the player has lessons on that are still scheduled."""
    scheduled = set(
        session.exec(
            select(ReviewSchedule.item_id).where(
                ReviewSchedule.player_id == player_id, col(ReviewSchedule.retired_at).is_(None)
            )
        ).all()
    )
    diagnosis = col(PersistedLessonOpportunity.lesson_spec)[("diagnosis", "primary")].as_string()
    rows = session.exec(
        select(PersistedLessonOpportunity.id, diagnosis).where(
            PersistedLessonOpportunity.player_id == player_id
        )
    ).all()
    return {idea for lesson_id, idea in rows if str(lesson_id) in scheduled and idea in IDEAS}


@dataclass(frozen=True)
class Offer:
    """What a player can choose now: a test, or a rest before the second one."""

    kind: Literal["first", "second", "rest"]
    # The ideas in the test, or those that would rest, longest rested first.
    ideas: tuple[str, ...]
    # Of a test: its set. Of a rest: when it would end.
    test_set: int | None = None
    until: datetime | None = None


def ideas_to_show(test: BlindTest, now: datetime, session: Session) -> set[str]:
    """The ideas a test may show now.

    The first test shows untrained ideas. The second shows those the first one measured,
    unless they were trained within ``REST``; the ones never trained are the comparison.
    """
    trained = last_trained(test.player_id, session)
    if test.kind == "first":
        return set(IDEAS - trained.keys())
    return {
        idea
        for idea in _measured(test.player_id, session)
        if idea not in trained or trained[idea] <= now - REST
    }


def _measured(player_id: str, session: Session) -> set[str]:
    """The ideas the first test measured before any training on them."""
    return {
        idea
        for idea in session.exec(
            select(BlindTestPosition.idea)
            .join(BlindTest, col(BlindTest.id) == BlindTestPosition.test_id)
            .where(
                BlindTest.player_id == player_id,
                BlindTest.kind == "first",
                col(BlindTestPosition.answered_at).is_not(None),
                col(BlindTestPosition.last_trained_at).is_(None),
            )
        ).all()
        if idea is not None
    }


def offer(player_id: str, now: datetime, session: Session) -> Offer | None:
    """What the player can choose now, if anything. A test under way comes first."""
    tests = player_tests(player_id, session)
    if any(test.opened_at is not None and test.closed_at is None for test in tests):
        return None
    if not tests:
        probe = BlindTest(player_id=player_id, kind="first")
        ideas = ideas_to_show(probe, now, session)
        left = unmet(player_id, probe_positions(), session)
        number = choose_set(player_id, (), ideas, left)
        return None if number is None else Offer("first", tuple(sorted(ideas)), test_set=number)

    seconds = [test for test in tests if test.kind == "second"]
    waiting = next((test for test in seconds if test.closed_at is None), None)
    if waiting is not None and waiting.rest_until is not None and now < as_utc(waiting.rest_until):
        return None
    # A second test is given once. A rest that was declined or stopped early doesn't use it up.
    if any(test.closed_at is not None and not only_rest_ended(test) for test in seconds):
        return None
    ideas = ideas_to_show(BlindTest(player_id=player_id, kind="second"), now, session)
    trained = last_trained(player_id, session)
    candidates = sorted(
        _measured(player_id, session) & trained.keys(), key=lambda idea: (trained[idea], idea)
    )
    # At most half of the ideas the player works on rest; the others go on.
    half = len(_lesson_ideas(player_id, session) | trained.keys()) // 2
    wanted = 1 if seconds else max(1, min(half, len(candidates)))
    if len(ideas & trained.keys()) >= wanted:
        used = {test.test_set for test in tests if test.test_set is not None}
        left = unmet(player_id, probe_positions(), session)
        number = choose_set(player_id, used, ideas & trained.keys(), left)
        return None if number is None else Offer("second", tuple(sorted(ideas)), test_set=number)
    first_ended = [as_utc(test.closed_at) for test in tests if test.closed_at is not None]
    if seconds or not half or not candidates or now < max(first_ended) + TRAINING:
        return None
    resting = tuple(candidates[:wanted])
    return Offer("rest", resting, until=trained[resting[-1]] + REST)


def only_rest_ended(test: BlindTest) -> bool:
    """Whether the player declined or stopped a rest; a declined test keeps no rest."""
    return test.opened_at is None and test.rest_until is not None


def ready_from(test: BlindTest, session: Session) -> datetime | None:
    """When a waiting second test can open; later than agreed if the player trained since."""
    if test.rest_until is None:
        return None
    trained = last_trained(test.player_id, session)
    rested = [trained[idea] + REST for idea in _measured(test.player_id, session) & trained.keys()]
    return max(as_utc(test.rest_until), min(rested, default=as_utc(test.rest_until)))
