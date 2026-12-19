"""Importing a training record merges it into the player's records exactly once.

Every refusal leaves every table unchanged and writes nothing; a late failure leaves
no partial rows; importing the same or an overlapping file never counts a review twice.
"""

from __future__ import annotations

import json
import socket
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, SQLModel, select

import spot64.api.training_records as training_records_api
import spot64.learning.training_record_import as training_import
import spot64.persistence.database as db_module
from spot64.api.app import app
from spot64.chess.analysis.models import PersistedLessonOpportunity
from spot64.chess.games.models import PlaySession
from spot64.content.transfer_catalog import seed_transfer_positions
from spot64.learning.evaluation.transfer_measurement import TransferMeasurement
from spot64.learning.scheduling.spaced_repetition import ReviewSchedule, ScheduleReviewObservation
from spot64.learning.training_record import FORMAT_VERSION, SECTIONS
from tests.integration.database_snapshot import snapshot
from tests.integration.training_record_seed import (
    BASE,
    TrainingSeed,
    review_lesson,
    review_puzzle,
    review_repertoire,
    seed_training,
)

OWNER = "training-import-owner"
# Restored from a file, never a new verified answer.
HISTORICAL = ("schedule_review_observations", "sparring_attempts", "repertoire_attempts")
TRAINING_TABLES = {section.model.__tablename__ for section in SECTIONS.values()}


def path(seed: TrainingSeed) -> str:
    return f"/v1/players/{seed.player_id}/training-record"


def export(client: TestClient, seed: TrainingSeed) -> dict[str, Any]:
    response = client.get(path(seed), headers=seed.headers)
    assert response.status_code == 200, response.text
    record: dict[str, Any] = response.json()
    return record


def import_record(client: TestClient, seed: TrainingSeed, record: dict[str, Any]) -> Any:
    return client.post(path(seed), json=record, headers=seed.headers)


def imported(client: TestClient, seed: TrainingSeed, record: dict[str, Any]) -> dict[str, Any]:
    response = import_record(client, seed, record)
    assert response.status_code == 200, response.text
    summary: dict[str, Any] = response.json()
    return summary


def reset_progress(client: TestClient, seed: TrainingSeed) -> None:
    response = client.post(
        f"/v1/players/{seed.player_id}/progress/reset",
        json={"confirmation": "RESET PROGRESS"},
        headers=seed.headers,
    )
    assert response.status_code == 200, response.text


def training_rows(session: Session) -> dict[str, list[str]]:
    return {table: rows for table, rows in snapshot(session).items() if table in TRAINING_TABLES}


def _instant(value: Any) -> Any:
    if isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value)
        except ValueError:
            return value
        if moment.tzinfo is not None:
            return moment.astimezone(UTC).isoformat()
    return value


def canonical(record: dict[str, Any], *, historical: bool = False) -> dict[str, Any]:
    """Each section as sorted records with times as UTC instants."""
    sections: dict[str, Any] = {}
    for name in SECTIONS:
        rows = []
        for row in record[name]:
            row = {key: _instant(value) for key, value in row.items()}
            if historical and name in HISTORICAL:
                row["verification_status"] = "historical"
            rows.append(row)
        sections[name] = sorted(rows, key=lambda row: json.dumps(row, sort_keys=True))
    return sections


