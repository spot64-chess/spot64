"""Foreign reviews travel in the player archive and leave with the player's data."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from spot64.api.player_archive import read_archive
from spot64.learning.foreign_reviews import (
    ForeignReview,
    foreign_review_id,
    foreign_review_time,
)
from tests.integration.database_snapshot import snapshot
from tests.integration.test_data_lifecycle import authorization_header, create_player_token

PLAYER = "foreign-review-player"


def foreign_review(player_id: str, card: int, review: int, **values: Any) -> ForeignReview:
    return ForeignReview(
        id=foreign_review_id(player_id, card, review),
        player_id=player_id,
        source_card_id=card,
        source_review_id=review,
        reviewed_at=foreign_review_time(review),
        source_review_type=values.pop("source_review_type", "review"),
        source_grade=values.pop("source_grade", 3),
        source_interval=values.pop("source_interval", 12),
        source_previous_interval=values.pop("source_previous_interval", 5),
        source_factor=values.pop("source_factor", 2500),
        source_answer_ms=values.pop("source_answer_ms", 8200),
        **values,
    )


def _export(client: TestClient, token: str) -> dict[str, Any]:
    response = client.post(
        "/v1/exports", json={"player_id": PLAYER}, headers=authorization_header(token)
    )
    assert response.status_code == 200, response.text
    archive: dict[str, Any] = response.json()
    return archive


def _delete(client: TestClient, token: str) -> dict[str, Any]:
    response = client.request(
        "DELETE",
        f"/v1/players/{PLAYER}/data",
        json={"dry_run": False, "confirmation": f"delete-{PLAYER}"},
        headers=authorization_header(token),
    )
    assert response.status_code == 200, response.text
    deleted: dict[str, Any] = response.json()
    return deleted


@pytest.fixture(name="archived")
def archived_player(client: TestClient, db_session: Session) -> tuple[dict[str, Any], str]:
    token = create_player_token(client, PLAYER, "Foreign")
    db_session.add(foreign_review(PLAYER, 1_700_000_000_000, 1_734_000_000_123))
    db_session.add(
        foreign_review(
            PLAYER,
            1_700_000_000_000,
            1_734_100_000_000,
            source_review_type="manual",
            source_grade=None,
            source_answer_ms=0,
        )
    )
    db_session.commit()
    archive = _export(client, token)
    return archive, token


def test_foreign_reviews_round_trip_through_the_archive(
    client: TestClient, db_session: Session, archived: tuple[dict[str, Any], str]
) -> None:
    archive, token = archived
    assert [row["source_review_id"] for row in archive["foreign_reviews"]] == [
        1_734_000_000_123,
        1_734_100_000_000,
    ]
    assert all(
        row[field] is None
        for row in archive["foreign_reviews"]
        for field in ("item_id", "success", "hints_used", "elapsed_ms", "rating")
    )
    assert _delete(client, token)["affected_rows"]["foreign_reviews"] == 2
    assert db_session.exec(select(ForeignReview)).all() == []

    restored = client.post("/v1/imports", json=archive, headers=authorization_header(token))
    assert restored.status_code == 200, restored.text
    assert _export(client, token)["foreign_reviews"] == archive["foreign_reviews"]


def test_an_archive_written_before_foreign_reviews_restores_none(
    archived: tuple[dict[str, Any], str],
) -> None:
    archive, _ = archived
    archive["archive_version"] = 3
    del archive["foreign_reviews"]
    assert read_archive(archive)["foreign_reviews"] == []


def test_progress_reset_clears_foreign_reviews(
    client: TestClient, db_session: Session, archived: tuple[dict[str, Any], str]
) -> None:
    _, token = archived
    response = client.post(
        f"/v1/players/{PLAYER}/progress/reset",
        json={"confirmation": "RESET PROGRESS"},
        headers=authorization_header(token),
    )
    assert response.status_code == 200, response.text
    assert db_session.exec(select(ForeignReview)).all() == []


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        ({"player_id": "someone-else"}, "malformed foreign reviews"),
        ({"id": str(foreign_review_id(PLAYER, 1, 2))}, "malformed foreign reviews"),
        (
            {"reviewed_at": datetime(2026, 1, 1, tzinfo=UTC).isoformat()},
            "malformed foreign reviews",
        ),
        ({"source_grade": 5}, "malformed foreign reviews"),
        ({"source_grade": 0}, "malformed foreign reviews"),
        ({"source_review_type": "cram"}, "malformed field source_review_type in foreign_reviews"),
        ({"item_id": "lesson-1"}, "malformed field item_id in foreign_reviews"),
        ({"success": True}, "malformed field success in foreign_reviews"),
        ({"rating": 3}, "malformed field rating in foreign_reviews"),
        ({"source_answer_ms": "8200"}, "malformed field source_answer_ms in foreign_reviews"),
        ({"source_card_id": 2**63}, "malformed field source_card_id in foreign_reviews"),
        ({"source_interval": -(2**63) - 1}, "malformed field source_interval in foreign_reviews"),
    ],
)
def test_a_malformed_foreign_review_is_refused_and_changes_nothing(
    client: TestClient,
    db_session: Session,
    archived: tuple[dict[str, Any], str],
    change: dict[str, Any],
    detail: str,
) -> None:
    archive, token = archived
    _delete(client, token)
    archive["foreign_reviews"][0].update(change)
    before = snapshot(db_session)

    response = client.post("/v1/imports", json=archive, headers=authorization_header(token))

    assert response.status_code == 400, response.text
    assert response.json()["detail"] == f"Invalid archive: {detail}"
    assert snapshot(db_session) == before


def test_a_duplicated_foreign_review_is_refused(
    client: TestClient, db_session: Session, archived: tuple[dict[str, Any], str]
) -> None:
    archive, token = archived
    _delete(client, token)
    archive["foreign_reviews"].append(dict(archive["foreign_reviews"][0]))
    before = snapshot(db_session)

    response = client.post("/v1/imports", json=archive, headers=authorization_header(token))

    assert response.status_code == 400, response.text
    assert response.json()["detail"] == "Invalid archive: malformed foreign reviews"
    assert snapshot(db_session) == before
