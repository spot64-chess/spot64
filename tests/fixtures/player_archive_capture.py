"""Pytest plugin that saves the first player archive a test run exports.

``record_player_archives.py`` loads it into the test run of a released version's
own checkout, so the archive is written by that version's code. It also saves the
access token import needs and the shared rows the archive refers to by ID (built-in
content, transfer positions and other players), which an archive does not carry.
Only the standard library and the release's own packages are imported.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

OUTPUT = Path(os.environ["SPOT64_ARCHIVE_FIXTURE"])
# Tables outside the archive that its records may name, with their key columns.
REFERENCED_TABLES = {
    "contentitem": ("id",),
    "puzzletheme": ("item_id",),
    "transferposition": ("id",),
    "player": ("id",),
}

_post = TestClient.post


def _spellings(value: object) -> set[str]:
    text = str(value)
    spellings = {text}
    # SQLite keeps UUID keys as 32 hex digits; the archive writes them with dashes.
    if len(text) == 32:
        try:
            spellings.add(str(UUID(hex=text)))
        except ValueError:
            pass
    return spellings


def _referenced_rows(archive_text: str, player_id: str) -> dict[str, Any]:
    from sqlmodel import Session

    import spot64.persistence.database as database

    rows: dict[str, Any] = {}
    with Session(database.engine) as session:
        connection = session.connection()
        for table, keys in REFERENCED_TABLES.items():
            result = connection.exec_driver_sql(f"SELECT * FROM {table}")  # noqa: S608
            columns = list(result.keys())
            positions = [columns.index(key) for key in keys]
            kept = []
            for row in result.fetchall():
                values = list(row)
                if table == "player" and values[positions[0]] == player_id:
                    continue
                named = set().union(*(_spellings(values[index]) for index in positions))
                if any(json.dumps(spelling) in archive_text for spelling in named):
                    kept.append(values)
            rows[table] = {"columns": columns, "rows": kept}
    return rows


def _capturing_post(self: TestClient, url: str, *args: Any, **kwargs: Any) -> Any:
    response = _post(self, url, *args, **kwargs)
    if url == "/v1/exports" and response.status_code == 200 and not OUTPUT.exists():
        archive = response.json()
        player_id = kwargs["json"]["player_id"]
        headers = {name.lower(): value for name, value in kwargs["headers"].items()}
        scheme, token = headers["authorization"].split(" ", 1)
        assert scheme == "Bearer"
        record = {
            "test": os.environ["PYTEST_CURRENT_TEST"].rsplit(" ", 1)[0],
            "player_id": player_id,
            "access_token": token,
            "referenced_rows": _referenced_rows(json.dumps(archive), player_id),
            "archive": archive,
        }
        OUTPUT.write_text(json.dumps(record), encoding="utf-8")
    return response


def pytest_runtest_setup(item: pytest.Item) -> None:
    # The rest of the test file has nothing more to record.
    if OUTPUT.exists():
        pytest.skip("player archive already captured")


TestClient.post = _capturing_post  # type: ignore[method-assign]
