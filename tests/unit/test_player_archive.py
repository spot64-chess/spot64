from __future__ import annotations

import json
import re
import types
from pathlib import Path

import pytest

from spot64.api.data_lifecycle import ExportArchive
from spot64.api.player_archive import (
    ARCHIVE_FORMAT,
    ARCHIVE_SCHEMA_DIGESTS,
    ARCHIVE_SECTIONS,
    ARCHIVE_VERSION,
    FIRST_NAMED_VERSION,
    SCHEMA_PATH,
    UPGRADES,
    ArchiveRefused,
    check_envelope,
    player_archive_schema,
)
from spot64.learning.exchange_records import schema_digest

DOCUMENT = Path(__file__).resolve().parents[2] / "docs" / "player-archive.md"
ENVELOPE = {
    "format",
    "archive_version",
    "timed_session_ids",
    "credential_hash",
    "lesson_pack_notice",
}


def test_stored_schema_matches_the_models() -> None:
    stored = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert stored == player_archive_schema(), (
        "schemas/player-archive.schema.json is stale: run "
        "`uv run python -m spot64.api.player_archive`"
    )


def test_a_changed_schema_needs_a_new_archive_version() -> None:
    assert sorted(ARCHIVE_SCHEMA_DIGESTS) == list(range(FIRST_NAMED_VERSION, ARCHIVE_VERSION + 1))
    assert schema_digest(player_archive_schema()) == ARCHIVE_SCHEMA_DIGESTS[ARCHIVE_VERSION], (
        "The player archive schema changed. If archives can now hold a section, field or "
        "value an earlier version does not accept, raise ARCHIVE_VERSION with its history "
        "line and a row in docs/player-archive.md, then record the new schema's digest. "
        "Only if every archive is read exactly as before, update the current digest."
    )


def test_the_export_model_has_exactly_the_archive_sections() -> None:
    assert set(ExportArchive.model_fields) == ENVELOPE | set(ARCHIVE_SECTIONS)
    for name, section in ARCHIVE_SECTIONS.items():
        annotation = ExportArchive.model_fields[name].annotation
        many = getattr(annotation, "__origin__", None) is list
        assert many == (section.shape == "many"), name
        if not many:
            assert isinstance(annotation, types.UnionType), name


def test_the_document_lists_every_section() -> None:
    document = DOCUMENT.read_text(encoding="utf-8")
    listed = set(re.findall(r"^\| `([a-z_]+)` \|", document, flags=re.MULTILINE))
    assert listed - ENVELOPE == set(ARCHIVE_SECTIONS)


def test_the_schema_requires_every_field_of_every_record() -> None:
    schema = player_archive_schema()
    assert schema["required"] == list(schema["properties"])
    assert schema["additionalProperties"] is False
    assert schema["properties"]["format"]["const"] == ARCHIVE_FORMAT
    assert schema["properties"]["archive_version"]["const"] == ARCHIVE_VERSION
    for section in ARCHIVE_SECTIONS.values():
        definition = schema["$defs"][section.model.__name__]
        assert definition["additionalProperties"] is False
        assert definition["required"] == list(section.model.model_fields)


@pytest.mark.parametrize(
    ("archive_format", "version"),
    [(None, 0), (None, 1), (None, FIRST_NAMED_VERSION - 1), (ARCHIVE_FORMAT, ARCHIVE_VERSION)],
)
def test_the_envelope_of_each_supported_version_is_accepted(
    archive_format: str | None, version: int
) -> None:
    check_envelope(archive_format, version)


@pytest.mark.parametrize(
    ("archive_format", "version", "reason"),
    [
        ("spot64-lesson-pack", ARCHIVE_VERSION, "not a Spot64 player archive"),
        ("spot64-lesson-pack", 0, "not a Spot64 player archive"),
        (
            ARCHIVE_FORMAT,
            ARCHIVE_VERSION + 1,
            f"newer version of Spot64 (archive format {ARCHIVE_VERSION + 1})",
        ),
        (None, ARCHIVE_VERSION + 1, "newer version of Spot64"),
        (None, ARCHIVE_VERSION, f"archive format {ARCHIVE_VERSION} must name its format"),
        (ARCHIVE_FORMAT, 2, "archive format 2 cannot name its format"),
        (ARCHIVE_FORMAT, 0, "archive format 0 cannot name its format"),
    ],
)
def test_an_unsupported_envelope_is_refused_by_name(
    archive_format: str | None, version: int, reason: str
) -> None:
    with pytest.raises(ArchiveRefused, match=re.escape(reason)):
        check_envelope(archive_format, version)


def test_every_earlier_version_has_one_upgrade_step() -> None:
    assert sorted(UPGRADES) == list(range(ARCHIVE_VERSION))
