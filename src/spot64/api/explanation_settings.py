"""Manage the authenticated owner's explicit consent to the local Ollama service."""

from __future__ import annotations

from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlmodel import Session

from spot64.api.auth import require_player_token
from spot64.content.puzzle_practice import lock_puzzle_player
from spot64.explanations.acceptance import (
    MINIMUM_TRIED_FOR_RATE,
    FallbackKind,
    ModelAcceptance,
    lesson_acceptance,
    ordered_models,
)
from spot64.explanations.settings import (
    OwnerExplanationSettings,
    operator_manages_explanations,
    stored_narrator_voice,
)
from spot64.explanations.validator import RejectionReason
from spot64.explanations.voice import NarratorVoice
from spot64.persistence.database import get_session
from spot64.providers.llm.local_ollama import detect_local_ollama, local_model_identity
from spot64.providers.llm.narrator_model import DEFAULT_NARRATOR_MODEL

router = APIRouter(prefix="/v1/players/{player_id}/explanation-settings", tags=["settings"])
_MAX_UPDATE_BYTES = 1024


class ExplanationSettingsRead(BaseModel):
    mode: Literal["disabled", "local", "operator"]
    model: str | None = None
    # Narrator voice of the local grant; null unless mode is "local".
    voice: NarratorVoice | None = None


class ExplanationProbeRead(BaseModel):
    available: bool
    models: list[str]
    # The default narrator model. Settings preselects it when it is listed;
    # a saved grant for another model is kept.
    recommended_model: str = DEFAULT_NARRATOR_MODEL


class ExplanationSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    model: str | None = Field(min_length=1, max_length=128)
    consent: bool
    # Optional. Absent keeps the saved voice; a new grant gets the default.
    voice: NarratorVoice | None = None


class ModelAcceptanceRead(BaseModel):
    model: str
    # The model of the player's grant; at most one entry, and first.
    current: bool
    # Saved lessons where this model was tried, and those whose wording it supplied.
    tried: int
    passed: int
    # Null below ``minimum_tried``. ``low`` and ``high`` bound a 95% Wilson interval.
    rate: float | None
    low: float | None
    high: float | None
    fallbacks: dict[FallbackKind, int]
    rejections: dict[RejectionReason, int]


class ExplanationAcceptanceRead(BaseModel):
    minimum_tried: int = MINIMUM_TRIED_FOR_RATE
    models: list[ModelAcceptanceRead]


def acceptance_read(entry: ModelAcceptance, current: str | None = None) -> ModelAcceptanceRead:
    rate = entry.rate
    return ModelAcceptanceRead(
        model=entry.model,
        current=entry.model == current,
        tried=entry.tried,
        passed=entry.passed,
        rate=rate.rate if rate else None,
        low=rate.low if rate else None,
        high=rate.high if rate else None,
        fallbacks=dict(entry.fallbacks),
        rejections=dict(entry.rejections),
    )


def _require_settings_control() -> None:
    if operator_manages_explanations():
        raise HTTPException(
            status_code=409, detail="Explanation wording is managed by the operator"
        )


@router.get("", response_model=ExplanationSettingsRead)
def get_explanation_settings(
    player_id: str, request: Request, response: Response, session: Session = Depends(get_session)
) -> ExplanationSettingsRead:
    require_player_token(request, player_id, session)
    response.headers["Cache-Control"] = "no-store"
    if operator_manages_explanations():
        return ExplanationSettingsRead(mode="operator")
    row = session.get(OwnerExplanationSettings, player_id)
    if row is None:
        return ExplanationSettingsRead(mode="disabled")
    return ExplanationSettingsRead(mode="local", model=row.model, voice=stored_narrator_voice(row))


@router.get("/acceptance", response_model=ExplanationAcceptanceRead)
def get_explanation_acceptance(
    player_id: str, request: Request, response: Response, session: Session = Depends(get_session)
) -> ExplanationAcceptanceRead:
    """Per model, how often its wording of the player's saved lessons passed the checks."""
    require_player_token(request, player_id, session)
    response.headers["Cache-Control"] = "no-store"
    current: str | None = None
    if not operator_manages_explanations():
        row = session.get(OwnerExplanationSettings, player_id)
        current = local_model_identity(row.model) if row is not None else None
    models = ordered_models(lesson_acceptance(session, player_id).get(player_id, []), current)
    return ExplanationAcceptanceRead(models=[acceptance_read(entry, current) for entry in models])


@router.post("/probe", response_model=ExplanationProbeRead)
async def probe_explanation_settings(
    player_id: str, request: Request, response: Response, session: Session = Depends(get_session)
) -> ExplanationProbeRead:
    require_player_token(request, player_id, session)
    _require_settings_control()
    session.rollback()  # Do not hold a database connection while awaiting the local daemon.
    models = await detect_local_ollama()
    response.headers["Cache-Control"] = "no-store"
    return ExplanationProbeRead(available=models is not None, models=models or [])


@router.put(
    "",
    response_model=ExplanationSettingsRead,
    # The handler reads the body itself to cap its size; publish the shape it validates.
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": ExplanationSettingsUpdate.model_json_schema()}
            },
        }
    },
)
async def set_explanation_settings(
    player_id: str, request: Request, response: Response, session: Session = Depends(get_session)
) -> ExplanationSettingsRead:
    require_player_token(request, player_id, session)
    _require_settings_control()
    session.rollback()
    if request.headers.get("Content-Type", "").split(";", 1)[0].strip() != "application/json":
        raise HTTPException(status_code=415, detail="Expected JSON explanation settings")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > _MAX_UPDATE_BYTES:
            raise HTTPException(status_code=413, detail="Explanation settings request is too large")
        body.extend(chunk)
    try:
        update = ExplanationSettingsUpdate.model_validate_json(body)
    except ValidationError as error:
        raise HTTPException(status_code=422, detail="Invalid explanation settings") from error

    if update.consent != (update.model is not None):
        raise HTTPException(status_code=422, detail="Enabling a model requires explicit consent")
    if update.model is None and update.voice is not None:
        raise HTTPException(status_code=422, detail="A voice applies only to an enabled model")
    if update.model is not None:
        models = await detect_local_ollama()
        if models is None:
            raise HTTPException(status_code=503, detail="Local Ollama is unavailable")
        if update.model not in models:
            raise HTTPException(status_code=422, detail="Choose an installed local Ollama model")

    # The probe can outlive the bearer; re-authorize under the owner write fence.
    lock_puzzle_player(player_id, session)
    require_player_token(request, player_id, session)
    row = session.get(OwnerExplanationSettings, player_id)
    if update.model is None:
        if row is not None:
            session.delete(row)
    elif row is None:
        row = OwnerExplanationSettings(player_id=player_id, model=update.model, voice=update.voice)
        session.add(row)
    else:
        row.model = update.model
        row.revision = uuid4().hex
        if update.voice is not None:
            row.voice = update.voice
    session.commit()
    response.headers["Cache-Control"] = "no-store"
    if update.model is None or row is None:
        return ExplanationSettingsRead(mode="disabled")
    return ExplanationSettingsRead(
        mode="local", model=update.model, voice=stored_narrator_voice(row)
    )