def assert_refused_before_writing(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
    session: Session,
    seed: TrainingSeed,
    record: dict[str, Any],
    status: int,
    detail: str,
) -> None:
    before = snapshot(session)

    def write(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("import wrote before refusing the training record")

    with monkeypatch.context() as patch:
        patch.setattr(Session, "add", write)
        patch.setattr(Session, "add_all", write)
        response = import_record(client, seed, record)

    assert response.status_code == status, response.text
    assert response.json()["detail"] == detail
    assert snapshot(session) == before


@pytest.fixture(name="seed")
def seeded_player(client: TestClient, db_session: Session) -> TrainingSeed:
    return seed_training(client, db_session, OWNER)


def test_a_record_round_trips_with_dates_ids_and_schedule_state(
    client: TestClient, db_session: Session, seed: TrainingSeed
) -> None:
    record = export(client, seed)
    reset_progress(client, seed)
    assert all(rows == [] for rows in training_rows(db_session).values())

    summary = imported(client, seed, record)

    assert summary["added"] == {name: len(record[name]) for name in SECTIONS}
    assert set(summary["already_present"].values()) == {0}
    again = export(client, seed)
    assert canonical(again) == canonical(record, historical=True)
    # Review dates, attempt identities and scheduler state, field by field.
    for name in ("review_schedules", "schedule_review_observations"):
        assert canonical(again)[name] == canonical(record, historical=True)[name], name


def test_importing_the_same_record_twice_counts_each_review_once(
    client: TestClient, db_session: Session, seed: TrainingSeed
) -> None:
    record = export(client, seed)
    reset_progress(client, seed)
    imported(client, seed, record)
    after_first = snapshot(db_session)

    summary = imported(client, seed, record)

    assert set(summary["added"].values()) == {0}
    assert summary["already_present"] == {name: len(record[name]) for name in SECTIONS}
    assert snapshot(db_session) == after_first


def test_a_record_imported_into_the_spot64_that_wrote_it_changes_nothing(
    client: TestClient, db_session: Session, seed: TrainingSeed
) -> None:
    record = export(client, seed)
    before = snapshot(db_session)

    summary = imported(client, seed, record)

    assert set(summary["added"].values()) == {0}
    assert snapshot(db_session) == before
    # Reviews recorded here stay verified.
    assert {
        row.verification_status for row in db_session.exec(select(ScheduleReviewObservation))
    } == {"verified"}


def _later_reviews(session: Session, seed: TrainingSeed) -> None:
    day = BASE + timedelta(days=3)
    review_lesson(session, seed.player_id, seed.lesson_item, seed.lesson_session, at=day)
    review_lesson(
        session,
        seed.player_id,
        seed.lesson_item,
        seed.lesson_session,
        at=day + timedelta(days=2),
        success=False,
    )
    review_puzzle(session, seed.player_id, seed.puzzle_item, at=day, solved=False)
    review_repertoire(session, seed.player_id, seed.repertoire_id, 0, at=day)


@pytest.mark.parametrize("order", ["older first", "newer first"])
def test_overlapping_records_count_each_review_once_in_either_order(
    client: TestClient, db_session: Session, seed: TrainingSeed, order: str
) -> None:
    older = export(client, seed)
    _later_reviews(db_session, seed)
    newer = export(client, seed)
    reset_progress(client, seed)
    imported(client, seed, newer)
    newer_alone = training_rows(db_session)
    reset_progress(client, seed)

    first, second = (older, newer) if order == "older first" else (newer, older)
    imported(client, seed, first)
    summary = imported(client, seed, second)

    assert training_rows(db_session) == newer_alone
    reviews = db_session.exec(select(ScheduleReviewObservation)).all()
    assert len(reviews) == len(newer["schedule_review_observations"])
    if order == "older first":
        # The lesson, puzzle and repertoire schedules moved forward by replay.
        assert summary["brought_forward"]["review_schedules"] == 3
    else:
        assert set(summary["added"].values()) == {0}


def test_a_schedule_brought_forward_matches_the_spot64_that_reviewed_it(
    client: TestClient, db_session: Session, seed: TrainingSeed
) -> None:
    older = export(client, seed)
    _later_reviews(db_session, seed)
    newer = export(client, seed)
    reset_progress(client, seed)
    imported(client, seed, older)

    imported(client, seed, newer)

    assert canonical(export(client, seed)) == canonical(newer, historical=True)


@pytest.fixture(name="refusals")
def imported_once(client: TestClient, db_session: Session, seed: TrainingSeed) -> dict[str, Any]:
    record = export(client, seed)
    reset_progress(client, seed)
    imported(client, seed, record)
    return record


def _lesson_review(record: dict[str, Any]) -> dict[str, Any]:
    return next(
        row for row in record["schedule_review_observations"] if row["source_kind"] == "lesson"
    )


def test_a_review_with_the_same_source_and_other_content_is_refused(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
    db_session: Session,
    seed: TrainingSeed,
    refusals: dict[str, Any],
) -> None:
    review = _lesson_review(refusals)
    attempt = next(row for row in refusals["lesson_attempts"] if row["id"] == review["source_id"])
    review["elapsed_ms"] = attempt["elapsed_ms"] = 13_000
    assert_refused_before_writing(
        monkeypatch,
        client,
        db_session,
        seed,
        refusals,
        409,
        f"Training record conflicts with this Spot64: lesson_attempts {attempt['id']} differs "
        "(2 conflicts)",
    )


def test_an_attempt_with_the_same_id_and_other_content_is_refused(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
    db_session: Session,
    seed: TrainingSeed,
    refusals: dict[str, Any],
) -> None:
    attempt = refusals["repertoire_attempts"][0]
    attempt["submitted_move"] = "c2c4"
    assert_refused_before_writing(
        monkeypatch,
        client,
        db_session,
        seed,
        refusals,
        409,
        f"Training record conflicts with this Spot64: repertoire_attempts {attempt['id']} differs",
    )


def test_a_schedule_with_the_same_reviews_and_another_state_is_refused(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
    db_session: Session,
    seed: TrainingSeed,
    refusals: dict[str, Any],
) -> None:
    schedule = next(
        row for row in refusals["review_schedules"] if row["item_id"] == seed.lesson_item
    )
    schedule["next_review_at"] = (BASE + timedelta(days=90)).isoformat()
    assert_refused_before_writing(
        monkeypatch,
        client,
        db_session,
        seed,
        refusals,
        409,
        "Training record conflicts with this Spot64: the schedule of "
        f"{seed.lesson_item} differs with the same reviews",
    )


def test_reviews_both_sides_lack_from_each_other_are_refused(
    monkeypatch: pytest.MonkeyPatch, client: TestClient, db_session: Session, seed: TrainingSeed
) -> None:
    older = export(client, seed)
    review_lesson(
        db_session, OWNER, seed.lesson_item, seed.lesson_session, at=BASE + timedelta(days=3)
    )
    newer = export(client, seed)
    reset_progress(client, seed)
    imported(client, seed, older)
    # A different review of the same lesson, made only here.
    review_lesson(
        db_session, OWNER, seed.lesson_item, seed.lesson_session, at=BASE + timedelta(days=4)
    )
    assert_refused_before_writing(
        monkeypatch,
        client,
        db_session,
        seed,
        newer,
        409,
        "Training record conflicts with this Spot64: this Spot64 and the file both hold "
        f"reviews of {seed.lesson_item} the other lacks",
    )


def test_a_record_naming_a_lesson_this_spot64_lacks_is_refused(
    monkeypatch: pytest.MonkeyPatch, client: TestClient, db_session: Session, seed: TrainingSeed
) -> None:
    record = export(client, seed)
    reset_progress(client, seed)
    opportunity = db_session.get(PersistedLessonOpportunity, UUID(seed.lesson_item))
    assert opportunity is not None
    db_session.delete(opportunity)
    db_session.commit()
    assert_refused_before_writing(
        monkeypatch,
        client,
        db_session,
        seed,
        record,
        409,
        f"Training record conflicts with this Spot64: it names the item {seed.lesson_item} of a "
        "review schedule, which this Spot64 does not have (2 missing records)",
    )


def test_a_record_naming_a_play_session_this_spot64_lacks_is_refused(
    monkeypatch: pytest.MonkeyPatch, client: TestClient, db_session: Session, seed: TrainingSeed
) -> None:
    record = export(client, seed)
    reset_progress(client, seed)
    for play in db_session.exec(select(PlaySession)).all():
        db_session.delete(play)
    db_session.commit()
    sparring = record["sparring_attempts"][0]["id"]
    assert_refused_before_writing(
        monkeypatch,
        client,
        db_session,
        seed,
        record,
        409,
        "Training record conflicts with this Spot64: it names the game records of sparring "
        f"attempt {sparring}, which this Spot64 does not have",
    )


@pytest.mark.parametrize("field", ["source_position_id", "target_position_id"])
def test_a_record_naming_a_transfer_position_this_spot64_lacks_is_refused(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
    db_session: Session,
    seed: TrainingSeed,
    field: str,
) -> None:
    record = export(client, seed)
    reset_progress(client, seed)
    measurement = record["transfer_measurements"][0]
    measurement[field] = "missing-position"
    assert_refused_before_writing(
        monkeypatch,
        client,
        db_session,
        seed,
        record,
        409,
        "Training record conflicts with this Spot64: it names the transfer position "
        f"missing-position of transfer test {measurement['id']}, which this Spot64 does not have",
    )


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        ({"format": "spot64-player-archive"}, "this file is not a Spot64 training record"),
        ({"format": None}, "this file is not a Spot64 training record"),
        (
            {"format_version": FORMAT_VERSION + 1},
            f"made by a newer version of Spot64 (training record format {FORMAT_VERSION + 1}); "
            "update Spot64 to import it",
        ),
        ({"format_version": "1"}, "format_version must be a whole number"),
        ({"surprise": []}, "unknown field surprise"),
        ({"player_id": "someone-else"}, "this training record belongs to another player"),
    ],
)
def test_a_file_this_version_does_not_import_changes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
    db_session: Session,
    seed: TrainingSeed,
    change: dict[str, Any],
    detail: str,
) -> None:
    record = export(client, seed)
    reset_progress(client, seed)
    record |= change
    if "format" in change and change["format"] is None:
        del record["format"]
    assert_refused_before_writing(
        monkeypatch, client, db_session, seed, record, 400, f"Invalid training record: {detail}"
    )


