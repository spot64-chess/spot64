from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from spot64.content.models import ContentAttempt, ContentItem, LessonAttempt, StudySession

FAMILIES = "/v1/content/opening-families"
ITALIAN = f"{FAMILIES}/italian/missions/italian_dev_minor/check"
QUEENS_GAMBIT = f"{FAMILIES}/queens_gambit/missions/qg_central_tension/check"
CARO_KANN = f"{FAMILIES}/caro_kann/missions/ck_solid_structure/check"
ITALIAN_LINE = "e2e4,e7e5,g1f3,b8c6,f1c4"
QG_LINE = "d2d4,d7d5,c2c4"
CK_LINE = "e2e4,c7c6"


def test_list_opening_families(client: TestClient, db_session: Session) -> None:
    before = db_session.exec(select(ContentItem)).all()
    response = client.get(FAMILIES)
    assert response.status_code == 200
    families = response.json()
    assert [family["id"] for family in families] == ["italian", "queens_gambit", "caro_kann"]
    assert families[0] == {
        "id": "italian",
        "name": "Italian Game",
        "learner_colour": "white",
        "instructional_purpose": "Rapid development, central tension, king safety.",
        "moves": ["e4", "e5", "Nf3", "Nc6", "Bc4"],
        "missions": [
            {
                "id": "italian_dev_minor",
                "description": "Develop both minor pieces before starting an attack.",
            }
        ],
    }
    assert families[2]["learner_colour"] == "black"
    assert db_session.exec(select(ContentItem)).all() == before


@pytest.mark.parametrize(
    ("path", "moves", "met", "after_line"),
    [
        (ITALIAN, ITALIAN_LINE + ",g8f6,b1c3", False, 2),
        (ITALIAN, ITALIAN_LINE + ",g8f6,b1c3,f8e7,d2d3,d7d6,c1g5", True, 6),
        (QUEENS_GAMBIT, QG_LINE, True, 0),
        (QUEENS_GAMBIT, QG_LINE + ",d5c4", False, 1),
        (CARO_KANN, CK_LINE, True, 0),
        (CARO_KANN, CK_LINE + ",d2d4,d7d5,e4d5,c6d5,f1b5,b8c6,b5c6,b7c6", False, 8),
    ],
)
def test_check_opening_mission_without_recording_progress(
    client: TestClient, db_session: Session, path: str, moves: str, met: bool, after_line: int
) -> None:
    items = db_session.exec(select(ContentItem)).all()
    response = client.get(path, params={"moves": moves})
    assert response.status_code == 200, response.text
    assert response.json() == {"met": met, "moves_after_line": after_line}
    assert db_session.exec(select(ContentItem)).all() == items
    assert db_session.exec(select(StudySession)).all() == []
    assert db_session.exec(select(ContentAttempt)).all() == []
    assert db_session.exec(select(LessonAttempt)).all() == []


@pytest.mark.parametrize(
    "moves",
    [
        "e2e4,e7e5",
        "e2e4,e7e5,g1f3,b8c6,f1b5",
        ITALIAN_LINE + ",e7e6",  # Empty origin square.
        ITALIAN_LINE + ",0000",  # A null move is not a legal game move.
        ITALIAN_LINE + ",Nf6",  # Continuation must use the wire move format.
        ITALIAN_LINE + "," + ",".join(["g8f6"] * 196),
    ],
)
def test_invalid_opening_position_is_rejected(client: TestClient, moves: str) -> None:
    response = client.get(ITALIAN, params={"moves": moves})
    assert response.status_code == 422


@pytest.mark.parametrize(
    "path",
    [
        f"{FAMILIES}/unknown/missions/italian_dev_minor/check",
        f"{FAMILIES}/italian/missions/unknown/check",
        f"{FAMILIES}/italian/missions/qg_central_tension/check",
    ],
)
def test_unknown_family_or_mission_is_not_found(client: TestClient, path: str) -> None:
    assert client.get(path, params={"moves": ITALIAN_LINE}).status_code == 404
