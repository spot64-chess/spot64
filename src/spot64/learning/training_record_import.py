"""Import a training record into a player who already has one.

The player archive restores a whole player into a Spot64 without that player; a
training record merges into the player's own records instead. Every check, and every
replay of a schedule, finishes before anything is written; ``plan_import`` returns
what to write and ``apply_import`` writes it. ``docs/training-record.md`` describes
the rules:

- A record is identified by its ID; a review by the attempt it came from
  (``source_kind``, ``source_id``), and its ID must agree; a schedule by its item.
- A record the target lacks is added; an identical one is skipped. A session, puzzle
  run, sparring attempt or transfer test the target holds unfinished is finished
  from the file. Any other difference refuses the whole import.
- A schedule moves only when replaying the file's later reviews onto the target's
  stored schedule gives exactly the file's state. Reviews both sides lack from each
  other refuse the import.
- Every item, opportunity, puzzle, repertoire, move review, position, analysis and
  play session a record names must already exist in the target and be the player's.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

from sqlmodel import Session, SQLModel, col, select

from spot64.chess.analysis.models import (
    EngineAnalysis,
    GameMoveReview,
    PersistedLessonOpportunity,
)
from spot64.chess.games.models import Game, PlaySession
from spot64.chess.positions.models import Position
from spot64.content.models import ContentAttempt, ContentItem, LessonAttempt, StudySession
from spot64.content.puzzle_runs import PuzzleRun
from spot64.learning.evaluation.transfer_measurement import TransferMeasurement
from spot64.learning.exercises.transfer import TransferPosition
from spot64.learning.repertoire import Repertoire, RepertoireAttempt, repertoire_item_id
from spot64.learning.scheduling.spaced_repetition import (
    ReviewSchedule,
    ScheduleReviewObservation,
)
from spot64.learning.sparring import SparringAttempt, source_item_id
from spot64.learning.training_record import SECTIONS, read_training_record


class TrainingImportConflict(ValueError):
    """A training record that would change this Spot64's records other than allowed."""


class TrainingImportInvalid(ValueError):
    """A training record whose records do not hold together, with the reason."""


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


# --- A review and the attempt it came from -------------------------------------------


def lesson_review_matches(observation: ScheduleReviewObservation, attempt: LessonAttempt) -> bool:
    return (
        attempt.player_id == observation.player_id
        and attempt.source_kind == "persisted_opportunity"
        and attempt.grading_status == "verified"
        and attempt.opportunity_id is not None
        and str(attempt.opportunity_id) == observation.item_id
        and attempt.lesson_id == observation.item_id
        and attempt.success is observation.success
        and attempt.hints_used == observation.hints_used
        and attempt.elapsed_ms == observation.elapsed_ms
        and _utc(attempt.completed_at) == _utc(observation.reviewed_at)
    )


def puzzle_review_matches(observation: ScheduleReviewObservation, run: PuzzleRun) -> bool:
    return (
        run.player_id == observation.player_id
        and run.item_id == observation.item_id
        and run.state in {"solved", "failed"}
        and run.completed_at is not None
        and (run.state == "solved") is observation.success
        and sum(run.hint_steps.values()) == observation.hints_used
        and int((_utc(run.completed_at) - _utc(run.started_at)).total_seconds() * 1000)
        == observation.elapsed_ms
        and _utc(run.completed_at) == _utc(observation.reviewed_at)
    )


def sparring_review_matches(
    observation: ScheduleReviewObservation, attempt: SparringAttempt
) -> bool:
    return (
        attempt.player_id == observation.player_id
        and source_item_id(attempt.source_review_id, attempt.source_position_id)
        == observation.item_id
        and attempt.completed_at is not None
        and attempt.outcome in {"win", "draw", "loss"}
        and (attempt.outcome == "win") is observation.success
        and observation.hints_used is None
        and observation.elapsed_ms is None
        and observation.input_provenance == "server_recorded"
        and _utc(attempt.completed_at) == _utc(observation.reviewed_at)
    )


def transfer_review_matches(
    observation: ScheduleReviewObservation, measurement: TransferMeasurement
) -> bool:
    return (
        measurement.player_id == observation.player_id
        and measurement.id == observation.item_id
        and measurement.completed_at is not None
        and measurement.succeeded is observation.success
        and _utc(measurement.completed_at) == _utc(observation.reviewed_at)
    )


