"""A flashcard review log becomes a training record and imports as foreign reviews only."""

from __future__ import annotations

import json
import socket
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from sqlmodel import Session, select

from spot64.learning.foreign_reviews import ForeignReview
from spot64.learning.training_record import SCHEMA_PATH, SECTIONS
from tests.integration.database_snapshot import snapshot
from tests.integration.training_record_seed import TrainingSeed, seed_training

OWNER = "review-log-owner"
LOG = Path(__file__).resolve().parents[1] / "fixtures" / "flashcard_review_log" / "review-log.json"


def convert(client: TestClient, seed: TrainingSeed, body: Any) -> Any:
    return client.post(
        f"/v1/players/{seed.player_id}/training-record/foreign-review-log",
        json=body,
        headers=seed.headers,
    )


@pytest.fixture(name="seed")
def seeded_player(client: TestClient, db_session: Session) -> TrainingSeed:
    return seed_training(client, db_session, OWNER)


@pytest.fixture(name="log")
def review_log() -> dict[str, Any]:
    log: dict[str, Any] = json.loads(LOG.read_text(encoding="utf-8"))
    return log


def test_a_converted_log_imports_as_foreign_reviews_and_changes_nothing_else(
    client: TestClient, db_session: Session, seed: TrainingSeed, log: dict[str, Any]
) -> None:
    before = snapshot(db_session)
    response = convert(client, seed, log)
    assert response.status_code == 200, response.text
    record = response.json()
    # Conversion writes nothing.
    assert snapshot(db_session) == before
    Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))).validate(record)
    assert [name for name in SECTIONS if record[name]] == ["foreign_reviews"]

    imported = client.post(
        f"/v1/players/{OWNER}/training-record", json=record, headers=seed.headers
    )

    assert imported.status_code == 200, imported.text
    assert imported.json()["added"]["foreign_reviews"] == len(log["review_log"])
    after = snapshot(db_session)
    changed = {table for table in after if after[table] != before[table]}
    assert changed == {ForeignReview.__tablename__}
    rows = db_session.exec(select(ForeignReview).where(ForeignReview.player_id == OWNER)).all()
    # The seed's own foreign review, plus one row per log row.
    assert len(rows) == len(log["review_log"]) + 1


def test_converting_and_importing_the_same_log_again_adds_nothing(
    client: TestClient, db_session: Session, seed: TrainingSeed, log: dict[str, Any]
) -> None:
    first = convert(client, seed, log).json()
    assert (
        client.post(
            f"/v1/players/{OWNER}/training-record", json=first, headers=seed.headers
        ).status_code
        == 200
    )
    before = snapshot(db_session)

    again = convert(client, seed, log).json()
    response = client.post(f"/v1/players/{OWNER}/training-record", json=again, headers=seed.headers)

    assert response.status_code == 200, response.text
    assert set(response.json()["added"].values()) == {0}
    assert snapshot(db_session) == before


@pytest.mark.parametrize(
    ("body", "detail"),
    [
        ({"rows": []}, "Invalid review log: expected review_log"),
        ({"review_log": {}}, "Invalid review log: review_log must be a list of rows"),
        ({"review_log": [{"id": 1}]}, "Invalid review log: row 0: malformed field cid"),
        ({"review_log": [None]}, "Invalid review log: row 0: not an object"),
        ({"review_log": [[1, 2]]}, "Invalid review log: row 0: not an object"),
        (
            {
                "review_log": [
                    {
                        "id": 10**16,
                        "cid": 1,
                        "usn": 0,
                        "ease": 3,
                        "ivl": 1,
                        "lastIvl": 0,
                        "factor": 0,
                        "time": 0,
                        "type": 1,
                    }
                ]
            },
            "Invalid review log: row 0: malformed field id",
        ),
    ],
)
def test_a_log_outside_the_source_layout_is_refused(
    client: TestClient, seed: TrainingSeed, body: dict[str, Any], detail: str
) -> None:
    response = convert(client, seed, body)
    assert response.status_code == 400
    assert response.json()["detail"] == detail


def test_conversion_needs_the_players_own_token(
    client: TestClient, seed: TrainingSeed, log: dict[str, Any]
) -> None:
    response = client.post(
        f"/v1/players/{OWNER}/training-record/foreign-review-log",
        json=log,
        headers={"Authorization": "Bearer nope"},
    )
    assert response.status_code == 403


def test_conversion_opens_no_network_connection(
    monkeypatch: pytest.MonkeyPatch, client: TestClient, seed: TrainingSeed, log: dict[str, Any]
) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the review log conversion opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    assert convert(client, seed, log).status_code == 200


def test_an_unauthorised_conversion_is_refused_before_its_body_is_read(
    client: TestClient, seed: TrainingSeed
) -> None:
    response = client.post(
        f"/v1/players/{OWNER}/training-record/foreign-review-log",
        content=b"not json",
        headers={"Authorization": "Bearer nope"},
    )
    assert response.status_code == 403