@pytest.mark.parametrize(
    ("section", "field", "value", "detail"),
    [
        ("review_schedules", "surprise", 1, "unknown field surprise in review_schedules"),
        ("review_schedules", "fsrs_state", "1", "malformed field fsrs_state in review_schedules"),
        (
            "schedule_review_observations",
            "reviewed_at",
            "2026-12-01T10:00:00",
            "time without a time zone in reviewed_at of schedule_review_observations",
        ),
        (
            "puzzle_runs",
            "player_id",
            "someone-else",
            "a record in puzzle_runs belongs to another player",
        ),
    ],
)
def test_a_record_with_a_bad_field_changes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
    db_session: Session,
    seed: TrainingSeed,
    section: str,
    field: str,
    value: Any,
    detail: str,
) -> None:
    record = export(client, seed)
    reset_progress(client, seed)
    record[section][0][field] = value
    assert_refused_before_writing(
        monkeypatch, client, db_session, seed, record, 400, f"Invalid training record: {detail}"
    )


def test_a_review_whose_attempt_is_missing_is_refused(
    monkeypatch: pytest.MonkeyPatch, client: TestClient, db_session: Session, seed: TrainingSeed
) -> None:
    record = export(client, seed)
    reset_progress(client, seed)
    record["puzzle_runs"] = []
    record["study_sessions"] = [
        row for row in record["study_sessions"] if row["domain"] != "puzzles"
    ]
    review = next(
        row for row in record["schedule_review_observations"] if row["source_kind"] == "puzzle"
    )
    assert_refused_before_writing(
        monkeypatch,
        client,
        db_session,
        seed,
        record,
        400,
        f"Invalid training record: the review {review['id']} does not match its attempt in "
        "puzzle_runs",
    )


