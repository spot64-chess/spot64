from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlmodel import Session, col, select

from spot64.api.auth import require_player_token
from spot64.api.models import Player, PlayerProfile
from spot64.coach.models import CoachStudentLink
from spot64.persistence.database import get_session

router = APIRouter(prefix="/v1", tags=["coaches"])


class CoachStudentLinkRead(BaseModel):
    coach_id: str
    student_id: str
    created_at: datetime


class SharedCoachRead(BaseModel):
    coach_id: str
    display_name: str | None
    linked_at: datetime


class SharedCoachesRead(BaseModel):
    player_id: str
    coaches: list[SharedCoachRead]


@router.post(
    "/coaches/{coach_id}/students/{student_id}",
    response_model=CoachStudentLinkRead,
    status_code=status.HTTP_201_CREATED,
)
def link_student_to_coach(
    coach_id: str,
    student_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> CoachStudentLink:
    require_player_token(request, student_id, session)
    if coach_id == student_id:
        raise HTTPException(status_code=422, detail="You cannot share with yourself")
    if session.get(Player, coach_id) is None:
        raise HTTPException(status_code=404, detail="No player has this coach code")
    if session.get(CoachStudentLink, (coach_id, student_id)) is not None:
        raise HTTPException(status_code=409, detail="You already share with this coach")

    link = CoachStudentLink(coach_id=coach_id, student_id=student_id)
    session.add(link)
    session.commit()
    session.refresh(link)
    return link


@router.get("/players/{player_id}/coaches", response_model=SharedCoachesRead)
def get_shared_coaches(
    player_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> SharedCoachesRead:
    require_player_token(request, player_id, session)
    links = session.exec(
        select(CoachStudentLink, PlayerProfile.display_name)
        .outerjoin(PlayerProfile, col(PlayerProfile.player_id) == CoachStudentLink.coach_id)
        .where(CoachStudentLink.student_id == player_id)
        .order_by(col(CoachStudentLink.created_at), col(CoachStudentLink.coach_id))
    ).all()
    return SharedCoachesRead(
        player_id=player_id,
        coaches=[
            SharedCoachRead(
                coach_id=link.coach_id, display_name=display_name, linked_at=link.created_at
            )
            for link, display_name in links
        ],
    )


@router.delete(
    "/coaches/{coach_id}/students/{student_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def unlink_student_from_coach(
    coach_id: str,
    student_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> None:
    require_player_token(request, student_id, session)
    link = session.get(CoachStudentLink, (coach_id, student_id))
    if link is None:
        raise HTTPException(status_code=404, detail="You do not share with this coach")
    session.delete(link)
    session.commit()
