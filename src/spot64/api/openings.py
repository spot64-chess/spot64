from __future__ import annotations

from typing import Annotated, Literal

import chess
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from spot64.content.openings.curated import OPENING_FAMILIES
from spot64.content.openings.invariants import INVARIANT_CHECKERS
from spot64.content.openings.models import OpeningFamilyPayload

router = APIRouter(prefix="/v1/content/opening-families", tags=["content"])

_FAMILIES = {
    family.family_id: family
    for family in (OpeningFamilyPayload.model_validate(item.payload) for item in OPENING_FAMILIES)
}


class OpeningMissionRead(BaseModel):
    id: str
    description: str


class OpeningFamilyRead(BaseModel):
    id: str
    name: str
    learner_colour: Literal["white", "black"]
    instructional_purpose: str
    moves: list[str]
    missions: list[OpeningMissionRead]


class MissionCheckRead(BaseModel):
    met: bool
    moves_after_line: int


@router.get("")
def list_opening_families() -> list[OpeningFamilyRead]:
    return [
        OpeningFamilyRead(
            id=family.family_id,
            name=family.name,
            learner_colour=family.learner_colour,
            instructional_purpose=family.instructional_purpose,
            moves=family.moves,
            missions=[
                OpeningMissionRead(id=mission.id, description=mission.description)
                for mission in family.missions
            ],
        )
        for family in _FAMILIES.values()
    ]


@router.get("/{family_id}/missions/{mission_id}/check")
def check_opening_mission(
    family_id: str,
    mission_id: str,
    moves: Annotated[
        str,
        Query(
            max_length=1199,
            pattern=r"^([a-h][1-8][a-h][1-8][qrbn]?)(,[a-h][1-8][a-h][1-8][qrbn]?){0,199}$",
        ),
    ],
) -> MissionCheckRead:
    family = _FAMILIES.get(family_id)
    if family is None:
        raise HTTPException(status_code=404, detail="Opening family not found")
    mission = next((mission for mission in family.missions if mission.id == mission_id), None)
    if mission is None:
        raise HTTPException(status_code=404, detail="Opening mission not found")

    played = moves.split(",")
    board = chess.Board()
    line = [board.push_san(move).uci() for move in family.moves]
    if played[: len(line)] != line:
        raise HTTPException(status_code=422, detail="Moves must start with the opening line")
    for move in played[len(line) :]:
        try:
            board.push_uci(move)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Illegal chess move") from exc

    return MissionCheckRead(
        met=INVARIANT_CHECKERS[mission.invariant_type](board, family.learner_colour == "white"),
        moves_after_line=len(played) - len(line),
    )
