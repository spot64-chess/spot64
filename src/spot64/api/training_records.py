"""Export and import a player's training record (``spot64.learning.training_record``).

Both run on the local server for the authenticated player only; nothing is sent
anywhere else. ``docs/training-record.md`` documents the file and the import rules.
"""

from __future__ import annotations

import json
from json import JSONDecodeError
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlmodel import Session

from spot64.api.auth import require_player_token
from spot64.api.models import Player
from spot64.learning.training_record import (
    TrainingRecordRefused,
    build_training_record,
    training_record_document,
)
from spot64.learning.training_record_import import (
    TrainingImportConflict,
    TrainingImportInvalid,
    apply_import,
    plan_import,
)
from spot64.persistence.database import begin_read_snapshot, get_session

router = APIRouter(tags=["training records"])

TrainingRecordDocument = training_record_document()
# Larger files are refused before they are read into memory.
MAX_TRAINING_RECORD_BYTES = 64 * 1024 * 1024


class TrainingRecordImport(BaseModel):
    """What an import did, per section: every section is listed, zero included."""

    added: dict[str, int]
    already_present: dict[str, int]
    finished: dict[str, int]
    brought_forward: dict[str, int]


async def read_bounded_json(request: Request, what: str) -> dict[str, Any]:
    """The request body as a JSON object, refused with 413 past the byte limit.

    A declared length past the limit is refused before anything is read; otherwise the
    body is refused as soon as it passes the limit.
    """
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdecimal() and int(declared) > MAX_TRAINING_RECORD_BYTES:
        raise HTTPException(status_code=413, detail=f"{what} exceeds the supported byte limit")
    body = bytearray()
    async for chunk in request.stream():
        if len(chunk) > MAX_TRAINING_RECORD_BYTES - len(body):
            raise HTTPException(status_code=413, detail=f"{what} exceeds the supported byte limit")
        body.extend(chunk)
    try:
        document = json.loads(body)
    except (JSONDecodeError, UnicodeDecodeError) as error:
        raise HTTPException(status_code=400, detail=f"Invalid {what}: not JSON") from error
    except (ValueError, RecursionError) as error:
        # A number past Python's digit limit, or nesting past its recursion limit.
        raise HTTPException(
            status_code=400, detail=f"Invalid {what}: a number or nesting too large to read"
        ) from error
    if not isinstance(document, dict):
        raise HTTPException(status_code=400, detail=f"Invalid {what}: not a JSON object")
    return document


def _authorised_player(
    player_id: str, request: Request, session: Session = Depends(get_session)
) -> str:
    """The player the request may act for; checked before the body is read."""
    require_player_token(request, player_id, session)
    if session.get(Player, player_id) is None:
        raise HTTPException(status_code=404, detail="Player not found")
    return player_id


async def _training_record_body(request: Request) -> dict[str, Any]:
    return await read_bounded_json(request, "training record")


@router.get(
    "/v1/players/{player_id}/training-record",
    response_model=TrainingRecordDocument,
)
def export_training_record(
    player_id: str, request: Request, session: Session = Depends(get_session)
) -> dict[str, Any]:
    begin_read_snapshot(session)
    require_player_token(request, player_id, session)
    if session.get(Player, player_id) is None:
        raise HTTPException(status_code=404, detail="Player not found")
    return build_training_record(session, player_id)


@router.post(
    "/v1/players/{player_id}/training-record",
    response_model=TrainingRecordImport,
    # The documented shape is the file this version writes; the body is read raw so a
    # newer file is refused by its version rather than by its shape.
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": {"$ref": "#/components/schemas/TrainingRecord"}}
            },
        }
    },
)
def import_training_record(
    player_id: str = Depends(_authorised_player),
    document: dict[str, Any] = Depends(_training_record_body),
    session: Session = Depends(get_session),
) -> TrainingRecordImport:
    try:
        plan = plan_import(session, player_id, document)
    except (TrainingRecordRefused, TrainingImportInvalid) as error:
        raise HTTPException(status_code=400, detail=f"Invalid training record: {error}") from error
    except TrainingImportConflict as error:
        raise HTTPException(
            status_code=409, detail=f"Training record conflicts with this Spot64: {error}"
        ) from error
    apply_import(session, plan)
    session.commit()
    return TrainingRecordImport.model_validate(plan.summary())
