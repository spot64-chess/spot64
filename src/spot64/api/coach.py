from __future__ import annotations

import asyncio
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlmodel import Session, select

from spot64.api.auth import require_player_token
from spot64.api.players import PlayerProfileRead, read_player_profile
from spot64.api.reports import (
    EvidenceReport,
    PatternsSummaryReport,
    SkillProgressRead,
    read_player_evidence,
    read_player_patterns,
    read_player_progress,
)
from spot64.api.strength import StrengthRead, read_strength
from spot64.coach.models import CoachStudentLink
from spot64.learning.pattern_recurrence import PatternRecurrenceReport, read_pattern_recurrence
from spot64.persistence.database import get_session

router = APIRouter(prefix="/v1/coaches", tags=["coaches"])


class CoachStudentSummary(BaseModel):
    student_id: str
    profile: PlayerProfileRead
    linked_at: datetime
    skills: list[SkillProgressRead]
    patterns: PatternsSummaryReport
    strength: StrengthRead


class CoachStudentDetail(CoachStudentSummary):
    recurrence: PatternRecurrenceReport
    evidence: EvidenceReport


class CoachDashboard(BaseModel):
    coach_id: str
    students: list[CoachStudentSummary]


def _read_student_summary(link: CoachStudentLink, session: Session) -> CoachStudentSummary:
    student_id = link.student_id
    return CoachStudentSummary(
        student_id=student_id,
        profile=read_player_profile(student_id, session),
        linked_at=link.created_at,
        skills=read_player_progress(student_id, session).skills,
        patterns=PatternsSummaryReport.model_validate(
            read_player_patterns(student_id, session), from_attributes=True
        ),
        strength=read_strength(student_id, session),
    )


@router.get("/{coach_id}/dashboard", response_model=CoachDashboard)
def get_coach_dashboard(
    coach_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> CoachDashboard:
    require_player_token(request, coach_id, session)
    links = session.exec(
        select(CoachStudentLink).where(CoachStudentLink.coach_id == coach_id)
    ).all()
    students = [_read_student_summary(link, session) for link in links]
    students.sort(
        key=lambda student: (
            student.profile.display_name is None,
            (student.profile.display_name or "").casefold(),
            student.student_id,
        )
    )
    return CoachDashboard(coach_id=coach_id, students=students)


@router.get("/{coach_id}/students/{student_id}", response_model=CoachStudentDetail)
def get_coach_student(
    coach_id: str,
    student_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> CoachStudentDetail:
    require_player_token(request, coach_id, session)
    link = session.get(CoachStudentLink, (coach_id, student_id))
    if link is None:
        raise HTTPException(status_code=404, detail="This player does not share with you")

    summary = _read_student_summary(link, session)
    return CoachStudentDetail(
        **dict(summary),
        recurrence=asyncio.run(read_pattern_recurrence(student_id, session)),
        evidence=read_player_evidence(student_id, session),
    )
