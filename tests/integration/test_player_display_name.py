from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from spot64.api.models import PlayerCredential


def create_player(client: TestClient, player_id: str) -> dict[str, str]:
    response = client.post("/v1/players", json={"id": player_id, "display_name": "Original"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_owner_can_rename_without_changing_identity(client: TestClient) -> None:
    headers = create_player(client, "owner")
    path = "/v1/players/owner/profile"
    before = client.get(path, headers=headers).json()
    response = client.patch(path, json={"display_name": "  New name  "}, headers=headers)
    expected = {**before, "display_name": "New name"}
    assert response.status_code == 200
    assert response.json() == expected
    assert client.get(path, headers=headers).json() == expected


def test_other_player_and_missing_profile_have_same_not_found_response(client: TestClient) -> None:
    owner = create_player(client, "owner")
    other = create_player(client, "other")
    path = "/v1/players/owner/profile"
    payload = {"display_name": "Not mine"}
    foreign = client.patch(path, json=payload, headers=other)
    missing = client.patch("/v1/players/missing/profile", json=payload, headers=other)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json() == {"detail": "Profile not found"}
    assert client.patch(path, json=payload).status_code == 401
    assert client.get(path, headers=owner).json()["display_name"] == "Original"


def test_rename_requires_live_authorization_on_every_request(
    client: TestClient, db_session: Session
) -> None:
    headers = {**create_player(client, "owner"), "Idempotency-Key": "rename"}
    path = "/v1/players/owner/profile"
    payload = {"display_name": "New name"}
    assert client.patch(path, json=payload, headers=headers).status_code == 200
    credential = db_session.get(PlayerCredential, "owner")
    assert credential is not None
    db_session.delete(credential)
    db_session.commit()
    assert client.patch(path, json=payload, headers=headers).status_code == 401


@pytest.mark.parametrize("name", ["", " \t ", "a" * 129, 123])
def test_invalid_names_rejected_at_creation_and_rename(client: TestClient, name: object) -> None:
    headers = create_player(client, "owner")
    path = "/v1/players/owner/profile"
    assert client.patch(path, json={"display_name": name}, headers=headers).status_code == 422
    assert client.post("/v1/players", json={"id": "new", "display_name": name}).status_code == 422
    assert client.get(path, headers=headers).json()["display_name"] == "Original"


def test_unnamed_player_can_set_and_clear_a_name(client: TestClient) -> None:
    response = client.post("/v1/players", json={"id": "unnamed"})
    assert response.status_code == 200
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    path = "/v1/players/unnamed/profile"
    assert client.get(path, headers=headers).json()["display_name"] is None
    renamed = client.patch(path, json={"display_name": "Named"}, headers=headers)
    assert renamed.status_code == 200
    assert renamed.json()["display_name"] == "Named"
    cleared = client.patch(path, json={"display_name": None}, headers=headers)
    assert cleared.status_code == 200
    assert cleared.json()["display_name"] is None
    assert client.get(path, headers=headers).json() == cleared.json()


def test_registration_retry_requires_the_same_key(client: TestClient) -> None:
    payload = {"id": "nameless", "display_name": None}
    original_key = {"Authorization": "Bearer " + "a" * 64}
    different_key = {"Authorization": "Bearer " + "b" * 64}
    assert client.post("/v1/players", json=payload, headers=original_key).status_code == 200
    assert client.post("/v1/players", json=payload, headers=different_key).status_code == 409
    assert client.post("/v1/players", json=payload).status_code == 409

    replay = client.post("/v1/players", json=payload, headers=original_key)
    assert replay.status_code == 200
    bearer = {"Authorization": f"Bearer {replay.json()['access_token']}"}
    profile = client.get("/v1/players/nameless/profile", headers=bearer)
    assert profile.status_code == 200
    assert profile.json()["display_name"] is None
