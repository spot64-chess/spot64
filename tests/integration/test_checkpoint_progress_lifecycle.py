from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, select

from spot64.api.models import Player, PlayerCredential
from spot64.api.player_archive import ARCHIVE_VERSION
from spot64.learning.curriculum_models import CheckpointAttempt, CheckpointPosition

OWNER = "checkpoint-owner"
OTHER = "other-checkpoint-owner"
START = datetime(2026, 12, 16, 10)
ATTEMPTS = "checkpoint_attempts"
POSITIONS = "checkpoint_positions"


def _register(client: TestClient, player_id: str) -> dict[str, str]:
    response = client.post("/v1/players", json={"id": player_id, "display_name": player_id})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _seed(session: Session, player_id: str) -> None:
    attempts = [
        CheckpointAttempt(
            id=f"{player_id}-{3 - index}",
            player_id=player_id,
            pack_id="foundations",
            pack_version="1.0.0",
            pack_sha256="a" * 64,
            unit_id="forks",
            state=state,
            positions=2,
            review=1,
            pass_mark=1,
            started_at=START + timedelta(days=index),
            finished_at=None if state == "open" else START + timedelta(days=index, minutes=5),
            retry_from=START + timedelta(days=index + 1) if state == "failed" else None,
        )
        for index, state in enumerate(("passed", "failed", "open", "interrupted"))
    ]
    session.add_all(reversed(attempts))
    session.flush()
    for index, verdict in enumerate(("accepted", "sound", "not_accepted", None)):
        attempt = attempts[(0, 0, 1, 2)[index]]
        session.add(
            CheckpointPosition(
                id=f"{player_id}-position-{index}",
                attempt_id=attempt.id,
                player_id=player_id,
                position=int(index == 0),
                page_id=f"fork-{index}",
                review=index == 0,
                position_key="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -",
                concepts=["fork"],
                served_at=attempt.started_at,
                answered_at=attempt.started_at + timedelta(seconds=10) if verdict else None,
                move="e2e4" if verdict else None,
                verdict=verdict,
            )
        )
    session.commit()


def _records(session: Session, player_id: str) -> dict[str, list[dict[str, Any]]]:
    return {
        ATTEMPTS: [
            row.model_dump(mode="json")
            for row in session.exec(
                select(CheckpointAttempt)
                .where(col(CheckpointAttempt.player_id) == player_id)
                .order_by(col(CheckpointAttempt.started_at))
            )
        ],
        POSITIONS: [
            row.model_dump(mode="json")
            for row in session.exec(
                select(CheckpointPosition)
                .where(col(CheckpointPosition.player_id) == player_id)
                .order_by(col(CheckpointPosition.attempt_id), col(CheckpointPosition.position))
            )
        ],
    }