def repertoire_review_matches(
    observation: ScheduleReviewObservation, attempt: RepertoireAttempt
) -> bool:
    return (
        attempt.player_id == observation.player_id
        and repertoire_item_id(attempt.repertoire_id, attempt.node_id) == observation.item_id
        and attempt.success is observation.success
        and observation.hints_used is None
        and observation.elapsed_ms is None
        and _utc(attempt.completed_at) == _utc(observation.reviewed_at)
    )


def puzzle_attempt_matches(attempt: ContentAttempt, run: PuzzleRun) -> bool:
    """The content attempt a finished puzzle run records, with the run's ID."""
    return (
        attempt.id == run.id
        and attempt.player_id == run.player_id
        and attempt.item_id == run.item_id
        and attempt.session_id == run.session_id
        and run.completed_at is not None
        and attempt.success is (run.state == "solved")
        and attempt.hint_assisted is bool(run.hint_steps)
        and attempt.response_payload.get("run_id") == run.id
        and attempt.completed_at is not None
        and _utc(attempt.completed_at) == _utc(run.completed_at)
    )


# --- Records and how they compare ----------------------------------------------------

# The model of each section, and how a record's ID is read.
_MODELS: dict[str, type[SQLModel]] = {name: section.model for name, section in SECTIONS.items()}
# Fields a record may gain when the target holds it unfinished and the file finished.
_FINISHING: dict[str, frozenset[str]] = {
    "study_sessions": frozenset({"completed_at"}),
    "puzzle_runs": frozenset(
        {
            "state",
            "cursor",
            "revision",
            "wrong_attempts",
            "played_moves",
            "hint_steps",
            "fen",
            "completed_at",
        }
    ),
    "sparring_attempts": frozenset({"completed_at", "result", "outcome"}),
    "transfer_measurements": frozenset({"completed_at", "target_move_uci", "succeeded"}),
}
# The scheduler state a replay must reproduce exactly.
_SCHEDULER_FIELDS = (
    "fsrs_state",
    "fsrs_step",
    "fsrs_stability",
    "fsrs_difficulty",
    "next_review_at",
    "last_reviewed_at",
)


def _values(record: SQLModel, exclude: Iterable[str] = ()) -> dict[str, Any]:
    values = record.model_dump(exclude={"verification_status", *exclude})
    return {
        key: _utc(value) if isinstance(value, datetime) else value for key, value in values.items()
    }


def _unfinished(name: str, record: SQLModel) -> bool:
    if name == "puzzle_runs":
        return cast(PuzzleRun, record).state == "active"
    return getattr(record, "completed_at") is None


def _key(record: SQLModel) -> Any:
    if isinstance(record, ReviewSchedule):
        return (record.player_id, record.item_id)
    return getattr(record, "id")


@dataclass
class ImportPlan:
    player_id: str
    added: dict[str, list[SQLModel]] = field(default_factory=dict)
    already_present: dict[str, int] = field(default_factory=dict)
    finished: dict[str, list[tuple[SQLModel, SQLModel]]] = field(default_factory=dict)
    brought_forward: list[tuple[ReviewSchedule, ReviewSchedule]] = field(default_factory=list)

    def summary(self) -> dict[str, dict[str, int]]:
        return {
            "added": {name: len(self.added.get(name, [])) for name in SECTIONS},
            "already_present": {name: self.already_present.get(name, 0) for name in SECTIONS},
            "finished": {name: len(self.finished.get(name, [])) for name in SECTIONS},
            "brought_forward": {
                name: len(self.brought_forward) if name == "review_schedules" else 0
                for name in SECTIONS
            },
        }


def _records(document: dict[str, Any], player_id: str) -> dict[str, list[SQLModel]]:
    """The file's records as table models, each the target player's, each ID once."""
    read_training_record(document)
    if document["player_id"] != player_id:
        raise TrainingImportInvalid("this training record belongs to another player")
    records: dict[str, list[SQLModel]] = {}
    for name, model in _MODELS.items():
        try:
            records[name] = [model.model_validate(data) for data in document[name]]
        except (ValueError, TypeError, OverflowError) as error:
            raise TrainingImportInvalid(f"malformed records in {name}") from error
        if any(getattr(record, "player_id") != player_id for record in records[name]):
            raise TrainingImportInvalid(f"a record in {name} belongs to another player")
        if len({_key(record) for record in records[name]}) != len(records[name]):
            raise TrainingImportInvalid(f"duplicate records in {name}")
    reviews = cast(list[ScheduleReviewObservation], records["schedule_review_observations"])
    if len({(review.source_kind, review.source_id) for review in reviews}) != len(reviews):
        raise TrainingImportInvalid("two reviews in schedule_review_observations share a source")
    for name, unique in (
        ("repertoire_attempts", ("repertoire_id", "node_id", "sequence")),
        ("sparring_attempts", ("play_session_id",)),
        ("transfer_measurements", ("cohort_id", "skill_id", "measurement_point")),
    ):
        keys = [tuple(getattr(record, key) for key in unique) for record in records[name]]
        if len(set(keys)) != len(keys):
            raise TrainingImportInvalid(f"duplicate records in {name}")
    return records


