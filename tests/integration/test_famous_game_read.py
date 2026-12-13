from __future__ import annotations

from fastapi.testclient import TestClient

from spot64.content.famous_games.curated import FAMOUS_GAMES


def test_famous_game_payload_is_the_stored_payload(client: TestClient) -> None:
    # The typed response model must send the stored payload unchanged, assets included.
    listed = client.get("/v1/content/famous-games")
    assert listed.status_code == 200, listed.text
    stored = {game.id: game.to_content_item().payload for game in FAMOUS_GAMES}
    assert {game["id"]: game["payload"] for game in listed.json()} == stored

    game_id = FAMOUS_GAMES[0].id
    single = client.get(f"/v1/content/famous-games/{game_id}")
    assert single.status_code == 200, single.text
    assert single.json()["payload"] == stored[game_id]