def _export(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    response = client.post("/v1/exports", json={"player_id": OWNER}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _delete(client: TestClient, headers: dict[str, str], *, dry_run: bool) -> dict[str, int]:
    response = client.request(
        "DELETE",
        f"/v1/players/{OWNER}/data",
        json={"dry_run": dry_run, "confirmation": f"delete-{OWNER}"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()["affected_rows"]


@pytest.fixture
def seeded(client: TestClient, db_session: Session) -> dict[str, str]:
    headers = _register(client, OWNER)
    _seed(db_session, OWNER)
    _register(client, OTHER)
    _seed(db_session, OTHER)
    return headers


def test_checkpoint_export_delete_restore_and_reset(
    client: TestClient, db_session: Session, seeded: dict[str, str]
) -> None:
    expected = _records(db_session, OWNER)
    other = _records(db_session, OTHER)
    archive = _export(client, seeded)
    assert archive["archive_version"] == ARCHIVE_VERSION
    for field in (ATTEMPTS, POSITIONS):
        assert len(expected[field]) == 4
        assert archive[field] == expected[field]

    for dry_run in (True, False):
        counts = _delete(client, seeded, dry_run=dry_run)
        assert {field: counts[field] for field in expected} == {ATTEMPTS: 4, POSITIONS: 4}
        assert _records(db_session, OWNER) == (
            expected if dry_run else {ATTEMPTS: [], POSITIONS: []}
        )
        assert _records(db_session, OTHER) == other

    # Import restores the deleted player with its original ID and token.
    restored = client.post("/v1/imports", json=archive, headers=seeded)
    assert restored.status_code == 200, restored.text
    assert _records(db_session, OWNER) == expected

    reset = client.post(
        f"/v1/players/{OWNER}/progress/reset",
        json={"confirmation": "RESET PROGRESS"},
        headers=seeded,
    )
    assert reset.status_code == 200, reset.text
    assert {field: reset.json()["cleared"][field] for field in expected} == {
        ATTEMPTS: 4,
        POSITIONS: 4,
    }
    assert _records(db_session, OWNER) == {ATTEMPTS: [], POSITIONS: []}
    assert _records(db_session, OTHER) == other


def test_version_one_archive_without_checkpoint_fields_still_imports(
    client: TestClient, db_session: Session
) -> None:
    headers = _register(client, OWNER)
    archive = _export(client, headers)
    assert _delete(client, headers, dry_run=False)["player"] == 1
    # Version 1 archives have no format name and no checkpoint sections.
    archive["archive_version"] = 1
    del archive["format"]
    del archive[ATTEMPTS], archive[POSITIONS]
    response = client.post("/v1/imports", json=archive, headers=headers)
    assert response.status_code == 200, response.text
    assert db_session.get(Player, OWNER) is not None
    assert _records(db_session, OWNER) == {ATTEMPTS: [], POSITIONS: []}


@pytest.mark.parametrize(
    ("table", "change", "message"),
    [
        (
            None,
            {"archive_version": ARCHIVE_VERSION + 1},
            f"newer version of Spot64 (archive format {ARCHIVE_VERSION + 1})",
        ),
        (ATTEMPTS, {"extra": True}, "unknown field extra in checkpoint_attempts"),
        (POSITIONS, {"extra": True}, "unknown field extra in checkpoint_positions"),
        (ATTEMPTS, "retry_from", "missing field retry_from in checkpoint_attempts"),
        (POSITIONS, "served_at", "missing field served_at in checkpoint_positions"),
        (ATTEMPTS, {"positions": "2"}, "malformed field positions in checkpoint_attempts"),
        (POSITIONS, {"review": "false"}, "malformed field review in checkpoint_positions"),
        (POSITIONS, {"attempt_id": "missing"}, "attempt outside the archive"),
        (ATTEMPTS, "duplicate", "duplicate or existing checkpoint record ID"),
        (POSITIONS, "duplicate", "duplicate or existing checkpoint record ID"),
        (ATTEMPTS, {"id": f"{OTHER}-3"}, "duplicate or existing checkpoint record ID"),
        (POSITIONS, {"id": f"{OTHER}-position-0"}, "duplicate or existing checkpoint record ID"),
        (ATTEMPTS, {"player_id": OTHER}, "belongs to another player"),
        (POSITIONS, {"player_id": OTHER}, "belongs to another player"),
        (ATTEMPTS, {"state": "open", "finished_at": None}, "multiple open checkpoint attempts"),
        (ATTEMPTS, {"state": "unknown"}, "invalid checkpoint attempt"),
        (ATTEMPTS, {"review": -1}, "invalid checkpoint attempt"),
        (ATTEMPTS, {"review": 2}, "invalid checkpoint attempt"),
        (ATTEMPTS, {"pass_mark": 0}, "invalid checkpoint attempt"),
        (ATTEMPTS, {"pass_mark": 3}, "invalid checkpoint attempt"),
        (ATTEMPTS, {"finished_at": None}, "invalid checkpoint attempt"),
        (ATTEMPTS, {"state": "open"}, "invalid checkpoint attempt"),
        (ATTEMPTS, {"state": "failed"}, "invalid checkpoint attempt"),
        (ATTEMPTS, {"retry_from": START.isoformat()}, "invalid checkpoint attempt"),
        # A number no column can hold is refused before the checkpoint checks.
        (ATTEMPTS, {"positions": 2**63}, "malformed field positions in checkpoint_attempts"),
        (ATTEMPTS, {"positions": 11}, "invalid checkpoint attempt"),
        (
            ATTEMPTS,
            {"finished_at": (START - timedelta(days=1)).isoformat()},
            "invalid checkpoint attempt",
        ),
        (
            ATTEMPTS,
            {"state": "failed", "retry_from": START.isoformat()},
            "invalid checkpoint attempt",
        ),
        (POSITIONS, {"position": -5}, "order outside its attempt"),
        (POSITIONS, {"position": 2}, "order outside its attempt"),
        (POSITIONS, {"position": 2**63}, "malformed field position in checkpoint_positions"),
        (POSITIONS, {"position_key": "not a position"}, "malformed checkpoint position key"),
        (
            POSITIONS,
            {"position_key": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"},
            "malformed checkpoint position key",
        ),
        (
            POSITIONS,
            {"served_at": (START - timedelta(days=1)).isoformat()},
            "invalid checkpoint position",
        ),
        (POSITIONS, "answered_before_served", "invalid checkpoint position"),
        (POSITIONS, "second_review", "more checkpoint positions of one kind"),
        (POSITIONS, {"verdict": "unknown"}, "invalid checkpoint position"),
        (POSITIONS, {"move": "e2e4"}, "invalid checkpoint position"),
        (POSITIONS, "unserved_answer", "invalid checkpoint position"),
        (POSITIONS, "duplicate_slot", "duplicate position order"),
        (POSITIONS, "answer:e1e1", "checkpoint move 'e1e1' is not legal in position 1 of attempt"),
        (POSITIONS, "answer:0000", "checkpoint move '0000' is not legal in position 1 of attempt"),
        (POSITIONS, "answer:e2e5", "checkpoint move 'e2e5' is not legal in position 1 of attempt"),
    ],
)
def test_invalid_checkpoint_archive_leaves_data_unchanged(
    client: TestClient,
    db_session: Session,
    seeded: dict[str, str],
    table: str | None,
    change: str | dict[str, Any],
    message: str,
) -> None:
    archive = _export(client, seeded)
    _delete(client, seeded, dry_run=False)
    other = _records(db_session, OTHER)
    if table is None:
        assert isinstance(change, dict)
        archive.update(change)
    else:
        rows = archive[table]
        if isinstance(change, dict):
            rows[0].update(change)
        elif change == "duplicate":
            rows.append(rows[0].copy())
        elif change == "unserved_answer":
            next(row for row in rows if row["verdict"] == "accepted")["served_at"] = None
        elif change == "answered_before_served":
            row = next(row for row in rows if row["verdict"] == "accepted")
            row["answered_at"] = (START - timedelta(seconds=1)).isoformat()
        elif change == "second_review":
            next(row for row in rows if row["verdict"] == "sound")["review"] = True
        elif change == "duplicate_slot":
            row = next(row for row in rows if row["verdict"] == "accepted")
            rows.append({**row, "id": "duplicate-slot"})
        elif change.startswith("answer:"):
            next(row for row in rows if row["verdict"] == "accepted")["move"] = change[7:]
        else:
            del rows[0][change]

    response = client.post("/v1/imports", json=archive, headers=seeded)
    assert response.status_code == 400, response.text
    assert message in response.json()["detail"]
    assert db_session.get(Player, OWNER) is None
    assert (
        db_session.exec(select(PlayerCredential).where(PlayerCredential.player_id == OWNER)).first()
        is None
    )
    assert _records(db_session, OWNER) == {ATTEMPTS: [], POSITIONS: []}
    assert _records(db_session, OTHER) == other
