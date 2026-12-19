"""Export a player's training record (``spot64.learning.training_record``).

The file is written by the local server for the authenticated player only; nothing is
sent anywhere else. ``docs/training-record.md`` documents it.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlmodel import Session

from spot64.api.auth import require_player_token
from spot64.api.models import Player
from spot64.learning.training_record import build_training_record, training_record_document
from spot64.persistence.database import begin_read_snapshot, get_session

router = APIRouter(tags=["training records"])

TrainingRecordDocument = training_record_document()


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
