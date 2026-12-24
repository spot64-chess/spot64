"""Archives written by released Spot64 versions restore the same records.

``tests/fixtures/player_archives/<release>/`` holds archives exported by each
release's own code, from data its own lifecycle tests seeded
(``tests/fixtures/record_player_archives.py``). Each one is imported through the API
into a fresh database that the migrations built, as in an install, and exported
again; every record must come back equal, apart from the changes import makes on
purpose.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, ValidationError
from sqlalchemy import Engine
from sqlmodel import Session

import spot64.persistence.database as db_module
from spot64.api.app import app
from spot64.api.data_lifecycle import ExportArchive
from spot64.api.player_archive import SCHEMA_PATH
from spot64.content.transfer_catalog import seed_transfer_positions

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "player_archives"
ARCHIVES = sorted(FIXTURES.glob("*/*.json"))

# The archive version each release writes; None means the field is absent.
RELEASE_VERSIONS = {
    "0.1.0": None,
    "0.2.0": None,
    "0.3.0": None,
    "0.3.2": None,
    "0.3.4": None,
    "0.3.5": None,
    "0.3.8": 1,
    "0.3.9": 2,
    "0.3.11": 3,
    "0.3.16": 5,
}
_BLIND_TESTS = {"blind_tests", "blind_test_positions"}
_CHECKPOINTS = {"checkpoint_attempts", "checkpoint_positions"}
# Sections a release did not write yet; import restores them as empty.
SECTIONS_ADDED_SINCE = {
    "0.1.0": {"uncounted_content_attempts", *_CHECKPOINTS, *_BLIND_TESTS},
    "0.2.0": _CHECKPOINTS | _BLIND_TESTS,
    "0.3.0": _CHECKPOINTS | _BLIND_TESTS,
    "0.3.2": _CHECKPOINTS | _BLIND_TESTS,
    "0.3.4": _CHECKPOINTS | _BLIND_TESTS,
    "0.3.5": _CHECKPOINTS | _BLIND_TESTS,
    "0.3.8": _CHECKPOINTS | _BLIND_TESTS,
    "0.3.9": _BLIND_TESTS,
    "0.3.11": _BLIND_TESTS,
    "0.3.16": _BLIND_TESTS,
}
# Lesson opportunities gained these in three steps (0.3.2 only the digest, 0.3.4 all
# but the sentence proofs, 0.3.5 all five); a missing one was not recorded.
EXPLANATION_FIELDS = (
    "explanation_digest",
    "explanation_sentence_proofs",
    "explanation_outcome",
    "explanation_reason",
    "explanation_model",
)
# An archive is historical evidence, never a new server-verified attempt.
HISTORICAL_SECTIONS = ("sparring_attempts", "repertoire_attempts", "schedule_review_observations")
# Not player data: the format name, version and notice the exporting release wrote.
ENVELOPE = {"format", "archive_version", "lesson_pack_notice"}
TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})?")


def _release(path: Path) -> str:
    return path.parent.name


def _canonical(value: Any) -> Any:
    """Times as UTC instants: 0.1.0 and 0.2.0 wrote UTC without a time zone."""
    if isinstance(value, dict):
        return {key: _canonical(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_canonical(item) for item in value]
    if isinstance(value, str) and TIMESTAMP.fullmatch(value):
        moment = datetime.fromisoformat(value)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        return moment.astimezone(UTC).isoformat()
    return value


def _sections(archive: dict[str, Any]) -> dict[str, Any]:
    sections = {}
    for name, value in _canonical(archive).items():
        if name in ENVELOPE:
            continue
        if isinstance(value, list):
            value = sorted(value, key=lambda item: json.dumps(item, sort_keys=True))
        sections[name] = value
    return sections


def _expected_restore(release: str, archive: dict[str, Any]) -> dict[str, Any]:
    expected = json.loads(json.dumps(archive))
    for name in SECTIONS_ADDED_SINCE[release]:
        assert name not in expected
        expected[name] = []
    for opportunity in expected["lesson_opportunities"]:
        for field in EXPLANATION_FIELDS:
            opportunity.setdefault(field, None)
    for name in HISTORICAL_SECTIONS:
        for record in expected[name]:
            record["verification_status"] = "historical"
    return _sections(expected)


@pytest.fixture(name="installed_database", scope="module")
def installed_database_fixture(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """An empty database as an install has it: every migration ran, first to last."""
    path = tmp_path_factory.mktemp("installed") / "installed.db"
    engine = db_module.create_database_engine(f"sqlite:///{path}")
    db_module.migrate_database(engine)
    with Session(engine) as session:
        seed_transfer_positions(session)
    # Closing the last connection writes the write-ahead log into the file that is copied.
    engine.dispose()
    return path


@pytest.fixture(name="fresh_database")
def fresh_database_fixture(
    tmp_path: Path, installed_database: Path
) -> Iterator[tuple[TestClient, Engine]]:
    """A new database with one session per request, as in production.

    The app's background work (clocks, analysis recovery) does not start: a restored
    timed game whose clock ran out would otherwise end, and queue analysis, between
    the import and the export that is compared with it.
    """
    previous_engine = db_module.engine
    shutil.copy(installed_database, tmp_path / "restore.db")
    engine = db_module.create_database_engine(f"sqlite:///{tmp_path / 'restore.db'}")
    db_module.engine = engine

    def session_per_request() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[db_module.get_session] = session_per_request
    try:
        yield TestClient(app), engine
    finally:
        app.dependency_overrides.clear()
        db_module.engine = previous_engine
        engine.dispose()


def _insert_referenced_rows(engine: Engine, referenced: dict[str, Any]) -> None:
    """Rows an archive names but does not carry; the installed catalogue wins."""
    with engine.begin() as connection:
        for table, data in referenced.items():
            columns = data["columns"]
            statement = (
                f"INSERT OR IGNORE INTO {table} ({', '.join(columns)}) "  # noqa: S608
                f"VALUES ({', '.join('?' * len(columns))})"
            )
            for row in data["rows"]:
                connection.exec_driver_sql(statement, tuple(row))


def test_every_release_has_archives_covering_every_section() -> None:
    assert sorted({_release(path) for path in ARCHIVES}) == sorted(RELEASE_VERSIONS)
    sections = set(ExportArchive.model_fields) - ENVELOPE - {"credential_hash"}
    for release, added in SECTIONS_ADDED_SINCE.items():
        filled: set[str] = set()
        for path in FIXTURES.glob(f"{release}/*.json"):
            archive = json.loads(path.read_text(encoding="utf-8"))["archive"]
            filled |= {name for name, value in archive.items() if value}
        assert sections - added - filled == set(), release


@pytest.mark.parametrize("path", ARCHIVES, ids=lambda path: f"{_release(path)}/{path.stem}")
def test_archive_written_by_a_release_restores_the_same_records(
    fresh_database: tuple[TestClient, Engine], path: Path
) -> None:
    client, engine = fresh_database
    fixture = json.loads(path.read_text(encoding="utf-8"))
    release = fixture["release"]
    archive = fixture["archive"]
    assert release == _release(path)
    assert archive.get("archive_version") == RELEASE_VERSIONS[release]
    _insert_referenced_rows(engine, fixture["referenced_rows"])
    headers = {"Authorization": f"Bearer {fixture['access_token']}"}

    restored = client.post("/v1/imports", json=archive, headers=headers)
    assert restored.status_code == 200, restored.text
    exported = client.post("/v1/exports", json={"player_id": fixture["player_id"]}, headers=headers)
    assert exported.status_code == 200, exported.text

    # What this version writes from restored data matches the published schema.
    Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))).validate(
        exported.json()
    )
    actual = _sections(exported.json())
    expected = _expected_restore(release, archive)
    assert sorted(actual) == sorted(expected)
    for name in expected:
        assert actual[name] == expected[name], name


def _published_schema() -> Draft202012Validator:
    return Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))


@pytest.mark.parametrize(
    "change",
    ["no format", "unknown section", "unknown record field", "missing record field", "text number"],
)
def test_an_export_that_breaks_the_format_fails_the_published_schema(
    fresh_database: tuple[TestClient, Engine], change: str
) -> None:
    client, engine = fresh_database
    fixture = json.loads((FIXTURES / "0.3.9/test_data_lifecycle_completeness.json").read_text())
    _insert_referenced_rows(engine, fixture["referenced_rows"])
    headers = {"Authorization": f"Bearer {fixture['access_token']}"}
    assert client.post("/v1/imports", json=fixture["archive"], headers=headers).status_code == 200
    archive = client.post(
        "/v1/exports", json={"player_id": fixture["player_id"]}, headers=headers
    ).json()
    _published_schema().validate(archive)

    if change == "no format":
        del archive["format"]
    elif change == "unknown section":
        archive["notes"] = []
    elif change == "unknown record field":
        archive["games"][0]["rating"] = 1500
    elif change == "missing record field":
        del archive["review_moves"][0]["ply"]
    else:
        archive["review_moves"][0]["ply"] = str(archive["review_moves"][0]["ply"])

    with pytest.raises(ValidationError):
        _published_schema().validate(archive)
