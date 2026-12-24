"""A player's opened foundations units: recorded once each, archived, reset and deleted (#648)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from alembic import command
from fastapi.testclient import TestClient
from sqlmodel import Session, col, select

from spot64.api import foundations
from spot64.learning.curriculum import read_path
from spot64.learning.curriculum_models import UnitOpening
from spot64.persistence.database import _migration_config, create_database_engine, migrate_database

OWNER = "unit-owner"
OTHER = "other-unit-owner"
BASE = "/v1/foundations"
SECTION = "unit_openings"
START = datetime(2026, 12, 20, 10, tzinfo=UTC)


def _register(client: TestClient, player_id: str) -> dict[str, str]:
    response = client.post("/v1/players", json={"id": player_id, "display_name": player_id})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _units() -> list[str]:
    return [unit.id for unit in read_path()[1].units()]


def _seed(session: Session, player_id: str) -> None:
    first, second = _units()[:2]
    session.add_all(
        UnitOpening(
            id=f"{player_id}-{unit}",
            player_id=player_id,
            pack_id="spot64-foundations",
            unit_id=unit,
            first_opened_at=START,
            last_opened_at=START + timedelta(days=days),
        )
        for unit, days in ((first, 0), (second, 3))
    )
    session.commit()


def _rows(session: Session, player_id: str) -> list[dict[str, Any]]:
    session.expire_all()
    rows = session.exec(
        select(UnitOpening)
        .where(col(UnitOpening.player_id) == player_id)
        .order_by(col(UnitOpening.id))
    )
    return [row.model_dump(mode="json") for row in rows]


def _export(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    response = client.post("/v1/exports", json={"player_id": OWNER}, headers=headers)
    assert response.status_code == 200, response.text
    archive: dict[str, Any] = response.json()
    return archive


def _delete(client: TestClient, headers: dict[str, str], *, dry_run: bool) -> int:
    response = client.request(
        "DELETE",
        f"/v1/players/{OWNER}/data",
        json={"dry_run": dry_run, "confirmation": f"delete-{OWNER}"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    count: int = response.json()["affected_rows"][SECTION]
    return count


def test_opening_a_unit_again_moves_only_the_last_time(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, other = _register(client, OWNER), _register(client, OTHER)
    unit = _units()[0]
    refused = client.post(f"{BASE}/units/{unit}/openings", headers=owner)
    assert (refused.status_code, refused.json()["detail"]) == (409, foundations.NOT_OPENED)

    assert client.post(BASE, headers=owner).status_code == 200
    # Opening the path shows the list of units and opens none of them.
    assert _rows(db_session, OWNER) == []
    # The last time given is a clock that was set back.
    for now in (START, START + timedelta(days=2), START + timedelta(days=1)):
        monkeypatch.setattr(foundations, "_now", lambda now=now: now)
        response = client.post(f"{BASE}/units/{unit}/openings", headers=owner)
        assert response.status_code == 200, response.text
    assert response.json() == {
        "unit_id": unit,
        "first_opened_at": "2026-12-20T10:00:00Z",
        "last_opened_at": "2026-12-22T10:00:00Z",
    }
    assert [
        (row["unit_id"], row["first_opened_at"][:10], row["last_opened_at"][:10])
        for row in _rows(db_session, OWNER)
    ] == [(unit, "2026-12-20", "2026-12-22")]

    assert client.post(f"{BASE}/units/unknown/openings", headers=owner).status_code == 404
    assert client.post(f"{BASE}/units/{unit}/openings").status_code == 401
    assert client.post(f"{BASE}/units/{unit}/openings", headers=other).status_code == 409
    assert len(_rows(db_session, OWNER)) == 1 and _rows(db_session, OTHER) == []


def test_openings_export_delete_restore_and_reset(client: TestClient, db_session: Session) -> None:
    owner = _register(client, OWNER)
    _register(client, OTHER)
    _seed(db_session, OWNER)
    _seed(db_session, OTHER)
    saved, others = _rows(db_session, OWNER), _rows(db_session, OTHER)
    archive = _export(client, owner)
    assert [row["unit_id"] for row in archive[SECTION]] == [row["unit_id"] for row in saved]

    assert _delete(client, owner, dry_run=True) == 2 and _rows(db_session, OWNER) == saved
    assert _delete(client, owner, dry_run=False) == 2 and _rows(db_session, OWNER) == []
    restored = client.post("/v1/imports", json=archive, headers=owner)
    assert restored.status_code == 200, restored.text
    assert _rows(db_session, OWNER) == saved
    assert _export(client, owner)[SECTION] == archive[SECTION]

    reset = client.post(
        f"/v1/players/{OWNER}/progress/reset",
        json={"confirmation": "RESET PROGRESS"},
        headers=owner,
    )
    assert reset.status_code == 200, reset.text
    assert reset.json()["cleared"][SECTION] == 2
    assert _rows(db_session, OWNER) == [] and _rows(db_session, OTHER) == others


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"extra": 1}, f"unknown field extra in {SECTION}"),
        ({"unit_id": 1}, f"malformed field unit_id in {SECTION}"),
        ({"player_id": OTHER}, "belongs to another player"),
        ({"last_opened_at": "2026-12-19T10:00:00Z"}, "last opening is before its first"),
        ({"last_opened_at": None}, f"malformed field last_opened_at in {SECTION}"),
        ({"unit_id": "same"}, "more than one opening record for the same unit"),
        ({"id": "same"}, "duplicate or existing unit opening record ID"),
    ],
)
def test_a_broken_opening_refuses_the_archive_and_writes_nothing(
    client: TestClient, db_session: Session, change: dict[str, Any], message: str
) -> None:
    owner = _register(client, OWNER)
    _register(client, OTHER)
    _seed(db_session, OWNER)
    archive = _export(client, owner)
    _delete(client, owner, dry_run=False)
    for row in archive[SECTION]:
        row.update(change)
    response = client.post("/v1/imports", json=archive, headers=owner)
    assert response.status_code == 400 and message in response.json()["detail"], response.text
    assert _rows(db_session, OWNER) == [] and _rows(db_session, OTHER) == []


def test_an_upgrade_adds_the_table_and_a_downgrade_never_drops_an_opening(tmp_path: Path) -> None:
    before = "20261224_37"
    engine = create_database_engine(f"sqlite:///{tmp_path / 'units.db'}")
    config = _migration_config(engine)
    command.upgrade(config, before)
    assert "unitopening" not in sa.inspect(engine).get_table_names()
    migrate_database(engine)
    command.downgrade(config, before)
    assert "unitopening" not in sa.inspect(engine).get_table_names()
    migrate_database(engine)
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO player (id, created_at, preferences) "
                "VALUES ('player', '2026-12-24 00:00:00', '{}')"
            )
        )
        connection.execute(
            sa.text(
                "INSERT INTO unitopening VALUES ('one', 'player', 'spot64-foundations', 'fork', "
                "'2026-12-24 00:00:00', '2026-12-24 00:00:00')"
            )
        )
    with pytest.raises(RuntimeError, match="Cannot downgrade while opened units are recorded"):
        command.downgrade(config, before)
    with engine.connect() as connection:
        assert connection.execute(sa.text("SELECT id FROM unitopening")).scalars().all() == ["one"]
    engine.dispose()