@pytest.fixture(name="isolated")
def isolated_database(tmp_path: Path) -> Iterator[tuple[TestClient, Engine]]:
    """A database with one session per request, so an uncommitted write is discarded."""
    previous_engine = db_module.engine
    engine = db_module.create_database_engine(f"sqlite:///{tmp_path / 'isolated.db'}")
    db_module.engine = engine
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        seed_transfer_positions(session)

    def session_per_request() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[db_module.get_session] = session_per_request
    try:
        yield TestClient(app, raise_server_exceptions=False), engine
    finally:
        app.dependency_overrides.clear()
        db_module.engine = previous_engine
        engine.dispose()


def test_a_failure_at_the_last_write_leaves_no_partial_rows(
    monkeypatch: pytest.MonkeyPatch, isolated: tuple[TestClient, Engine]
) -> None:
    client, engine = isolated
    with Session(engine) as session:
        seed = seed_training(client, session, OWNER)
    record = export(client, seed)
    reset_progress(client, seed)
    with Session(engine) as session:
        before = snapshot(session)
    original = training_import.apply_import

    def fail_after_writing(session: Session, plan: training_import.ImportPlan) -> None:
        original(session, plan)
        raise RuntimeError("disk full at the last write")

    monkeypatch.setattr(training_records_api, "apply_import", fail_after_writing)
    response = import_record(client, seed, record)

    assert response.status_code == 500
    with Session(engine) as session:
        assert snapshot(session) == before


