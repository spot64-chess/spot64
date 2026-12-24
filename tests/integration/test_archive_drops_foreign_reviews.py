"""A version 4 player archive restores without its foreign reviews."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from spot64.api.player_archive import ARCHIVE_VERSION
from tests.integration.database_snapshot import snapshot
from tests.integration.test_data_lifecycle import authorization_header, create_player_token

PLAYER = "archive-version-4-player"
# A foreign review as version 4 archives wrote it.
FOREIGN_REVIEW = {
    "id": "6b0f3c1e-0000-5000-8000-000000000001",
    "player_id": PLAYER,
    "source_card_id": 1,
    "source_review_id": 2,
    "reviewed_at": "1970-01-01T00:00:00.002000Z",
    "source_review_type": "review",
    "source_grade": 3,
    "source_interval": 12,
    "source_previous_interval": 5,
    "source_factor": 2500,
    "source_answer_ms": 8200,
    "item_id": None,
    "success": None,
    "hints_used": None,
    "elapsed_ms": None,
    "rating": None,
}


def _export(client: TestClient, token: str) -> dict[str, Any]:
    response = client.post(
        "/v1/exports", json={"player_id": PLAYER}, headers=authorization_header(token)
    )
    assert response.status_code == 200, response.text
    archive: dict[str, Any] = response.json()
    return archive


def _delete(client: TestClient, token: str) -> None:
    response = client.request(
        "DELETE",
        f"/v1/players/{PLAYER}/data",
        json={"dry_run": False, "confirmation": f"delete-{PLAYER}"},
        headers=authorization_header(token),
    )
    assert response.status_code == 200, response.text


@pytest.fixture(name="archived")
def archived_player(client: TestClient) -> tuple[dict[str, Any], str]:
    token = create_player_token(client, PLAYER, "Version four")
    archive = _export(client, token)
    _delete(client, token)
    return archive, token


@pytest.mark.parametrize("reviews", [[], [FOREIGN_REVIEW]])
def test_a_version_4_archive_restores_without_its_foreign_reviews(
    client: TestClient, archived: tuple[dict[str, Any], str], reviews: list[dict[str, Any]]
) -> None:
    archive, token = archived
    assert archive["archive_version"] == ARCHIVE_VERSION
    assert "foreign_reviews" not in archive
    earlier = {**archive, "archive_version": 4, "foreign_reviews": reviews}

    response = client.post("/v1/imports", json=earlier, headers=authorization_header(token))

    assert response.status_code == 200, response.text
    assert _export(client, token) == archive


@pytest.mark.parametrize(
    ("version", "change", "detail"),
    [
        (4, lambda archive: None, "missing field foreign_reviews"),
        (
            5,
            lambda archive: archive.update(foreign_reviews=[FOREIGN_REVIEW]),
            "unknown field foreign_reviews",
        ),
    ],
)
def test_foreign_reviews_out_of_place_are_refused_and_change_nothing(
    client: TestClient,
    db_session: Session,
    archived: tuple[dict[str, Any], str],
    version: int,
    change: Any,
    detail: str,
) -> None:
    archive, token = archived
    archive["archive_version"] = version
    change(archive)
    before = snapshot(db_session)

    response = client.post("/v1/imports", json=archive, headers=authorization_header(token))

    assert response.status_code == 400, response.text
    assert detail in response.json()["detail"]
    assert snapshot(db_session) == before
