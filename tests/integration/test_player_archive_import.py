"""Import refuses what it cannot restore exactly, before it writes anything."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session

from spot64.api import data_lifecycle
from spot64.api.player_archive import ARCHIVE_NOTICE_HEADER, ARCHIVE_SECTIONS, ARCHIVE_VERSION
from spot64.chess.analysis.models import GameMoveReview
from tests.integration.database_snapshot import snapshot
from tests.integration.test_player_archive_versions import (
    FIXTURES,
    _insert_referenced_rows,
    fresh_database_fixture,  # noqa: F401
    installed_database_fixture,  # noqa: F401
)

Restore = tuple[TestClient, Engine, dict[str, Any], dict[str, str]]


@pytest.fixture(name="current_archive")
def current_archive_fixture(fresh_database: tuple[TestClient, Engine]) -> Restore:
    """An archive this version wrote, for a player deleted from a fresh database."""
    client, engine = fresh_database
    fixture = json.loads(
        (FIXTURES / "0.3.9/test_data_lifecycle_completeness.json").read_text(encoding="utf-8")
    )
    _insert_referenced_rows(engine, fixture["referenced_rows"])
    player_id = fixture["player_id"]
    headers = {"Authorization": f"Bearer {fixture['access_token']}"}
    assert client.post("/v1/imports", json=fixture["archive"], headers=headers).status_code == 200
    archive = client.post("/v1/exports", json={"player_id": player_id}, headers=headers).json()
    assert archive["archive_version"] == ARCHIVE_VERSION
    deleted = client.request(
        "DELETE",
        f"/v1/players/{player_id}/data",
        json={"dry_run": False, "confirmation": f"delete-{player_id}"},
        headers=headers,
    )
    assert deleted.status_code == 200, deleted.text
    return client, engine, archive, headers


def _database(engine: Engine) -> dict[str, list[str]]:
    with Session(engine) as session:
        return snapshot(session)


def _assert_refused_before_writing(
    monkeypatch: pytest.MonkeyPatch, restore: Restore, detail: str
) -> None:
    client, engine, archive, headers = restore
    before = _database(engine)

    def write(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("import wrote before refusing the archive")

    with monkeypatch.context() as patch:
        patch.setattr(Session, "add", write)
        patch.setattr(Session, "add_all", write)
        response = client.post("/v1/imports", json=archive, headers=headers)

    assert response.status_code == 400, response.text
    assert response.json()["detail"] == f"Invalid archive: {detail}"
    assert _database(engine) == before


@pytest.mark.parametrize("field", [*ARCHIVE_SECTIONS, "timed_session_ids", "lesson_pack_notice"])
def test_an_archive_missing_a_section_is_refused(
    monkeypatch: pytest.MonkeyPatch, current_archive: Restore, field: str
) -> None:
    del current_archive[2][field]
    detail = "missing player data" if field == "player" else f"missing field {field}"
    _assert_refused_before_writing(monkeypatch, current_archive, detail)


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        ("unknown section", "unknown field notes"),
        ("unknown record field", "unknown field rating in games"),
        ("missing record field", "missing field ply in review_moves"),
        ("number written as text", "malformed field ply in review_moves"),
        ("number for true or false", "malformed field success in content_attempts"),
    ],
)
def test_an_archive_that_is_not_exactly_an_export_is_refused(
    monkeypatch: pytest.MonkeyPatch, current_archive: Restore, change: str, detail: str
) -> None:
    archive = current_archive[2]
    if change == "unknown section":
        archive["notes"] = []
    elif change == "unknown record field":
        archive["games"][0]["rating"] = 1500
    elif change == "missing record field":
        del archive["review_moves"][0]["ply"]
    elif change == "number written as text":
        archive["review_moves"][0]["ply"] = str(archive["review_moves"][0]["ply"])
    else:
        archive["content_attempts"][0]["success"] = 1
    _assert_refused_before_writing(monkeypatch, current_archive, detail)


@pytest.mark.parametrize(
    ("envelope", "detail"),
    [
        (
            {"archive_version": ARCHIVE_VERSION + 1},
            f"made by a newer version of Spot64 (archive format {ARCHIVE_VERSION + 1}); "
            "update Spot64 to import it",
        ),
        ({"format": "spot64-training-record"}, "this file is not a Spot64 player archive"),
    ],
)
def test_a_newer_archive_or_another_file_is_refused_by_name_whatever_its_shape(
    monkeypatch: pytest.MonkeyPatch,
    current_archive: Restore,
    envelope: dict[str, object],
    detail: str,
) -> None:
    archive = current_archive[2]
    archive.update(envelope)
    # A later version may change what a section holds, the player's included.
    archive["games"] = {"changed": "shape"}
    archive["records"] = []
    archive["player"] = [archive["player"]]
    _assert_refused_before_writing(monkeypatch, current_archive, detail)


def test_an_older_archive_missing_a_value_it_recorded_is_refused_not_filled_in(
    monkeypatch: pytest.MonkeyPatch, current_archive: Restore
) -> None:
    archive = current_archive[2]
    # A version 0 archive; every release wrote each game's creation time.
    for field in (
        "format",
        "archive_version",
        "checkpoint_attempts",
        "checkpoint_positions",
        "unit_openings",
        "blind_tests",
        "blind_test_positions",
    ):
        del archive[field]
    del archive["games"][0]["created_at"]
    _assert_refused_before_writing(
        monkeypatch, current_archive, "missing field created_at in games"
    )


def test_a_conflicting_review_move_is_refused_before_writing(
    monkeypatch: pytest.MonkeyPatch, current_archive: Restore
) -> None:
    _, engine, archive, _ = current_archive
    move = archive["review_moves"][0]
    with Session(engine) as session:
        session.add(GameMoveReview.model_validate({**move, "ply": move["ply"] + 100}))
        session.commit()
    _assert_refused_before_writing(monkeypatch, current_archive, "conflicting review move")


def test_a_failure_at_the_last_write_leaves_nothing_behind(
    monkeypatch: pytest.MonkeyPatch, current_archive: Restore
) -> None:
    client, engine, archive, headers = current_archive
    before = _database(engine)

    def commit(_session: Session) -> None:
        raise RuntimeError("the disk is full")

    with monkeypatch.context() as patch:
        patch.setattr(Session, "commit", commit)
        with pytest.raises(RuntimeError, match="the disk is full"):
            client.post("/v1/imports", json=archive, headers=headers)

    assert _database(engine) == before
    assert client.post("/v1/imports", json=archive, headers=headers).status_code == 200


@pytest.mark.parametrize(
    "body",
    [b'{"archive_version": ' + b"1" * 5000 + b"}", b"[" * 100_000 + b"]" * 100_000],
    ids=["number past the digit limit", "nesting past the recursion limit"],
)
def test_a_body_too_deep_or_long_to_read_is_refused(current_archive: Restore, body: bytes) -> None:
    client, engine, _, headers = current_archive
    before = _database(engine)
    response = client.post("/v1/imports", content=body, headers=headers)
    assert response.status_code == 400, response.text
    assert response.json()["detail"] == "Invalid archive: a number or nesting too large to read"
    assert _database(engine) == before


@pytest.mark.parametrize("sent", ["declared length", "streamed"])
def test_an_archive_past_the_size_limit_is_refused_before_it_is_parsed(
    monkeypatch: pytest.MonkeyPatch, current_archive: Restore, sent: str
) -> None:
    client, engine, archive, headers = current_archive
    body = json.dumps(archive).encode()
    # Not JSON past the limit, so a body parsed before the check would be refused with 400.
    over = body + b" not json"
    monkeypatch.setattr(data_lifecycle, "MAX_ARCHIVE_BYTES", len(body))
    before = _database(engine)

    content = over if sent == "declared length" else iter([over[:1000], over[1000:]])
    response = client.post("/v1/imports", content=content, headers=headers)

    assert response.status_code == 413, response.text
    assert response.json()["detail"] == f"archive exceeds the limit of {len(body)} bytes"
    assert _database(engine) == before
    # The same archive at exactly the limit imports.
    assert client.post("/v1/imports", content=body, headers=headers).status_code == 200


def test_an_export_past_the_size_limit_is_written_with_a_notice(
    monkeypatch: pytest.MonkeyPatch, current_archive: Restore
) -> None:
    client, _engine, archive, headers = current_archive
    assert client.post("/v1/imports", json=archive, headers=headers).status_code == 200
    export = {"player_id": archive["profile"]["player_id"]}
    written = client.post("/v1/exports", json=export, headers=headers)
    assert written.status_code == 200, written.text
    assert ARCHIVE_NOTICE_HEADER not in written.headers
    size = len(written.content)
    assert size > 10 * 1024

    # At exactly the limit the archive imports, so there is nothing to say.
    monkeypatch.setattr(data_lifecycle, "MAX_ARCHIVE_BYTES", size)
    at_limit = client.post("/v1/exports", json=export, headers=headers)
    assert len(at_limit.content) == size
    assert ARCHIVE_NOTICE_HEADER not in at_limit.headers

    monkeypatch.setattr(data_lifecycle, "MAX_ARCHIVE_BYTES", 10 * 1024)
    over = client.post("/v1/exports", json=export, headers=headers)

    assert over.status_code == 200, over.text
    notice = over.headers[ARCHIVE_NOTICE_HEADER]
    assert notice.startswith("This archive is ")
    assert notice.endswith(
        " KiB; import accepts at most 10 KiB, so it cannot be restored into Spot64 as it is."
    )
    # The whole archive is still written, and imports where the limit allows it.
    assert over.json() == written.json()
    monkeypatch.setattr(data_lifecycle, "MAX_ARCHIVE_BYTES", size)
    deleted = client.request(
        "DELETE",
        f"/v1/players/{export['player_id']}/data",
        json={"dry_run": False, "confirmation": f"delete-{export['player_id']}"},
        headers=headers,
    )
    assert deleted.status_code == 200, deleted.text
    assert client.post("/v1/imports", content=over.content, headers=headers).status_code == 200


@pytest.mark.parametrize(
    ("size", "round_up", "shown"),
    [
        (300 * 1024 * 1024, True, "300 MiB"),
        (256 * 1024 * 1024 + 1, True, "256.1 MiB"),
        (256 * 1024 * 1024, False, "256 MiB"),
        (10 * 1024 + 1, True, "10.1 KiB"),
        (10 * 1024, False, "10 KiB"),
    ],
)
def test_an_archive_just_past_the_limit_never_reads_as_the_limit(
    size: int, round_up: bool, shown: str
) -> None:
    assert data_lifecycle._size(size, round_up=round_up) == shown


@pytest.mark.parametrize("rating", [2**63, -(2**63) - 1])
def test_a_whole_number_too_large_to_store_is_refused_not_failed_on(
    monkeypatch: pytest.MonkeyPatch, current_archive: Restore, rating: int
) -> None:
    current_archive[2]["profile"]["rating"] = rating
    _assert_refused_before_writing(
        monkeypatch, current_archive, "malformed field rating in profile"
    )
