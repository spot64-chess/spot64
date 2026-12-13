from __future__ import annotations

from datetime import UTC, datetime

import chess
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlmodel import Session, col, select

from spot64.api.auth import require_authenticated_player
from spot64.api.models import PlayerProfile
from spot64.content.famous_games.curated import FAMOUS_GAMES
from spot64.content.famous_games.models import AssetItem, FamousGamePayload
from spot64.content.models import ContentAttempt, ContentItem, UncountedContentAttempt
from spot64.learning.profiling.models import SkillState
from spot64.learning.profiling.profile_update import apply_content_attempt
from spot64.persistence.database import get_session

router = APIRouter(prefix="/v1/content", tags=["content"])


class FamousGamePayloadRead(FamousGamePayload):
    """A stored game payload: the curated game plus the assets it cites."""

    assets: list[AssetItem]


class FamousGameRead(BaseModel):
    id: str
    payload: FamousGamePayloadRead
    skill_mapping: dict[str, float]

    @classmethod
    def from_content_item(cls, item: ContentItem) -> FamousGameRead:
        return cls(
            id=item.id,
            # Both routes reseed every stored payload from the curated games before reading it.
            payload=FamousGamePayloadRead.model_validate(item.payload),
            skill_mapping=item.skill_mapping,
        )


class AttemptCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    player_id: str
    decision_id: str
    hint_assisted: bool
    response_payload: dict[str, object]


class AttemptRead(BaseModel):
    id: str
    success: bool
    hint_assisted: bool
    scored: bool


def seed_famous_games(session: Session) -> None:
    # Serialize seeding and grading in one write transaction, even on a fresh database.
    if session.get_bind().dialect.name == "sqlite":
        session.execute(text("BEGIN IMMEDIATE"))
    for game in FAMOUS_GAMES:
        content_item = game.to_content_item()
        existing_item = session.get(ContentItem, content_item.id)
        if existing_item is None:
            session.add(content_item)
            continue

        existing_item.version = content_item.version
        existing_item.payload = content_item.payload
        existing_item.provenance = content_item.provenance
        existing_item.licence = content_item.licence
        existing_item.skill_mapping = content_item.skill_mapping
        existing_item.difficulty_estimate = content_item.difficulty_estimate
        session.add(existing_item)
    session.flush()


def famous_game_payload(item: ContentItem) -> FamousGamePayload:
    if item.domain != "famous_games":
        raise HTTPException(status_code=404, detail="Game not found")
    return FamousGamePayload.model_validate(item.payload)


def get_famous_game_item(game_id: str, session: Session) -> ContentItem:
    item = session.get(ContentItem, game_id)
    if item is None or item.domain != "famous_games":
        raise HTTPException(status_code=404, detail="Game not found")
    return item


@router.get("/famous-games", response_model=list[FamousGameRead])
def list_famous_games(session: Session = Depends(get_session)) -> list[FamousGameRead]:
    seed_famous_games(session)
    items = session.exec(
        select(ContentItem).where(ContentItem.domain == "famous_games").order_by(ContentItem.id)
    ).all()
    result = [FamousGameRead.from_content_item(item) for item in items]
    session.commit()
    return result


@router.get("/famous-games/{game_id}", response_model=FamousGameRead)
def get_famous_game(game_id: str, session: Session = Depends(get_session)) -> FamousGameRead:
    seed_famous_games(session)
    result = FamousGameRead.from_content_item(get_famous_game_item(game_id, session))
    session.commit()
    return result


@router.post("/famous-games/{game_id}/attempts", response_model=AttemptRead)
def record_famous_game_attempt(
    game_id: str,
    attempt_in: AttemptCreate,
    request: Request,
    session: Session = Depends(get_session),
) -> AttemptRead:
    authenticated_player_id = require_authenticated_player(request, session)
    if authenticated_player_id != attempt_in.player_id:
        raise HTTPException(status_code=404, detail="Player not found")
    seed_famous_games(session)
    # On databases with row-level locks, serialize grading for this player.
    profile = session.exec(
        select(PlayerProfile)
        .where(PlayerProfile.player_id == attempt_in.player_id)
        .with_for_update()
    ).one_or_none()
    if profile is None:
        raise HTTPException(status_code=404, detail="Player profile not found")
    item = get_famous_game_item(game_id, session)
    payload = famous_game_payload(item)
    decision = next(
        (decision for decision in payload.decisions if decision.id == attempt_in.decision_id),
        None,
    )
    if decision is None:
        raise HTTPException(status_code=422, detail="Unknown famous-game decision")

    response = attempt_in.response_payload
    revealed = response.keys() == {"revealed"} and response["revealed"] is True
    raw_move = response.get("move")
    move = raw_move.strip() if isinstance(raw_move, str) else ""
    if not revealed and (response.keys() != {"move"} or not move):
        raise HTTPException(
            status_code=422, detail="Submit either a move or a request to reveal the answer"
        )
    if not revealed:
        board = chess.Board(decision.fen)
        try:
            parsed_move = board.parse_san(move)
            if board.san(parsed_move) != move:
                raise ValueError("Move is not in canonical notation")
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Submit a legal chess move") from exc

    scored = (
        session.exec(
            select(ContentAttempt.id)
            .where(
                ContentAttempt.item_id == item.id,
                ContentAttempt.player_id == attempt_in.player_id,
                col(ContentAttempt.response_payload)["decision_id"].as_string()
                == attempt_in.decision_id,
            )
            .limit(1)
        ).first()
        is None
    )
    attempt = ContentAttempt(
        item_id=item.id,
        player_id=attempt_in.player_id,
        success=not revealed and move in decision.accepted_moves,
        hint_assisted=revealed or attempt_in.hint_assisted,
        response_payload={
            **({"revealed": True} if revealed else {"move": move}),
            "decision_id": attempt_in.decision_id,
        },
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
    )
    session.add(attempt)

    if scored:
        existing_skills = session.exec(
            select(SkillState).where(SkillState.player_id == attempt_in.player_id)
        ).all()
        updated_skills = apply_content_attempt(
            attempt,
            item,
            list(existing_skills),
            rating=profile.rating,
        )
        for skill in updated_skills:
            session.add(skill)
    else:
        session.add(UncountedContentAttempt(attempt_id=attempt.id, player_id=attempt.player_id))

    result = AttemptRead(
        id=attempt.id,
        success=attempt.success,
        hint_assisted=attempt.hint_assisted,
        scored=scored,
    )
    session.commit()
    return result
