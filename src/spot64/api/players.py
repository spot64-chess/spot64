from __future__ import annotations

import re
from datetime import datetime
from hashlib import sha256
from hmac import compare_digest
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from spot64.api.auth import require_authenticated_player, require_bearer_token, require_player_token
from spot64.api.models import (
    Player,
    PlayerCredential,
    PlayerOnboarding,
    PlayerProfile,
    issue_player_token,
    player_token_hash,
)
from spot64.api.pagination import PaginatedResponse, decode_timestamp_uuid_cursor, encode_cursor
from spot64.chess.analysis.models import PersistedLessonOpportunity
from spot64.chess.games.models import Game
from spot64.chess.variants import stored_variant
from spot64.content.puzzle_practice import lock_puzzle_player
from spot64.learning.habit_models import HabitPolicy
from spot64.persistence.database import get_session

router = APIRouter(tags=["players"])

DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class PlayerCreate(BaseModel):
    id: str
    display_name: DisplayName | None = None
    preferences: dict[str, Any] = {}

    @field_validator("preferences")
    @classmethod
    def validate_preferences(cls, preferences: dict[str, Any]) -> dict[str, Any]:
        value = preferences.get("manual_bot_level")
        if "manual_bot_level" in preferences and (type(value) is not int or not 1 <= value <= 8):
            raise ValueError("manual_bot_level must be an integer from 1 to 8")
        return preferences


class PlayerRead(BaseModel):
    id: str
    preferences: dict[str, Any]


class PlayerCreateResponse(PlayerRead):
    access_token: str


class PlayerProfileRead(BaseModel):
    player_id: str
    rating: int
    display_name: str | None


class PlayerProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: DisplayName | None


def _repeat_registration(
    player: Player, token: str | None, session: Session
) -> PlayerCreateResponse:
    credential = session.get(PlayerCredential, player.id) if token is not None else None
    if (
        token is None
        or credential is None
        or not compare_digest(credential.token_hash, player_token_hash(token))
    ):
        raise HTTPException(status_code=409, detail="Player already exists")
    return PlayerCreateResponse(id=player.id, preferences=player.preferences, access_token=token)


@router.post("/v1/players", response_model=PlayerCreateResponse)
def create_player(
    player_in: PlayerCreate, request: Request, session: Session = Depends(get_session)
) -> PlayerCreateResponse:
    # A first-launch browser retains this one-time key until it receives the answer.
    # Bind the issued credential to the player so reusing a key cannot share credentials.
    registration_token = None
    if "authorization" in request.headers:
        key = require_bearer_token(request)
        if not re.fullmatch(r"[0-9a-f]{64}", key):
            raise HTTPException(status_code=400, detail="Invalid registration key")
        registration_material = f"spot64-registration:{key}:{player_in.id}"
        registration_token = sha256(registration_material.encode()).hexdigest()

    existing = session.get(Player, player_in.id)
    if existing:
        return _repeat_registration(existing, registration_token, session)

    if registration_token is None:
        access_token, token_hash = issue_player_token()
    else:
        access_token, token_hash = registration_token, player_token_hash(registration_token)
    player = Player(id=player_in.id, preferences=player_in.preferences)
    profile = PlayerProfile(player_id=player.id, display_name=player_in.display_name)
    credential = PlayerCredential(player_id=player.id, token_hash=token_hash)
    session.add(player)
    session.add(profile)
    session.add(credential)
    session.add(PlayerOnboarding(player_id=player.id))
    session.add(HabitPolicy(player_id=player.id))
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = session.get(Player, player_in.id)
        if existing is None:
            raise
        return _repeat_registration(existing, registration_token, session)

    return PlayerCreateResponse(
        id=player.id,
        preferences=player.preferences,
        access_token=access_token,
    )


def read_player_profile(player_id: str, session: Session) -> PlayerProfileRead:
    profile = session.get(PlayerProfile, player_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return PlayerProfileRead.model_validate(profile.model_dump())


@router.get("/v1/players/{player_id}/profile", response_model=PlayerProfileRead)
def get_player_profile(
    player_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> PlayerProfileRead:
    require_player_token(request, player_id, session)
    return read_player_profile(player_id, session)


@router.patch("/v1/players/{player_id}/profile", response_model=PlayerProfileRead)
def update_player_profile(
    player_id: str,
    update: PlayerProfileUpdate,
    request: Request,
    session: Session = Depends(get_session),
) -> PlayerProfileRead:
    if require_authenticated_player(request, session) != player_id:
        raise HTTPException(status_code=404, detail="Profile not found")
    # Re-authorize after taking the same fence used by account deletion/import.
    session.rollback()
    lock_puzzle_player(player_id, session)
    session.expire_all()
    if require_authenticated_player(request, session) != player_id:
        raise HTTPException(status_code=404, detail="Profile not found")
    profile = session.get(PlayerProfile, player_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Profile not found")
    profile.display_name = update.display_name
    response = PlayerProfileRead.model_validate(profile.model_dump())
    session.add(profile)
    session.commit()
    return response


class PlayerGameRead(BaseModel):
    id: UUID
    white: str
    black: str
    result: str
    date: str
    created_at: datetime
    diagnosis_count: int
    variant: str


def _diagnosis_counts(game_ids: list[UUID], session: Session) -> dict[UUID, int]:
    if not game_ids:
        return {}
    rows = session.exec(
        select(PersistedLessonOpportunity.game_id, func.count())
        .where(col(PersistedLessonOpportunity.game_id).in_(game_ids))
        .group_by(col(PersistedLessonOpportunity.game_id))
    ).all()
    return {game_id: count for game_id, count in rows}


def _decode_game_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        return decode_timestamp_uuid_cursor(cursor)
    except ValueError as error:
        raise HTTPException(status_code=400, detail="Invalid cursor") from error


@router.get("/v1/players/{player_id}/games", response_model=PaginatedResponse[PlayerGameRead])
def list_player_games(
    player_id: str,
    request: Request,
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=100),
    session: Session = Depends(get_session),
) -> PaginatedResponse[PlayerGameRead]:
    """Every game the player owns, played or imported, newest most recent first.

    ``date`` is the game's own date — an imported game keeps the date its PGN
    carried — while ``created_at`` is the row's insertion time and the sort and
    cursor key. An unfinished game is listed too, with result ``*``, so a
    client can find a session to resume.
    """
    require_player_token(request, player_id, session)

    query = (
        select(Game)
        .where(Game.owner_player_id == player_id)
        .order_by(col(Game.created_at).desc(), col(Game.id).desc())
    )
    if cursor:
        created_at, last_id = _decode_game_cursor(cursor)
        query = query.where(
            (Game.created_at < created_at) | ((Game.created_at == created_at) & (Game.id < last_id))
        )

    games = list(session.exec(query.limit(limit + 1)).all())
    next_cursor = None
    if len(games) > limit:
        games = games[:limit]
        last = games[-1]
        next_cursor = encode_cursor({"created_at": last.created_at.isoformat(), "id": str(last.id)})

    counts = _diagnosis_counts([game.id for game in games], session)
    return PaginatedResponse(
        items=[
            PlayerGameRead(
                id=game.id,
                white=game.white,
                black=game.black,
                result=game.result,
                date=game.date or game.created_at.strftime("%Y.%m.%d"),
                created_at=game.created_at,
                diagnosis_count=counts.get(game.id, 0),
                variant=stored_variant(game.headers),
            )
            for game in games
        ],
        next_cursor=next_cursor,
    )