def _check_file_holds_together(records: dict[str, list[SQLModel]]) -> None:
    """Every review has its schedule and its attempt; every attempt has its review."""
    schedules = {cast(ReviewSchedule, schedule).item_id for schedule in records["review_schedules"]}
    by_id: dict[str, dict[str, SQLModel]] = {
        name: {str(getattr(record, "id")): record for record in records[name]}
        for name in (
            "lesson_attempts",
            "puzzle_runs",
            "sparring_attempts",
            "repertoire_attempts",
            "transfer_measurements",
            "study_sessions",
        )
    }
    matchers: dict[str, tuple[str, Callable[[ScheduleReviewObservation, Any], bool]]] = {
        "lesson": ("lesson_attempts", lesson_review_matches),
        "puzzle": ("puzzle_runs", puzzle_review_matches),
        "sparring": ("sparring_attempts", sparring_review_matches),
        "repertoire": ("repertoire_attempts", repertoire_review_matches),
        "transfer": ("transfer_measurements", transfer_review_matches),
    }
    cited: dict[str, set[str]] = {name: set() for name in by_id}
    for review in cast(list[ScheduleReviewObservation], records["schedule_review_observations"]):
        if review.item_id not in schedules:
            raise TrainingImportInvalid(f"the review {review.id} has no schedule in the file")
        section, matches = matchers[review.source_kind]
        source = by_id[section].get(review.source_id)
        if source is None or not matches(review, source):
            raise TrainingImportInvalid(
                f"the review {review.id} does not match its attempt in {section}"
            )
        cited[section].add(review.source_id)
    # A transfer test is also the item of its schedule.
    cited["transfer_measurements"] |= schedules
    attempts = {
        cast(ContentAttempt, attempt).id: cast(ContentAttempt, attempt)
        for attempt in records["content_attempts"]
    }
    for run_id, run in by_id["puzzle_runs"].items():
        attempt = attempts.pop(run_id, None)
        if attempt is None or not puzzle_attempt_matches(attempt, cast(PuzzleRun, run)):
            raise TrainingImportInvalid(
                f"the puzzle run {run_id} does not match its attempt in content_attempts"
            )
    if attempts:
        raise TrainingImportInvalid(
            f"content_attempts holds a record no puzzle run records: {sorted(attempts)[0]}"
        )
    for section in ("lesson_attempts", "puzzle_runs"):
        for record in by_id[section].values():
            cited["study_sessions"].add(getattr(record, "session_id"))
    for section, records_by_id in by_id.items():
        if uncited := sorted(set(records_by_id) - cited[section]):
            raise TrainingImportInvalid(f"{section} holds a record no review cites: {uncited[0]}")


# --- References to records the file does not carry ---------------------------------


