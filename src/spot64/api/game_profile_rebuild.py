"""Reconstruct skill mastery after historical game sources have been removed."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_
from sqlmodel import Session, col, select

from spot64.api.models import PlayerProfile
from spot64.api.onboarding import utc
from spot64.chess.analysis.credit_models import PositiveMoveCredit
from spot64.chess.analysis.models import PersistedLessonOpportunity
from spot64.chess.games.models import Game
from spot64.content.models import (
    ContentAttempt,
    ContentItem,
    LessonAttempt,
    UncountedContentAttempt,
)
from spot64.learning.profiling.models import ProfileObservation, SkillState
from spot64.learning.profiling.priors import get_prior_for_rating
from spot64.learning.progress import progress_reset_at
from spot64.learning.scheduling.spaced_repetition import ReviewSchedule


@dataclass(frozen=True)
class _Observation:
    observed_at: datetime
    skill_id: str
    success: bool
    hint_assisted: bool = False


def _observations(
    session: Session, player_id: str, existing: dict[str, SkillState]
) -> list[_Observation]:
    boundary = progress_reset_at(player_id, session)
    # Analyses and positive credit are prospective by game creation, not by
    # the time a saved game happens to be (re)analysed after a reset.
    current_games = (
        {
            str(game_id)
            for game_id in session.exec(
                select(Game.id).where(
                    Game.owner_player_id == player_id,
                    Game.created_at >= boundary,
                )
            ).all()
        }
        if boundary is not None
        else None
    )
    observations: list[_Observation] = []
    for diagnosis in session.exec(
        select(ProfileObservation).where(ProfileObservation.player_id == player_id)
    ).all():
        if current_games is not None and diagnosis.game_id not in current_games:
            continue
        skill = existing.get(diagnosis.skill_id)
        if diagnosis.retired_at is not None and (skill is None or skill.retired_at is None):
            continue
        observations.append(_Observation(utc(diagnosis.observed_at), diagnosis.skill_id, False))

    credits = session.exec(
        select(PositiveMoveCredit)
        .join(Game, col(Game.id) == PositiveMoveCredit.game_id)
        .where(
            PositiveMoveCredit.player_id == player_id,
            Game.created_at >= boundary if boundary is not None else True,
        )
    ).all()
    observations.extend(
        _Observation(utc(credit.credited_at), credit.skill_id, True) for credit in credits
    )

    # Only the historically applied outcomes updated mastery. In particular,
    # a successful transfer test, opening mission or skipped lesson did not.
    lessons = session.exec(
        select(LessonAttempt, PersistedLessonOpportunity, ReviewSchedule)
        .join(
            PersistedLessonOpportunity,
            col(PersistedLessonOpportunity.id) == LessonAttempt.opportunity_id,
        )
        .outerjoin(
            ReviewSchedule,
            and_(
                col(ReviewSchedule.player_id) == LessonAttempt.player_id,
                col(ReviewSchedule.item_id) == LessonAttempt.lesson_id,
            ),
        )
        .where(
            LessonAttempt.player_id == player_id,
            LessonAttempt.source_kind == "persisted_opportunity",
            LessonAttempt.grading_status == "verified",
            LessonAttempt.profile_update_result == "applied",
        )
    ).all()
    for lesson_attempt, opportunity, schedule in lessons:
        # The schedule was the writer's skill mapping and reflects taxonomy
        # migrations. Older archives may hold a graded attempt without a schedule.
        if schedule is not None:
            skill_id = schedule.skill_id
        else:
            diagnosis_spec = opportunity.lesson_spec.get("diagnosis")
            skill_id = diagnosis_spec.get("primary") if isinstance(diagnosis_spec, dict) else None
        if isinstance(skill_id, str) and lesson_attempt.success is not None:
            observations.append(
                _Observation(
                    utc(lesson_attempt.completed_at),
                    skill_id,
                    lesson_attempt.success,
                    lesson_attempt.hints_used > 0,
                )
            )

    # Famous-game content uses skill_mapping in apply_content_attempt. Puzzle
    # runs also persist ContentAttempt rows, but update puzzle Elo/FSRS only.
    # Repeat answers were recorded without counting, so they are not replayed.
    uncounted = select(UncountedContentAttempt.attempt_id).where(
        UncountedContentAttempt.player_id == player_id
    )
    content = session.exec(
        select(ContentAttempt, ContentItem)
        .join(ContentItem, col(ContentItem.id) == ContentAttempt.item_id)
        .where(
            ContentAttempt.player_id == player_id,
            ContentItem.domain == "famous_games",
            col(ContentAttempt.id).not_in(uncounted),
        )
    ).all()
    for content_attempt, item in content:
        if content_attempt.completed_at is None:
            continue
        for skill_id, weight in item.skill_mapping.items():
            if weight > 0:
                observations.append(
                    _Observation(
                        utc(content_attempt.completed_at),
                        skill_id,
                        content_attempt.success,
                        content_attempt.hint_assisted,
                    )
                )

    return sorted(
        (row for row in observations if boundary is None or row.observed_at >= boundary),
        key=lambda row: row.observed_at,
    )


def _clear_evidence(skill: SkillState) -> None:
    skill.alpha = skill.prior_alpha
    skill.beta = skill.prior_beta
    skill.last_updated = None


def rebuild_game_profile(session: Session, player_id: str) -> None:
    """Replay only surviving awarded evidence in the caller's fenced transaction.

    Use the persisted historical grade, trust and prior rather than running
    today's detectors or repeating side effects such as awarding transfer tasks.
    """
    session.flush()
    existing = {
        skill.concept_code: skill
        for skill in session.exec(select(SkillState).where(SkillState.player_id == player_id)).all()
    }
    profile = session.get(PlayerProfile, player_id)
    prior_alpha, prior_beta = get_prior_for_rating(profile.rating if profile is not None else 1500)
    replayed: dict[str, SkillState] = {}
    for observation in _observations(session, player_id, existing):
        skill = replayed.get(observation.skill_id)
        if skill is None:
            skill = existing.get(observation.skill_id)
            if skill is None:
                skill = SkillState(
                    player_id=player_id,
                    concept_code=observation.skill_id,
                    prior_alpha=prior_alpha,
                    prior_beta=prior_beta,
                )
            _clear_evidence(skill)
            replayed[observation.skill_id] = skill
        skill.apply_observation(
            success=observation.success,
            hint_assisted=observation.hint_assisted,
            timestamp=observation.observed_at,
        )

    for skill in replayed.values():
        session.add(skill)
    for code, skill in existing.items():
        if code in replayed:
            continue
        if skill.retired_at is None:
            session.delete(skill)
        else:
            # Retain the taxonomy tombstone, not mastery from the deleted game.
            _clear_evidence(skill)
            session.add(skill)
