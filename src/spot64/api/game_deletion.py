"""Remove owned game sources and their dependent learning data in one transaction."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import batched
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, Request
from sqlalchemy import Delete, Update, update
from sqlalchemy.orm import Mapped
from sqlmodel import Session, col, delete, select
from sqlmodel.sql.expression import SelectOfScalar

from spot64.api.game_profile_rebuild import rebuild_game_profile
from spot64.api.middleware import LEARNING_CACHE_PREFIXES, IdempotencyRecord
from spot64.api.models import Player
from spot64.chess.analysis.credit_models import PositiveMoveCredit
from spot64.chess.analysis.models import (
    AnalysisJob,
    EngineAnalysis,
    GameMoveReview,
    PersistedLessonOpportunity,
)
from spot64.chess.analysis.notifications import notify_analysis_job
from spot64.chess.games.assistance import SessionHintReveal
from spot64.chess.games.clock_models import PlayClock
from spot64.chess.games.models import Game, PlaySession
from spot64.chess.positions.models import Position
from spot64.content.models import ContentAttempt, LessonAttempt, StudySession
from spot64.content.puzzle_runs import PuzzleRun
from spot64.learning.evaluation.transfer_measurement import TransferMeasurement
from spot64.learning.evidence.models import Evidence
from spot64.learning.habit import advance_targets, remove_game_habit_evidence
from spot64.learning.profiling.models import ProfileObservation
from spot64.learning.progress import RESET_GENERATION_KEY, progress_generation
from spot64.learning.scheduling.spaced_repetition import ReviewSchedule, ScheduleReviewObservation
from spot64.learning.sparring import SparringAttempt, source_item_id


@dataclass
class DeletedGames:
    game_ids: list[UUID] = field(default_factory=list)
    session_ids: list[UUID] = field(default_factory=list)
    job_ids: list[UUID] = field(default_factory=list)
    cache_keys: set[str] = field(default_factory=set)


# Keep individual statements below even older SQLite's 999-variable limit.
# Batches stay within the caller's single transaction; no helper commits.
_DELETE_BATCH_SIZE = 500


def _select_in[T](
    session: Session,
    statement: SelectOfScalar[T],
    column: Mapped[Any],
    values: Iterable[str | UUID],
) -> list[T]:
    return [
        value
        for batch in batched(values, _DELETE_BATCH_SIZE)
        for value in session.exec(statement.where(column.in_(batch))).all()
    ]


def _execute_in(
    session: Session,
    statement: Delete | Update,
    column: Mapped[Any],
    values: Iterable[str | UUID],
) -> None:
    for batch in batched(values, _DELETE_BATCH_SIZE):
        session.execute(statement.where(column.in_(batch)))


def delete_owned_games(
    session: Session,
    player_id: str,
    requested: set[UUID] | None,
    *,
    rebuild_profile: bool = True,
) -> DeletedGames:
    """Caller holds the player write fence and owns the commit/rollback.

    ``None`` selects all currently owned games. Resolve and authorize the entire
    selection before changing any row; foreign IDs and missing IDs are identical.
    """
    owned = set(session.exec(select(Game.id).where(Game.owner_player_id == player_id)).all())
    selected = owned if requested is None else requested
    if not selected <= owned:
        raise HTTPException(status_code=404, detail="Game not found")
    if not selected:
        return DeletedGames()

    game_ids = sorted(selected)
    game_keys = {str(game_id) for game_id in game_ids}
    # Old archives could contain a second player's session on the same game.
    # As in account erasure, preserve that shared foreign-key graph and
    # disown/redact the game rather than deleting another player's history.
    shared = {
        game_id
        for game_id in _select_in(
            session,
            select(col(PlaySession.game_id)).where(PlaySession.player_id != player_id),
            col(PlaySession.game_id),
            game_ids,
        )
        if game_id is not None
    }
    physical_ids = selected - shared
    session_ids = _select_in(
        session,
        select(PlaySession.id).where(PlaySession.player_id == player_id),
        col(PlaySession.game_id),
        game_ids,
    )
    job_ids = _select_in(session, select(AnalysisJob.id), col(AnalysisJob.game_id), game_ids)
    position_ids = _select_in(session, select(Position.id), col(Position.game_id), physical_ids)
    position_keys = [str(position_id) for position_id in position_ids]
    shared_position_keys = {
        str(position_id)
        for position_id in _select_in(session, select(Position.id), col(Position.game_id), shared)
    }
    all_position_keys = set(position_keys) | shared_position_keys
    opportunity_ids = _select_in(
        session,
        select(PersistedLessonOpportunity.id),
        col(PersistedLessonOpportunity.game_id),
        physical_ids,
    )
    opportunity_ids.extend(
        _select_in(
            session,
            select(PersistedLessonOpportunity.id).where(
                PersistedLessonOpportunity.player_id == player_id
            ),
            col(PersistedLessonOpportunity.game_id),
            shared,
        )
    )
    opportunity_keys = {str(item_id) for item_id in opportunity_ids}
    opportunity_keys.update(item_id.hex for item_id in opportunity_ids)
    owned_attempts = select(LessonAttempt).where(LessonAttempt.player_id == player_id)
    attempts = _select_in(
        session, owned_attempts, col(LessonAttempt.opportunity_id), opportunity_ids
    )
    attempts.extend(
        _select_in(session, owned_attempts, col(LessonAttempt.lesson_id), opportunity_keys)
    )
    attempt_ids = {attempt.id for attempt in attempts}
    candidate_studies = {attempt.session_id for attempt in attempts}

    # Sparring schedules are per source occurrence, not per play session. A
    # deleted source drops its schedule; deleting a later play drops only that
    # attempt and replays surviving observations for the shared source schedule.
    source_reviews = _select_in(
        session, select(GameMoveReview), col(GameMoveReview.game_id), game_ids
    )
    source_review_ids = {review.id for review in source_reviews}
    removed_items = opportunity_keys | {
        source_item_id(review.id, review.source_position_id) for review in source_reviews
    }
    owned_sparring = select(SparringAttempt).where(SparringAttempt.player_id == player_id)
    sparring_attempts = _select_in(
        session, owned_sparring, col(SparringAttempt.source_review_id), source_review_ids
    )
    sparring_attempts.extend(
        _select_in(session, owned_sparring, col(SparringAttempt.play_session_id), session_ids)
    )
    sparring_ids = {attempt.id for attempt in sparring_attempts}
    shared_items = {
        source_item_id(attempt.source_review_id, attempt.source_position_id)
        for attempt in sparring_attempts
        if attempt.source_review_id not in source_review_ids
    }
    owned_reviews = delete(ScheduleReviewObservation).where(
        col(ScheduleReviewObservation.player_id) == player_id
    )
    _execute_in(session, owned_reviews, col(ScheduleReviewObservation.item_id), removed_items)
    _execute_in(
        session,
        owned_reviews.where(col(ScheduleReviewObservation.source_kind) == "lesson"),
        col(ScheduleReviewObservation.source_id),
        attempt_ids,
    )
    _execute_in(
        session,
        owned_reviews.where(col(ScheduleReviewObservation.source_kind) == "sparring"),
        col(ScheduleReviewObservation.source_id),
        (str(item_id) for item_id in sparring_ids),
    )
    _execute_in(
        session,
        delete(ReviewSchedule).where(col(ReviewSchedule.player_id) == player_id),
        col(ReviewSchedule.item_id),
        removed_items,
    )
    for item_id in shared_items - removed_items:
        _rebuild_sparring_schedule(session, player_id, item_id)
    refresh_targets = remove_game_habit_evidence(session, player_id, game_keys, attempt_ids)
    _execute_in(session, delete(LessonAttempt), col(LessonAttempt.id), attempt_ids)
    # Game-specific studies may have been opened without submitting a lesson.
    candidate_studies.update(
        _select_in(
            session,
            select(StudySession.id).where(StudySession.player_id == player_id),
            col(StudySession.domain),
            (
                f"{domain}:{key}"
                for key in game_keys
                for domain in ("game_analysis", "coach_interruption")
            ),
        )
    )
    _execute_in(
        session,
        delete(StudySession).where(
            col(StudySession.player_id) == player_id,
            ~col(StudySession.id).in_(select(LessonAttempt.session_id)),
            ~col(StudySession.id).in_(
                select(ContentAttempt.session_id).where(col(ContentAttempt.session_id).is_not(None))
            ),
            ~col(StudySession.id).in_(select(PuzzleRun.session_id)),
        ),
        col(StudySession.id),
        candidate_studies,
    )
    _execute_in(session, delete(SparringAttempt), col(SparringAttempt.id), sparring_ids)
    owned_transfers = delete(TransferMeasurement).where(
        col(TransferMeasurement.player_id) == player_id
    )
    _execute_in(
        session, owned_transfers, col(TransferMeasurement.source_position_id), all_position_keys
    )
    _execute_in(
        session, owned_transfers, col(TransferMeasurement.target_position_id), all_position_keys
    )
    _execute_in(
        session,
        delete(ProfileObservation).where(col(ProfileObservation.player_id) == player_id),
        col(ProfileObservation.game_id),
        game_keys,
    )
    _execute_in(session, delete(PositiveMoveCredit), col(PositiveMoveCredit.game_id), physical_ids)
    _execute_in(
        session,
        delete(PositiveMoveCredit).where(col(PositiveMoveCredit.player_id) == player_id),
        col(PositiveMoveCredit.game_id),
        shared,
    )
    _execute_in(session, delete(SessionHintReveal), col(SessionHintReveal.session_id), session_ids)
    _execute_in(session, delete(GameMoveReview), col(GameMoveReview.game_id), physical_ids)
    _execute_in(
        session,
        delete(PersistedLessonOpportunity),
        col(PersistedLessonOpportunity.id),
        opportunity_ids,
    )
    _execute_in(session, delete(Evidence), col(Evidence.position_id), position_keys)
    _execute_in(session, delete(EngineAnalysis), col(EngineAnalysis.position_id), position_ids)
    _execute_in(session, delete(AnalysisJob), col(AnalysisJob.game_id), physical_ids)
    _execute_in(session, delete(Position), col(Position.id), position_ids)
    _execute_in(session, delete(PlayClock), col(PlayClock.session_id), session_ids)
    _execute_in(session, delete(PlaySession), col(PlaySession.id), session_ids)
    _execute_in(session, delete(Game), col(Game.id), physical_ids)
    _execute_in(
        session,
        update(Game).values(
            owner_player_id=None, pgn="", white="Anonymous", black="Anonymous", headers={}
        ),
        col(Game.id),
        shared,
    )
    if rebuild_profile:
        rebuild_game_profile(session, player_id)
    if refresh_targets:
        advance_targets(player_id, session)
    cache_keys = opportunity_keys | attempt_ids | candidate_studies | all_position_keys
    cache_keys.update(str(item) for item in [*source_review_ids, *sparring_ids])
    return DeletedGames(game_ids, session_ids, job_ids, cache_keys)


def _rebuild_sparring_schedule(session: Session, player_id: str, item_id: str) -> None:
    old = session.get(ReviewSchedule, (player_id, item_id))
    if old is None:
        return
    observations = session.exec(
        select(ScheduleReviewObservation)
        .where(
            ScheduleReviewObservation.player_id == player_id,
            ScheduleReviewObservation.item_id == item_id,
        )
        .order_by(col(ScheduleReviewObservation.reviewed_at), col(ScheduleReviewObservation.id))
    ).all()
    if not observations:
        session.delete(old)
        return
    schedule = ReviewSchedule(
        player_id=player_id, item_id=item_id, next_review_at=observations[0].reviewed_at
    )
    for observation in observations:
        schedule.update(
            observation.success,
            observation.reviewed_at,
            hints_used=observation.hints_used,
            elapsed_ms=observation.elapsed_ms,
            source_kind=observation.source_kind,
            source_id=observation.source_id,
        )
    for key, value in schedule.model_dump(exclude={"player_id", "item_id"}).items():
        setattr(old, key, value)
    session.add(old)


def invalidate_deleted_game_cache(
    session: Session, request: Request, player_id: str, deleted: DeletedGames
) -> None:
    if not deleted.game_ids:
        return
    principal = hashlib.sha256(request.headers["Authorization"].encode()).hexdigest()
    ids = deleted.cache_keys | {
        str(item) for item in [*deleted.game_ids, *deleted.session_ids, *deleted.job_ids]
    }
    # Fence pending learning-cache publications without changing the learning
    # reset boundary. Move unaffected current records to the new cache epoch
    # so retries for independent puzzles/lessons still retain their result.
    previous_generation = progress_generation(player_id, session)
    generation = str(uuid4())
    player = session.get(Player, player_id)
    if player is not None:
        player.preferences = {**player.preferences, RESET_GENERATION_KEY: generation}
        session.add(player)
    records = session.exec(
        select(IdempotencyRecord).where(
            col(IdempotencyRecord.idempotency_key).contains(f":{principal}:")
        )
    ).all()
    for record in records:
        key = record.idempotency_key
        if any(value in key or value in record.response_body for value in ids):
            session.delete(record)
        elif any(f":{prefix}" in key for prefix in LEARNING_CACHE_PREFIXES):
            if previous_generation is not None:
                suffix = f":progress:{previous_generation}"
                if not key.endswith(suffix):
                    continue
                key = key.removesuffix(suffix)
            record.idempotency_key = f"{key}:progress:{generation}"
            session.add(record)


def publish_game_deletion(session: Session, request: Request, deleted: DeletedGames) -> None:
    """Wake only affected analysis streams and the persisted clock waiter, after commit."""
    for job_id in deleted.job_ids:
        notify_analysis_job(session.get_bind().engine, job_id)
    app = request.scope.get("app")
    runtime = getattr(app.state, "play_clock_runtime", None) if app is not None else None
    if runtime is not None and deleted.session_ids:
        runtime.notify()
    request.state.skip_idempotency_cache = True