class _References:
    """Records the file names by ID, looked up in the target once each."""

    def __init__(self, session: Session, player_id: str) -> None:
        self.session = session
        self.player_id = player_id
        self._owned_games: dict[UUID, bool] = {}

    def _game_is_owned(self, game_id: UUID | None) -> bool:
        if game_id is None:
            return False
        if game_id not in self._owned_games:
            game = self.session.get(Game, game_id)
            self._owned_games[game_id] = game is not None and game.owner_player_id == self.player_id
        return self._owned_games[game_id]

    def opportunity(self, opportunity_id: str | UUID | None) -> bool:
        if opportunity_id is None:
            return False
        try:
            key = opportunity_id if isinstance(opportunity_id, UUID) else UUID(opportunity_id)
        except ValueError:
            return False
        opportunity = self.session.get(PersistedLessonOpportunity, key)
        return opportunity is not None and self._game_is_owned(opportunity.game_id)

    def puzzle(self, item_id: str) -> bool:
        return self.session.get(ContentItem, item_id) is not None

    def transfer_position(self, position_id: str) -> bool:
        # Transfer positions are catalogue rows, shared by every player.
        return self.session.get(TransferPosition, position_id) is not None

    def repertoire(self, repertoire_id: UUID) -> bool:
        repertoire = self.session.get(Repertoire, repertoire_id)
        return repertoire is not None and repertoire.player_id == self.player_id

    def move_review(self, review_id: UUID) -> bool:
        review = self.session.get(GameMoveReview, review_id)
        return review is not None and self._game_is_owned(review.game_id)

    def position(self, position_id: UUID) -> bool:
        position = self.session.get(Position, position_id)
        return position is not None and self._game_is_owned(position.game_id)

    def analysis(self, analysis_id: UUID) -> bool:
        analysis = self.session.get(EngineAnalysis, analysis_id)
        return analysis is not None and self.position(analysis.position_id)

    def play_session(self, play_session_id: UUID) -> bool:
        play = self.session.get(PlaySession, play_session_id)
        return play is not None and play.player_id == self.player_id

    def transfer(self, measurement_id: str, carried: set[str]) -> bool:
        if measurement_id in carried:
            return True
        measurement = self.session.get(TransferMeasurement, measurement_id)
        return measurement is not None and measurement.player_id == self.player_id

    def item(self, item_id: str, transfers: set[str]) -> bool:
        """Whether the target holds the item a schedule names."""
        kind, _, rest = item_id.partition(":")
        if kind == "sparring":
            review_id, _, position_id = rest.partition(":")
            try:
                return self.move_review(UUID(review_id)) and self.position(UUID(position_id))
            except ValueError:
                return False
        if kind == "repertoire":
            repertoire_id = rest.partition(":")[0]
            try:
                return self.repertoire(UUID(repertoire_id))
            except ValueError:
                return False
        return (
            self.transfer(item_id, transfers) or self.opportunity(item_id) or self.puzzle(item_id)
        )


def _check_references(session: Session, player_id: str, records: dict[str, list[SQLModel]]) -> None:
    references = _References(session, player_id)
    carried_sessions = {str(getattr(row, "id")) for row in records["study_sessions"]}
    carried_transfers = {str(getattr(row, "id")) for row in records["transfer_measurements"]}

    def session_known(session_id: str) -> bool:
        if session_id in carried_sessions:
            return True
        study = session.get(StudySession, session_id)
        return study is not None and study.player_id == player_id

    missing: list[str] = []
    for schedule in cast(list[ReviewSchedule], records["review_schedules"]):
        if not references.item(schedule.item_id, carried_transfers):
            missing.append(f"the item {schedule.item_id} of a review schedule")
    for attempt in cast(list[LessonAttempt], records["lesson_attempts"]):
        if not references.opportunity(attempt.opportunity_id):
            missing.append(f"the lesson opportunity of lesson attempt {attempt.id}")
        if not session_known(attempt.session_id):
            missing.append(f"the study session of lesson attempt {attempt.id}")
    for run in cast(list[PuzzleRun], records["puzzle_runs"]):
        if not references.puzzle(run.item_id):
            missing.append(f"the puzzle {run.item_id} of puzzle run {run.id}")
        if not session_known(run.session_id):
            missing.append(f"the study session of puzzle run {run.id}")
    for content in cast(list[ContentAttempt], records["content_attempts"]):
        # Its session is its run's, checked above.
        if not references.puzzle(content.item_id):
            missing.append(f"the puzzle {content.item_id} of content attempt {content.id}")
    for sparring in cast(list[SparringAttempt], records["sparring_attempts"]):
        if not (
            references.move_review(sparring.source_review_id)
            and references.position(sparring.source_position_id)
            and references.analysis(sparring.source_analysis_id)
            and references.play_session(sparring.play_session_id)
        ):
            missing.append(f"the game records of sparring attempt {sparring.id}")
    for repertoire in cast(list[RepertoireAttempt], records["repertoire_attempts"]):
        if not references.repertoire(repertoire.repertoire_id):
            missing.append(f"the repertoire of repertoire attempt {repertoire.id}")
    for measurement in cast(list[TransferMeasurement], records["transfer_measurements"]):
        for position_id in (measurement.source_position_id, measurement.target_position_id):
            if position_id is not None and not references.transfer_position(position_id):
                missing.append(
                    f"the transfer position {position_id} of transfer test {measurement.id}"
                )
    if missing:
        raise TrainingImportConflict(
            f"it names {missing[0]}, which this Spot64 does not have"
            + (f" ({len(missing)} missing records)" if len(missing) > 1 else "")
        )


