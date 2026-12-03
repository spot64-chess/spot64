"""Every datetime the API returns carries its offset, so a browser shows the player's own day."""

from __future__ import annotations

import re
from typing import Any

from fastapi.testclient import TestClient

from spot64.api.app import app

TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")
OFFSET = re.compile(r"(?:Z|[+-]\d{2}:\d{2})$")


def register(client: TestClient, player_id: str) -> dict[str, str]:
    response = client.post("/v1/players", json={"id": player_id, "display_name": player_id})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def timestamps(value: Any, path: str = "") -> list[tuple[str, str]]:
    """Every ISO timestamp string in a response, with its JSON path."""
    if isinstance(value, dict):
        return [found for key, item in value.items() for found in timestamps(item, f"{path}.{key}")]
    if isinstance(value, list):
        return [found for i, item in enumerate(value) for found in timestamps(item, f"{path}[{i}]")]
    if isinstance(value, str) and TIMESTAMP.match(value):
        return [(path, value)]
    return []


def datetime_fields() -> set[str]:
    """`Schema.field` for every date-time property in the OpenAPI response schemas."""
    schemas = app.openapi()["components"]["schemas"]
    found: set[str] = set()
    for name, schema in schemas.items():
        for field, spec in schema.get("properties", {}).items():
            options = [spec, *spec.get("anyOf", [])]
            if any(option.get("format") == "date-time" for option in options):
                found.add(f"{name}.{field}")
    return found


def test_openapi_lists_the_api_datetime_fields() -> None:
    fields = datetime_fields()
    names = {field.split(".", 1)[1] for field in fields}
    assert {"linked_at", "created_at", "skipped_at"} <= names, sorted(fields)


def test_every_returned_datetime_carries_its_offset(client: TestClient) -> None:
    student = register(client, "offset-student")
    coach = register(client, "offset-coach")
    linked = client.post("/v1/coaches/offset-coach/students/offset-student", headers=student)
    assert linked.status_code == 201, linked.text
    skipped = client.post(
        "/v1/players/offset-student/onboarding", headers=student, json={"action": "skip"}
    )
    assert skipped.status_code == 200, skipped.text
    game = client.post(
        "/v1/games",
        headers=student,
        json={"owner_color": "white", "pgn": "1. e4 e5 2. Nf3 *", "player_id": "offset-student"},
    )
    assert game.status_code == 200, game.text
    game_id = game.json()["id"]

    responses = {
        "link": linked,
        "onboarding": skipped,
        "game": game,
        "shared coaches": client.get("/v1/players/offset-student/coaches", headers=student),
        "games": client.get("/v1/games", headers=student, params={"player_id": "offset-student"}),
        "player games": client.get("/v1/players/offset-student/games", headers=student),
        "one game": client.get(f"/v1/games/{game_id}", headers=student),
        "coach dashboard": client.get("/v1/coaches/offset-coach/dashboard", headers=coach),
        "coach student": client.get(
            "/v1/coaches/offset-coach/students/offset-student", headers=coach
        ),
        "export": client.post("/v1/exports", json={"player_id": "offset-student"}, headers=student),
    }
    seen: dict[str, str] = {}
    for name, response in responses.items():
        assert response.status_code in {200, 201}, f"{name}: {response.text}"
        for path, value in timestamps(response.json()):
            seen[f"{name}{path}"] = value
    names = {path.rsplit(".", 1)[-1] for path in seen}
    # The responses reach the fields this issue is about, not only incidental timestamps.
    assert {"linked_at", "skipped_at", "created_at"} <= names, sorted(seen)
    assert {path: value for path, value in seen.items() if not OFFSET.search(value)} == {}
