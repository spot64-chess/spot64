"""Owned habit projections and explicit writes, without reward replay on reads."""

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import update
from sqlmodel import Session, col

from spot64.api.auth import require_authenticated_player
from spot64.api.models import Player
from spot64.api.reports import DiagnosisPatternRead
from spot64.learning.habit import (
    edit_goal,
    ensure_policy,
    habit_summary,
    start_target,
    target_invalidity,
)
from spot64.learning.habit_models import PatternTarget
from spot64.persistence.database import get_session

router = APIRouter(prefix="/v1/players/{player_id}/habit", tags=["habit"])


class HabitDayRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    utc_day: str
    goal: int
    qualifying_solves: int
    met: bool
    withdrawn_sources: int


class HabitSupplyRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    remaining_daily_slots: int
    eligible_lesson_retries: int
    extra_modes_available: bool


class BlockingGameRead(BaseModel):
    """The earliest game that holds the observation window back."""

    model_config = ConfigDict(extra="forbid")

    game_id: str
    session_id: str
    reason: Literal["unfinished", "analysis"]


class PatternAwardEvidenceRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    player_id: str
    award_id: str
    ordinal: int
    game_id: UUID
    analysis_job_id: UUID
    game_created_at: datetime
    job_completed_at: datetime


class PatternAwardRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    player_id: str
    target_id: str
    code: str
    policy_version: str
    window_start: str
    game_ids: list[str]
    awarded_at: datetime
    barrier_game_id: UUID | None
    barrier_analysis_job_id: UUID | None
    evidence: list[PatternAwardEvidenceRead]


class HabitTargetRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    code: str
    status: Literal["practicing", "observing", "met", "invalidated"]
    practice_count: int
    practice_game_count: int
    eligible_window_count: int
    blocking_game: BlockingGameRead | None
    invalidity_reason: str | None
    award: PatternAwardRead | None
    # The pattern as it was when tracking began.
    pattern_snapshot: DiagnosisPatternRead


class HabitSummaryRead(BaseModel):
    """The habit calendar and pattern targets; a key the projection adds fails validation."""

    model_config = ConfigDict(extra="forbid")

    utc_day: str
    goal: int
    qualifying_solves: int
    remaining: int
    pending_goal: int | None
    pending_effective_day: str | None
    current_streak: int
    best_streak: int
    # The next UTC midnight, with a +00:00 offset.
    reset_at: str
    day_status: Literal["in_progress"]
    days: list[HabitDayRead]
    supply: HabitSupplyRead
    targets: list[HabitTargetRead]
    evidence_limits: str


class GoalEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal: int = Field(strict=True, ge=1, le=2**63 - 1)


class TargetStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1)


class TargetRefresh(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _owned(request: Request, player_id: str, session: Session, *, lock: bool = False) -> None:
    authenticated = require_authenticated_player(request, session)
    if authenticated != player_id or session.get(Player, player_id) is None:
        raise HTTPException(status_code=404, detail="Player not found")
    if lock:
        # Same owner lock used by outcome transactions: serialize goal/target snapshots.
        session.execute(
            update(Player)
            .where(col(Player.id) == player_id)
            .values(preferences=col(Player.preferences))
        )
        ensure_policy(player_id, session)


def _summary(player_id: str, session: Session) -> HabitSummaryRead:
    return HabitSummaryRead.model_validate(habit_summary(player_id, session))


@router.get("", response_model=HabitSummaryRead)
def get_habit(
    player_id: str, request: Request, session: Session = Depends(get_session)
) -> HabitSummaryRead:
    _owned(request, player_id, session)
    return _summary(player_id, session)


@router.post("/goal", response_model=HabitSummaryRead)
def set_goal(
    player_id: str, body: GoalEdit, request: Request, session: Session = Depends(get_session)
) -> HabitSummaryRead:
    _owned(request, player_id, session, lock=True)
    edit_goal(player_id, body.goal, session)
    session.commit()
    return _summary(player_id, session)


@router.post("/targets", response_model=HabitSummaryRead)
def create_target(
    player_id: str, body: TargetStart, request: Request, session: Session = Depends(get_session)
) -> HabitSummaryRead:
    _owned(request, player_id, session, lock=True)
    try:
        start_target(player_id, body.code, session)
    except ValueError as error:
        # A target write persists withdrawals even if this selection is now ineligible.
        session.commit()
        raise HTTPException(status_code=409, detail=str(error)) from error
    session.commit()
    return _summary(player_id, session)


@router.post("/targets/{target_id}/refresh", response_model=HabitSummaryRead)
def refresh_target(
    player_id: str,
    target_id: str,
    body: TargetRefresh,
    request: Request,
    session: Session = Depends(get_session),
) -> HabitSummaryRead:
    _owned(request, player_id, session, lock=True)
    target = session.get(PatternTarget, target_id)
    if target is None or target.player_id != player_id:
        raise HTTPException(status_code=404, detail="Pattern target not found")
    reason = target_invalidity(target, session)
    if reason is not None and target.invalidated_at is None:
        target.invalidated_at = datetime.now(UTC)
        target.invalidation_reason = reason
        session.add(target)
    session.commit()
    return _summary(player_id, session)