# --- Reconciliation ------------------------------------------------------------------


def _reconcile_records(
    session: Session, plan: ImportPlan, records: dict[str, list[SQLModel]]
) -> list[str]:
    """Attempts, sessions, transfer tests and foreign reviews: add, skip or finish."""
    conflicts: list[str] = []
    natural: dict[str, Callable[[SQLModel], Any]] = {
        "repertoire_attempts": lambda row: select(RepertoireAttempt).where(
            col(RepertoireAttempt.player_id) == plan.player_id,
            col(RepertoireAttempt.repertoire_id) == cast(RepertoireAttempt, row).repertoire_id,
            col(RepertoireAttempt.node_id) == cast(RepertoireAttempt, row).node_id,
            col(RepertoireAttempt.sequence) == cast(RepertoireAttempt, row).sequence,
        ),
        "sparring_attempts": lambda row: select(SparringAttempt).where(
            col(SparringAttempt.play_session_id) == cast(SparringAttempt, row).play_session_id
        ),
        "transfer_measurements": lambda row: select(TransferMeasurement).where(
            col(TransferMeasurement.player_id) == plan.player_id,
            col(TransferMeasurement.cohort_id) == cast(TransferMeasurement, row).cohort_id,
            col(TransferMeasurement.skill_id) == cast(TransferMeasurement, row).skill_id,
            col(TransferMeasurement.measurement_point)
            == cast(TransferMeasurement, row).measurement_point,
        ),
    }
    for name in (
        "study_sessions",
        "transfer_measurements",
        "lesson_attempts",
        "puzzle_runs",
        "content_attempts",
        "sparring_attempts",
        "repertoire_attempts",
        "foreign_reviews",
    ):
        model = _MODELS[name]
        for record in records[name]:
            existing = session.get(model, getattr(record, "id"))
            if existing is None:
                query = natural.get(name)
                if query is not None and session.exec(query(record)).first() is not None:
                    conflicts.append(f"{name} {getattr(record, 'id')} takes the place of another")
                    continue
                if name in {"sparring_attempts", "repertoire_attempts"}:
                    setattr(record, "verification_status", "historical")
                plan.added.setdefault(name, []).append(record)
                continue
            if getattr(existing, "player_id") != plan.player_id:
                conflicts.append(f"{name} {getattr(record, 'id')} belongs to another player")
            elif _values(existing) == _values(record):
                plan.already_present[name] = plan.already_present.get(name, 0) + 1
            elif name in _FINISHING and _values(existing, _FINISHING[name]) == _values(
                record, _FINISHING[name]
            ):
                if _unfinished(name, existing) and not _unfinished(name, record):
                    plan.finished.setdefault(name, []).append((existing, record))
                elif _unfinished(name, record) and not _unfinished(name, existing):
                    plan.already_present[name] = plan.already_present.get(name, 0) + 1
                else:
                    conflicts.append(f"{name} {getattr(record, 'id')} differs")
            else:
                conflicts.append(f"{name} {getattr(record, 'id')} differs")
    return conflicts


def _named(conflicts: list[str]) -> str:
    first = conflicts[0]
    return first if len(conflicts) == 1 else f"{first} ({len(conflicts)} conflicts)"


def _review_order(review: ScheduleReviewObservation) -> tuple[datetime, str, str]:
    return (_utc(review.reviewed_at), review.source_kind, review.source_id)