def test_import_opens_no_network_connection(
    monkeypatch: pytest.MonkeyPatch, client: TestClient, seed: TrainingSeed
) -> None:
    record = export(client, seed)
    reset_progress(client, seed)

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the training record import opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    imported(client, seed, record)


def test_import_needs_the_players_own_token(
    client: TestClient, db_session: Session, seed: TrainingSeed
) -> None:
    record = export(client, seed)
    before = snapshot(db_session)
    response = client.post(path(seed), json=record, headers={"Authorization": "Bearer nope"})
    assert response.status_code == 403
    assert snapshot(db_session) == before


def test_a_file_past_the_byte_limit_is_refused_before_it_is_read(
    monkeypatch: pytest.MonkeyPatch, client: TestClient, seed: TrainingSeed
) -> None:
    monkeypatch.setattr(training_records_api, "MAX_TRAINING_RECORD_BYTES", 1024)
    response = import_record(client, seed, export(client, seed))
    assert response.status_code == 413
    assert response.json()["detail"] == "training record exceeds the supported byte limit"


def test_a_second_spot64_restored_from_an_archive_brings_each_schedule_forward(
    client: TestClient, db_session: Session, seed: TrainingSeed, tmp_path: Path
) -> None:
    archived = client.post("/v1/exports", json={"player_id": OWNER}, headers=seed.headers)
    assert archived.status_code == 200, archived.text
    _later_reviews(db_session, seed)
    newer = export(client, seed)

    engine = db_module.create_database_engine(f"sqlite:///{tmp_path / 'second.db'}")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        seed_transfer_positions(session)

    def second_spot64() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    overridden = app.dependency_overrides[db_module.get_session]
    app.dependency_overrides[db_module.get_session] = second_spot64
    try:
        restored = client.post("/v1/imports", json=archived.json(), headers=seed.headers)
        assert restored.status_code == 200, restored.text
        summary = imported(client, seed, newer)
        again = export(client, seed)
        archive_after = client.post("/v1/exports", json={"player_id": OWNER}, headers=seed.headers)
        assert archive_after.status_code == 200, archive_after.text
    finally:
        app.dependency_overrides[db_module.get_session] = overridden
        engine.dispose()

    # What the import wrote is a player archive's worth of records: it restores elsewhere.
    third = db_module.create_database_engine(f"sqlite:///{tmp_path / 'third.db'}")
    SQLModel.metadata.create_all(third)
    with Session(third) as session:
        seed_transfer_positions(session)

    def third_spot64() -> Iterator[Session]:
        with Session(third) as session:
            yield session

    app.dependency_overrides[db_module.get_session] = third_spot64
    try:
        restored_again = client.post("/v1/imports", json=archive_after.json(), headers=seed.headers)
        assert restored_again.status_code == 200, restored_again.text
    finally:
        app.dependency_overrides[db_module.get_session] = overridden
        third.dispose()

    assert summary["brought_forward"]["review_schedules"] == 3
    assert canonical(again) == canonical(newer, historical=True)


