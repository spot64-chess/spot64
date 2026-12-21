"""The training record: a player's schedules and the reviews and attempts behind them.

``GET /v1/players/{player_id}/training-record`` exports it (``spot64.api.training_records``).
It is a file of its own, apart from the player archive: review schedules, every review
observation, the attempt each review cites (with the content attempt each puzzle run
records), the transfer tests schedules point at and the study sessions those attempts
belong to. Records keep the player archive's fields, built from the same table models.
``docs/training-record.md`` documents the format, its version history and the
compatibility policy. Write the schema with
``uv run python -m spot64.learning.training_record``.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, create_model
from sqlmodel import Session, col, select

from spot64.content.models import ContentAttempt, LessonAttempt, StudySession
from spot64.content.puzzle_runs import PuzzleRun
from spot64.core.batches import select_in
from spot64.learning.evaluation.transfer_measurement import TransferMeasurement
from spot64.learning.exchange_records import (
    ExchangeRefused,
    RecordSection,
    check_section,
    close_record_definitions,
    section_type,
)
from spot64.learning.exchange_records import write_schema as write_json_schema
from spot64.learning.repertoire import RepertoireAttempt
from spot64.learning.scheduling.spaced_repetition import (
    ReviewSchedule,
    ScheduleReviewObservation,
)
from spot64.learning.sparring import SparringAttempt

TRAINING_RECORD_FORMAT = "spot64-training-record"

# The format this version writes and the newest it imports. Raise it with any change
# to what a training record may contain (a section, a field, or a value an earlier
# version does not accept), so that version refuses the file by name instead of
# dropping or misreading part of it. Each version has a line here, a schema digest
# below and a row in docs/training-record.md.
# 1: schedules, reviews, the attempts reviews cite with the content attempts of
#    puzzle runs, transfer tests, study sessions and foreign reviews.
# 2: no foreign reviews; a version 1 file imports with its `foreign_reviews` dropped.
FORMAT_VERSION = 2
# SHA-256 of the generated schema of each version.
SCHEMA_DIGESTS = {
    1: "4101452b32022d01e3e9879980852ec26868f97b2122a5dfba3184a8c6400e38",
    2: "e48fba1255697504c2c3600a936a9f96cbdadd6779d1080dd68b24a81cad6570",
}

SCHEMA_PATH = Path(__file__).resolve().parents[3] / "schemas" / "training-record.schema.json"
SCHEMA_ID = "https://github.com/spot64-chess/spot64/schemas/training-record.schema.json"

SECTIONS: dict[str, RecordSection] = {
    "review_schedules": RecordSection(ReviewSchedule, "many"),
    "schedule_review_observations": RecordSection(ScheduleReviewObservation, "many"),
    "lesson_attempts": RecordSection(LessonAttempt, "many"),
    "puzzle_runs": RecordSection(PuzzleRun, "many"),
    "content_attempts": RecordSection(ContentAttempt, "many"),
    "sparring_attempts": RecordSection(SparringAttempt, "many"),
    "repertoire_attempts": RecordSection(RepertoireAttempt, "many"),
    "transfer_measurements": RecordSection(TransferMeasurement, "many"),
    "study_sessions": RecordSection(StudySession, "many"),
}
# Fields of the file itself rather than of a record section.
ENVELOPE_FIELDS = ("format", "format_version", "player_id")


class TrainingRecordRefused(ExchangeRefused):
    """A training record this version of Spot64 does not import, with the reason."""


def check_envelope(document: dict[str, Any]) -> int:
    """Refuse a document by its format name and version alone; return the version."""
    if document.get("format") != TRAINING_RECORD_FORMAT:
        raise TrainingRecordRefused("this file is not a Spot64 training record")
    version = document.get("format_version")
    if type(version) is not int or version < 1:
        raise TrainingRecordRefused("format_version must be a whole number")
    if version > FORMAT_VERSION:
        raise TrainingRecordRefused(
            f"made by a newer version of Spot64 (training record format {version}); "
            "update Spot64 to import it"
        )
    return version


def _upgrade_1_to_2(document: dict[str, Any]) -> None:
    # Version 2 keeps no foreign reviews: a version 1 file's are dropped.
    if "foreign_reviews" not in document:
        raise TrainingRecordRefused("missing field foreign_reviews")
    del document["foreign_reviews"]


# UPGRADES[n] turns a version n file into version n + 1.
UPGRADES = {1: _upgrade_1_to_2}


def read_training_record(document: dict[str, Any]) -> dict[str, list[BaseModel]]:
    """Check the envelope, upgrade an older file in place, then check every field of
    every record; return the checked records.

    An unknown or missing field, a value of the wrong JSON type and a time without a
    time zone are refused, naming the section and field.
    """
    for step in range(check_envelope(document), FORMAT_VERSION):
        UPGRADES[step](document)
        document["format_version"] = step + 1
    expected = (*ENVELOPE_FIELDS, *SECTIONS)
    if unknown := sorted(set(document).difference(expected)):
        raise TrainingRecordRefused(f"unknown field {unknown[0]}")
    if missing := [field for field in expected if field not in document]:
        raise TrainingRecordRefused(f"missing field {missing[0]}")
    player_id = document["player_id"]
    if not isinstance(player_id, str) or not player_id:
        raise TrainingRecordRefused("player_id must be text")
    records: dict[str, list[BaseModel]] = {}
    for name, section in SECTIONS.items():
        records[name] = check_section(name, section, document[name], TrainingRecordRefused)
        for record in records[name]:
            for field, value in record:
                if isinstance(value, datetime) and value.tzinfo is None:
                    raise TrainingRecordRefused(f"time without a time zone in {field} of {name}")
    return records


def training_record_document() -> type[BaseModel]:
    """The file's fields for the API contract: every section required, records untyped.

    The published schema types every record.
    """
    fields: dict[str, Any] = {
        "format": (Literal[TRAINING_RECORD_FORMAT], ...),
        "format_version": (Literal[FORMAT_VERSION], ...),
        "player_id": (str, ...),
    }
    for name in SECTIONS:
        fields[name] = (list[dict[str, Any]], ...)
    return create_model("TrainingRecord", __config__=ConfigDict(extra="forbid"), **fields)


def training_record_schema() -> dict[str, Any]:
    """JSON Schema of the training record this version writes, from the record models."""
    fields: dict[str, Any] = {
        "format": (Literal[TRAINING_RECORD_FORMAT], ...),
        "format_version": (Literal[FORMAT_VERSION], ...),
        "player_id": (str, ...),
    }
    for name, section in SECTIONS.items():
        fields[name] = (section_type(section), ...)
    record = create_model("TrainingRecord", __config__=ConfigDict(extra="forbid"), **fields)
    schema: dict[str, Any] = {"$schema": "https://json-schema.org/draft/2020-12/schema"}
    schema.update(record.model_json_schema(mode="serialization"))
    close_record_definitions(schema, SECTIONS.values())
    schema["$id"] = SCHEMA_ID
    schema["title"] = "Spot64 training record"
    schema["description"] = (
        f"A Spot64 training record, format version {FORMAT_VERSION}: a player's review "
        "schedules, review observations, the attempts the reviews cite, transfer tests "
        "and study sessions. Every field is present and null means not recorded; times "
        "carry a time zone. Rules that span records "
        "(ownership, references to records the file does not carry, review identity and "
        "how a schedule moves on import) are in docs/training-record.md."
    )
    return schema


def write_schema(path: Path = SCHEMA_PATH) -> None:
    write_json_schema(training_record_schema(), path)


def build_training_record(session: Session, player_id: str) -> dict[str, Any]:
    """The player's training record, read from the session's current snapshot."""
    schedules = session.exec(
        select(ReviewSchedule)
        .where(col(ReviewSchedule.player_id) == player_id)
        .order_by(col(ReviewSchedule.item_id))
    ).all()
    observations = session.exec(
        select(ScheduleReviewObservation)
        .where(col(ScheduleReviewObservation.player_id) == player_id)
        .order_by(
            col(ScheduleReviewObservation.reviewed_at),
            col(ScheduleReviewObservation.source_kind),
            col(ScheduleReviewObservation.source_id),
        )
    ).all()
    sources: dict[str, set[str]] = {}
    for observation in observations:
        sources.setdefault(observation.source_kind, set()).add(observation.source_id)
    # These ID lists grow with the player's reviews and schedules, so they are read in
    # batches and each section is sorted afterwards.
    lesson_attempts = sorted(
        select_in(
            session,
            select(LessonAttempt).where(col(LessonAttempt.player_id) == player_id),
            col(LessonAttempt.id),
            sources.get("lesson", set()),
        ),
        key=lambda attempt: (attempt.completed_at, attempt.id),
    )
    puzzle_runs = sorted(
        select_in(
            session,
            select(PuzzleRun).where(col(PuzzleRun.player_id) == player_id),
            col(PuzzleRun.id),
            sources.get("puzzle", set()),
        ),
        key=lambda run: (run.started_at, run.id),
    )
    # A finished puzzle run records a content attempt with the run's ID.
    content_attempts = sorted(
        select_in(
            session,
            select(ContentAttempt).where(col(ContentAttempt.player_id) == player_id),
            col(ContentAttempt.id),
            {run.id for run in puzzle_runs},
        ),
        key=lambda attempt: attempt.id,
    )
    sparring_attempts = sorted(
        select_in(
            session,
            select(SparringAttempt).where(col(SparringAttempt.player_id) == player_id),
            col(SparringAttempt.id),
            _uuids(sources.get("sparring", set())),
        ),
        key=lambda attempt: (attempt.created_at, attempt.id),
    )
    repertoire_attempts = sorted(
        select_in(
            session,
            select(RepertoireAttempt).where(col(RepertoireAttempt.player_id) == player_id),
            col(RepertoireAttempt.id),
            _uuids(sources.get("repertoire", set())),
        ),
        key=lambda attempt: (attempt.completed_at, attempt.id),
    )
    # A transfer test is the item of its schedule as well as the source of its review.
    transfer_ids = sources.get("transfer", set()) | {schedule.item_id for schedule in schedules}
    transfer_measurements = sorted(
        select_in(
            session,
            select(TransferMeasurement).where(col(TransferMeasurement.player_id) == player_id),
            col(TransferMeasurement.id),
            transfer_ids,
        ),
        key=lambda measurement: measurement.id,
    )
    session_ids = {attempt.session_id for attempt in lesson_attempts} | {
        run.session_id for run in puzzle_runs
    }
    study_sessions = sorted(
        select_in(
            session,
            select(StudySession).where(col(StudySession.player_id) == player_id),
            col(StudySession.id),
            session_ids,
        ),
        key=lambda study: (study.started_at, study.id),
    )
    rows: dict[str, Any] = {
        "review_schedules": schedules,
        "schedule_review_observations": observations,
        "lesson_attempts": lesson_attempts,
        "puzzle_runs": puzzle_runs,
        "content_attempts": content_attempts,
        "sparring_attempts": sparring_attempts,
        "repertoire_attempts": repertoire_attempts,
        "transfer_measurements": transfer_measurements,
        "study_sessions": study_sessions,
    }
    return {
        "format": TRAINING_RECORD_FORMAT,
        "format_version": FORMAT_VERSION,
        "player_id": player_id,
        **{name: [row.model_dump(mode="json") for row in rows[name]] for name in SECTIONS},
    }


def _uuids(values: set[str]) -> set[UUID]:
    # Sparring and repertoire reviews name their attempt by its UUID.
    return {UUID(value) for value in values}


if __name__ == "__main__":
    write_schema()