def _reconcile_schedules(
    session: Session, plan: ImportPlan, records: dict[str, list[SQLModel]]
) -> list[str]:
    conflicts: list[str] = []
    file_reviews: dict[str, list[ScheduleReviewObservation]] = {}
    for review in cast(list[ScheduleReviewObservation], records["schedule_review_observations"]):
        file_reviews.setdefault(review.item_id, []).append(review)
    for schedule in cast(list[ReviewSchedule], records["review_schedules"]):
        item = schedule.item_id
        reviews = file_reviews.get(item, [])
        known: dict[tuple[str, str], ScheduleReviewObservation] = {
            (row.source_kind, row.source_id): row
            for row in session.exec(
                select(ScheduleReviewObservation).where(
                    col(ScheduleReviewObservation.player_id) == plan.player_id,
                    col(ScheduleReviewObservation.item_id) == item,
                )
            ).all()
        }
        new: list[ScheduleReviewObservation] = []
        for review in reviews:
            source = (review.source_kind, review.source_id)
            existing = known.pop(source, None)
            if existing is None:
                elsewhere = session.exec(
                    select(ScheduleReviewObservation).where(
                        col(ScheduleReviewObservation.source_kind) == review.source_kind,
                        col(ScheduleReviewObservation.source_id) == review.source_id,
                    )
                ).first()
                taken = session.get(ScheduleReviewObservation, review.id)
                if elsewhere is not None or taken is not None:
                    conflicts.append(f"the review {review.id} takes the place of another")
                else:
                    new.append(review)
            elif existing.id != review.id or _values(existing) != _values(review):
                conflicts.append(f"the review {review.id} differs")
            else:
                plan.already_present["schedule_review_observations"] = (
                    plan.already_present.get("schedule_review_observations", 0) + 1
                )
        target = session.get(ReviewSchedule, (plan.player_id, item))
        if target is None:
            plan.added.setdefault("review_schedules", []).append(schedule)
        elif not new:
            same_state = all(
                _values(target)[name] == _values(schedule)[name] for name in _SCHEDULER_FIELDS
            )
            if known or same_state:
                # The target holds every review the file does, or more: it stays.
                plan.already_present["review_schedules"] = (
                    plan.already_present.get("review_schedules", 0) + 1
                )
            else:
                conflicts.append(f"the schedule of {item} differs with the same reviews")
        elif known:
            conflicts.append(
                f"this Spot64 and the file both hold reviews of {item} the other lacks"
            )
        elif _replays_to(target, sorted(new, key=_review_order), schedule):
            plan.brought_forward.append((target, schedule))
        else:
            conflicts.append(f"replaying the new reviews of {item} does not give its schedule")
        for review in new:
            review.verification_status = "historical"
            plan.added.setdefault("schedule_review_observations", []).append(review)
    return conflicts


def _replays_to(
    target: ReviewSchedule, reviews: list[ScheduleReviewObservation], expected: ReviewSchedule
) -> bool:
    """Whether the reviews, applied to the target's stored schedule, give the file's state."""
    replay = ReviewSchedule.model_validate(target.model_dump())
    for review in reviews:
        if replay.last_reviewed_at is not None and _utc(review.reviewed_at) < _utc(
            replay.last_reviewed_at
        ):
            return False
        if replay.retired_at is not None:
            if review.source_kind != "puzzle":
                return False
            # A later puzzle run reopens a retired puzzle schedule.
            replay.retired_at = None
        replayed = replay.update(
            review.success,
            review.reviewed_at,
            hints_used=review.hints_used,
            elapsed_ms=review.elapsed_ms,
            source_kind=review.source_kind,
            source_id=review.source_id,
        )
        if replayed.rating != review.rating:
            return False
    replayed_state = _values(replay)
    expected_state = _values(expected)
    return all(replayed_state[name] == expected_state[name] for name in _SCHEDULER_FIELDS)


# --- The import ----------------------------------------------------------------------


def plan_import(session: Session, player_id: str, document: dict[str, Any]) -> ImportPlan:
    """Check the whole file against the target; return what to write, or refuse."""
    records = _records(document, player_id)
    _check_file_holds_together(records)
    _check_references(session, player_id, records)
    plan = ImportPlan(player_id=player_id)
    conflicts = _reconcile_records(session, plan, records)
    conflicts += _reconcile_schedules(session, plan, records)
    if conflicts:
        raise TrainingImportConflict(_named(conflicts))
    return plan


def apply_import(session: Session, plan: ImportPlan) -> None:
    """Write a checked plan; the caller commits."""
    for name in (
        "study_sessions",
        "transfer_measurements",
        "lesson_attempts",
        "puzzle_runs",
        "content_attempts",
        "sparring_attempts",
        "repertoire_attempts",
        "review_schedules",
    ):
        session.add_all(plan.added.get(name, []))
    for name, pairs in plan.finished.items():
        for existing, record in pairs:
            for key in _FINISHING[name]:
                setattr(existing, key, getattr(record, key))
            session.add(existing)
    for target, schedule in plan.brought_forward:
        for key in ReviewSchedule.model_fields:
            if key not in {"player_id", "item_id"}:
                setattr(target, key, getattr(schedule, key))
        session.add(target)
    session.flush()
    session.add_all(plan.added.get("schedule_review_observations", []))
    session.add_all(plan.added.get("foreign_reviews", []))
    session.flush()