def test_a_repeated_request_is_imported_again_not_answered_from_a_cache(
    client: TestClient, db_session: Session, seed: TrainingSeed
) -> None:
    record = export(client, seed)
    keyed = {**seed.headers, "Idempotency-Key": "same-import"}
    reset_progress(client, seed)
    assert client.post(path(seed), json=record, headers=keyed).status_code == 200
    reset_progress(client, seed)

    again = client.post(path(seed), json=record, headers=keyed)

    assert again.status_code == 200, again.text
    reviews = db_session.exec(select(ScheduleReviewObservation)).all()
    assert len(reviews) == len(record["schedule_review_observations"])


def test_an_unfinished_transfer_test_is_finished_from_the_file(
    client: TestClient, db_session: Session, seed: TrainingSeed
) -> None:
    scheduled = export(client, seed)
    taken_at = BASE + timedelta(days=8)
    measurement = db_session.get(TransferMeasurement, seed.pending_transfer_item)
    schedule = db_session.get(ReviewSchedule, (OWNER, seed.pending_transfer_item))
    assert measurement is not None and schedule is not None
    measurement.completed_at = taken_at
    measurement.succeeded = False
    measurement.target_move_uci = "d2d4"
    review = schedule.update(
        False,
        taken_at,
        hints_used=0,
        elapsed_ms=20_000,
        source_kind="transfer",
        source_id=measurement.id,
    )
    schedule.retired_at = taken_at
    schedule.retirement_reason = "transfer_measurement_completed"
    db_session.add_all([measurement, schedule, review])
    db_session.commit()
    taken = export(client, seed)
    reset_progress(client, seed)
    imported(client, seed, scheduled)

    summary = imported(client, seed, taken)

    assert summary["finished"]["transfer_measurements"] == 1
    assert summary["brought_forward"]["review_schedules"] == 1
    assert canonical(export(client, seed)) == canonical(taken, historical=True)


def test_an_unauthorised_request_is_refused_before_its_body_is_read(
    client: TestClient, seed: TrainingSeed
) -> None:
    response = client.post(
        path(seed), content=b"not json", headers={"Authorization": "Bearer nope"}
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "body",
    [b'{"format": ' + b"1" * 5000 + b"}", b"[" * 100_000 + b"]" * 100_000],
    ids=["number past the digit limit", "nesting past the recursion limit"],
)
def test_a_body_too_deep_or_long_to_read_is_refused(
    client: TestClient, db_session: Session, seed: TrainingSeed, body: bytes
) -> None:
    before = snapshot(db_session)
    response = client.post(path(seed), content=body, headers=seed.headers)
    assert response.status_code == 400, response.text
    assert response.json()["detail"] == (
        "Invalid training record: a number or nesting too large to read"
    )
    assert snapshot(db_session) == before


def test_a_declared_length_past_the_limit_is_refused_before_reading(
    monkeypatch: pytest.MonkeyPatch, client: TestClient, seed: TrainingSeed
) -> None:
    monkeypatch.setattr(training_records_api, "MAX_TRAINING_RECORD_BYTES", 10)
    response = client.post(path(seed), content=b"{" + b" " * 20 + b"}", headers=seed.headers)
    assert response.status_code == 413


def test_a_whole_number_too_large_to_store_is_refused_and_changes_nothing(
    monkeypatch: pytest.MonkeyPatch, client: TestClient, db_session: Session, seed: TrainingSeed
) -> None:
    record = export(client, seed)
    reset_progress(client, seed)
    record["foreign_reviews"][0]["source_interval"] = 2**70
    assert_refused_before_writing(
        monkeypatch,
        client,
        db_session,
        seed,
        record,
        400,
        "Invalid training record: malformed field source_interval in foreign_reviews",
    )
