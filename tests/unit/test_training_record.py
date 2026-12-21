from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from spot64.learning.exchange_records import schema_digest
from spot64.learning.training_record import (
    ENVELOPE_FIELDS,
    FORMAT_VERSION,
    SCHEMA_DIGESTS,
    SCHEMA_PATH,
    SECTIONS,
    TRAINING_RECORD_FORMAT,
    TrainingRecordRefused,
    read_training_record,
    training_record_document,
    training_record_schema,
)

DOCUMENT = Path(__file__).resolve().parents[2] / "docs" / "training-record.md"

SCHEDULE: dict[str, Any] = {
    "player_id": "p",
    "item_id": "item",
    "next_review_at": "2026-12-01T09:00:00Z",
    "last_reviewed_at": None,
    "fsrs_state": 1,
    "fsrs_step": 0,
    "fsrs_stability": None,
    "fsrs_difficulty": None,
    "legacy_interval_days": None,
    "legacy_ease_factor": None,
    "skill_id": None,
    "retired_at": None,
    "retirement_reason": None,
}


def _empty() -> dict[str, Any]:
    return {
        "format": TRAINING_RECORD_FORMAT,
        "format_version": FORMAT_VERSION,
        "player_id": "p",
        **{name: [] for name in SECTIONS},
    }


def test_stored_schema_matches_the_models() -> None:
    stored = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert stored == training_record_schema(), (
        "schemas/training-record.schema.json is stale: run "
        "`uv run python -m spot64.learning.training_record`"
    )


def test_a_changed_schema_needs_a_new_format_version() -> None:
    assert sorted(SCHEMA_DIGESTS) == list(range(1, FORMAT_VERSION + 1))
    assert schema_digest(training_record_schema()) == SCHEMA_DIGESTS[FORMAT_VERSION], (
        "The training record schema changed. If a file can now hold a section, field or "
        "value an earlier version does not accept, raise FORMAT_VERSION with its history "
        "line and a row in docs/training-record.md, then record the new schema's digest. "
        "Only if every file is read exactly as before, update the current digest."
    )


def test_the_api_contract_has_exactly_the_sections() -> None:
    model = training_record_document()
    assert set(model.model_fields) == set(ENVELOPE_FIELDS) | set(SECTIONS)
    assert all(field.is_required() for field in model.model_fields.values())


def test_the_document_lists_every_section() -> None:
    document = DOCUMENT.read_text(encoding="utf-8")
    sections = document.split("\n## Sections\n", 1)[1].split("\n## ", 1)[0]
    listed = set(re.findall(r"^\| `([a-z_]+)` \|", sections, flags=re.MULTILINE))
    assert listed == set(SECTIONS)


def test_an_empty_record_of_this_version_is_read() -> None:
    records = read_training_record(_empty())
    assert records == {name: [] for name in SECTIONS}


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"format": "spot64-player-archive"}, "this file is not a Spot64 training record"),
        ({"format": None}, "this file is not a Spot64 training record"),
        (
            {"format_version": FORMAT_VERSION + 1},
            f"made by a newer version of Spot64 (training record format {FORMAT_VERSION + 1})",
        ),
        ({"format_version": "1"}, "format_version must be a whole number"),
        ({"format_version": True}, "format_version must be a whole number"),
        ({"format_version": 0}, "format_version must be a whole number"),
        ({"credential_hash": "x"}, "unknown field credential_hash"),
        ({"player_id": ""}, "player_id must be text"),
        ({"review_schedules": {}}, "review_schedules must be a list"),
        (
            {"review_schedules": [{**SCHEDULE, "extra": 1}]},
            "unknown field extra in review_schedules",
        ),
        ({"review_schedules": [{**SCHEDULE, "fsrs_state": "1"}]}, "malformed field fsrs_state"),
        (
            {"review_schedules": [{**SCHEDULE, "fsrs_step": 2**63}]},
            "malformed field fsrs_step in review_schedules",
        ),
        (
            {"review_schedules": [{**SCHEDULE, "next_review_at": "2026-12-01T09:00:00"}]},
            "time without a time zone in next_review_at of review_schedules",
        ),
    ],
)
def test_a_file_this_version_does_not_read_is_refused_by_name(
    change: dict[str, Any], reason: str
) -> None:
    document = _empty() | change
    if change.get("format") is None and "format" in change:
        del document["format"]
    with pytest.raises(TrainingRecordRefused, match=re.escape(reason)):
        read_training_record(document)


def test_a_missing_section_is_refused() -> None:
    document = _empty()
    del document["study_sessions"]
    with pytest.raises(TrainingRecordRefused, match="missing field study_sessions"):
        read_training_record(document)


@pytest.mark.parametrize("reviews", [[], [{"id": "any", "source_card_id": 1}]])
def test_a_format_1_record_is_read_without_its_foreign_reviews(
    reviews: list[dict[str, Any]],
) -> None:
    document = _empty() | {"format_version": 1, "foreign_reviews": reviews}
    assert read_training_record(document) == {name: [] for name in SECTIONS}
    assert "foreign_reviews" not in document


def test_a_format_1_record_without_foreign_reviews_is_refused() -> None:
    with pytest.raises(TrainingRecordRefused, match="missing field foreign_reviews"):
        read_training_record(_empty() | {"format_version": 1})


def test_foreign_reviews_in_a_format_2_record_are_refused() -> None:
    with pytest.raises(TrainingRecordRefused, match="unknown field foreign_reviews"):
        read_training_record(_empty() | {"foreign_reviews": []})
