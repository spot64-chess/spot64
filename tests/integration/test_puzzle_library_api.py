from __future__ import annotations

from fastapi.testclient import TestClient
from sqlmodel import Session

from spot64.content.models import ContentItem
from tests.integration.test_puzzle_practice import seed
from tests.integration.test_puzzle_runs import _auth


def test_empty_puzzle_library(client: TestClient) -> None:
    response = client.get("/v1/puzzles/library", headers=_auth(client))
    assert response.status_code == 200
    assert response.json() == {"puzzles": 0}


def test_library_counts_installed_puzzles_not_themes_or_other_content(
    client: TestClient, db_session: Session
) -> None:
    auth = _auth(client)
    seed(db_session, "with-themes", themes=["fork", "pin"])
    seed(db_session, "without-themes", sequence=2)
    db_session.add(ContentItem(domain="openings", provenance="Test", licence="CC0-1.0"))
    db_session.commit()

    response = client.get("/v1/puzzles/library", headers=auth)
    assert response.status_code == 200
    assert response.json() == {"puzzles": 2}

    started = client.post("/v1/puzzles/runs", headers=auth)
    assert started.json()["status"] == "ready"
    assert client.get("/v1/puzzles/library", headers=auth).json() == {"puzzles": 2}


def test_library_requires_player_authorization(client: TestClient) -> None:
    for headers in ({}, {"Authorization": "Bearer unknown-token"}):
        response = client.get("/v1/puzzles/library", headers=headers)
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
