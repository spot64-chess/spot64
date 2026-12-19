"""A player's training record exports on its own, with exactly their training records."""

from __future__ import annotations

import json
import socket
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from sqlalchemy import insert
from sqlmodel import Session, col, select

from spot64.learning.scheduling.spaced_repetition import (
    ReviewSchedule,
    ScheduleReviewObservation,
)
from spot64.learning.training_record import (
    FORMAT_VERSION,
    SCHEMA_PATH,
    SECTIONS,
    TRAINING_RECORD_FORMAT,
    read_training_record,
)
from tests.integration.test_data_lifecycle import SQLITE_VARIABLE_LIMIT, sqlite_variable_limit
from tests.integration.training_record_seed import TrainingSeed, seed_training

OWNER = "training-owner"
OTHER = "training-other"


def export(client: TestClient, seed: TrainingSeed) -> dict[str, Any]:
    response = client.get(f"/v1/players/{seed.player_id}/training-record", headers=seed.headers)
    assert response.status_code == 200, response.text
    record: dict[str, Any] = response.json()
    return record


@pytest.fixture(name="seeded")
def seeded_players(client: TestClient, db_session: Session) -> tuple[TrainingSeed, TrainingSeed]:
    return seed_training(client, db_session, OWNER), seed_training(client, db_session, OTHER)


def test_export_holds_the_players_schedules_reviews_and_the_attempts_they_cite(
    client: TestClient, db_session: Session, seeded: tuple[TrainingSeed, TrainingSeed]
) -> None:
    owner, _ = seeded
    record = export(client, owner)

    assert record["format"] == TRAINING_RECORD_FORMAT
    assert record["format_version"] == FORMAT_VERSION
    assert record["player_id"] == OWNER
    assert set(record) == {"format", "format_version", "player_id", *SECTIONS}
    schedules = db_session.exec(
        select(ReviewSchedule).where(col(ReviewSchedule.player_id) == OWNER)
    ).all()
    assert (
        {row["item_id"] for row in record["review_schedules"]}
        == {
            owner.lesson_item,
            owner.puzzle_item,
            owner.sparring_item,
            owner.repertoire_item,
            owner.transfer_item,
            owner.pending_transfer_item,
        }
        == {schedule.item_id for schedule in schedules}
    )
    observations = db_session.exec(
        select(ScheduleReviewObservation).where(col(ScheduleReviewObservation.player_id) == OWNER)
    ).all()
    assert sorted(row["id"] for row in record["schedule_review_observations"]) == sorted(
        str(observation.id) for observation in observations
    )
    assert {row["source_kind"] for row in record["schedule_review_observations"]} == {
        "lesson",
        "puzzle",
        "sparring",
        "repertoire",
        "transfer",
    }
    cited = {
        (row["source_kind"], row["source_id"]) for row in record["schedule_review_observations"]
    }
    for section, kind in (
        ("lesson_attempts", "lesson"),
        ("puzzle_runs", "puzzle"),
        ("sparring_attempts", "sparring"),
        ("repertoire_attempts", "repertoire"),
    ):
        assert {(kind, row["id"]) for row in record[section]} <= cited, section
        assert len(record[section]) == 1, section
    # The opening-mission attempt no review cites stays out.
    assert all(row["source_kind"] != "opening_mission" for row in record["lesson_attempts"])
    assert [row["id"] for row in record["content_attempts"]] == [record["puzzle_runs"][0]["id"]]
    assert {row["id"] for row in record["transfer_measurements"]} == {
        owner.transfer_item,
        owner.pending_transfer_item,
    }
    assert {row["id"] for row in record["study_sessions"]} == {
        record["lesson_attempts"][0]["session_id"],
        record["puzzle_runs"][0]["session_id"],
    }
    assert len(record["foreign_reviews"]) == 1
    # Nothing of the other player's.
    assert OTHER not in json.dumps(record)


def test_export_holds_every_schedule_past_sqlites_variable_limit(
    client: TestClient, db_session: Session, seeded: tuple[TrainingSeed, TrainingSeed]
) -> None:
    owner, _ = seeded
    before = export(client, owner)
    due = datetime(2026, 12, 20, 9, tzinfo=UTC)
    items = [f"lesson:bulk-{index}" for index in range(SQLITE_VARIABLE_LIMIT + 234)]
    db_session.execute(
        insert(ReviewSchedule),
        [
            ReviewSchedule(player_id=owner.player_id, item_id=item, next_review_at=due).model_dump()
            for item in items
        ],
    )
    db_session.commit()

    with sqlite_variable_limit(db_session):
        record = export(client, owner)

    assert sorted(row["item_id"] for row in record["review_schedules"]) == sorted(
        [row["item_id"] for row in before["review_schedules"]] + items
    )
    # Every other section holds the same rows in the same order as before.
    del record["review_schedules"], before["review_schedules"]
    assert record == before


def test_a_fresh_export_validates_against_the_published_schema(
    client: TestClient, seeded: tuple[TrainingSeed, TrainingSeed]
) -> None:
    record = export(client, seeded[0])
    Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))).validate(record)
    read_training_record(record)


def test_export_needs_the_players_own_token(
    client: TestClient, seeded: tuple[TrainingSeed, TrainingSeed]
) -> None:
    owner, other = seeded
    response = client.get(f"/v1/players/{owner.player_id}/training-record", headers=other.headers)
    assert response.status_code == 403


def test_export_opens_no_network_connection(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, seeded: tuple[TrainingSeed, TrainingSeed]
) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the training record export opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    export(client, seeded[0])
