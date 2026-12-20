"""Export and import a player's training record (``spot64.learning.training_record``),
and turn another app's review log into one.

All run on the local server for the authenticated player only; nothing is sent
anywhere else. ``docs/training-record.md`` documents the file and the import rules.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session

from spot64.api.auth import require_player_token
from spot64.api.error_body import error_responses
from spot64.api.json_body import read_bounded_json
from spot64.api.models import Player
from spot64.api.openapi import hand_read_body
from spot64.learning.foreign_reviews import ReviewLogRefused, ReviewLogRow, convert_review_log
from spot64.learning.training_record import (
    FORMAT_VERSION,
    SECTIONS,
    TRAINING_RECORD_FORMAT,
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


# Documents the conversion route's body; the route reads and checks the body itself.
class ReviewLogUpload(BaseModel):
    """Another app's review log, to convert into a training record."""

    model_config = ConfigDict(extra="forbid")

    review_log: list[ReviewLogRow] = Field(
        description="Rows of another app's review log, each with its nine whole-number "
        "fields as written."
    )


_ACCESS_ERRORS = {
    401: "No player bearer token",
    403: "The token is not this player's",
    404: "No such player",
    413: "The file is larger than the limit",
}


class TrainingRecordImport(BaseModel):
    """What an import did, per section: every section is listed, zero included."""

    added: dict[str, int]
    already_present: dict[str, int]
    finished: dict[str, int]
    brought_forward: dict[str, int]


def _authorised_player(
    player_id: str, request: Request, session: Session = Depends(get_session)
) -> str:
    """The player the request may act for; checked before the body is read."""
    require_player_token(request, player_id, session)
    if session.get(Player, player_id) is None:
        raise HTTPException(status_code=404, detail="Player not found")
    return player_id


async def _training_record_body(request: Request) -> dict[str, Any]:
    return await read_bounded_json(request, "training record", MAX_TRAINING_RECORD_BYTES)


async def _review_log_body(request: Request) -> dict[str, Any]:
    return await read_bounded_json(request, "review log", MAX_TRAINING_RECORD_BYTES)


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
    responses=error_responses(
        {
            400: "Not a training record this Spot64 reads, or a record that breaks its rules",
            **_ACCESS_ERRORS,
            409: "The record conflicts with this Spot64's records or names records it lacks",
        }
    ),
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


@router.post(
    "/v1/players/{player_id}/training-record/foreign-review-log",
    response_model=TrainingRecordDocument,
    openapi_extra=hand_read_body(ReviewLogUpload),
    responses=error_responses(
        {400: "Not a review log, or a row outside the source's layout", **_ACCESS_ERRORS}
    ),
)
def convert_foreign_review_log(
    player_id: str = Depends(_authorised_player),
    body: dict[str, Any] = Depends(_review_log_body),
) -> dict[str, Any]:
    """A training record holding the log's rows as foreign reviews; nothing is written."""
    if set(body) != {"review_log"}:
        raise HTTPException(status_code=400, detail="Invalid review log: expected review_log")
    try:
        reviews = convert_review_log(player_id, body["review_log"])
    except ReviewLogRefused as error:
        raise HTTPException(status_code=400, detail=f"Invalid review log: {error}") from error
    record: dict[str, Any] = {
        "format": TRAINING_RECORD_FORMAT,
        "format_version": FORMAT_VERSION,
        "player_id": player_id,
        **{name: [] for name in SECTIONS},
    }
    record["foreign_reviews"] = [review.model_dump(mode="json") for review in reviews]
    return record
