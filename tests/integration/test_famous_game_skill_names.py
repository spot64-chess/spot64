from __future__ import annotations

from fastapi.testclient import TestClient

from spot64.content.famous_games.curated import FAMOUS_GAME_SKILL_NAMES, FAMOUS_GAMES
from spot64.learning.diagnosis.taxonomy.seeds import SEED_CODES


def test_every_famous_game_skill_has_a_name() -> None:
    unnamed = {
        code
        for game in FAMOUS_GAMES
        for code in game.skill_mapping
        if code not in SEED_CODES and code not in FAMOUS_GAME_SKILL_NAMES
    }
    assert unnamed == set()


def test_profile_names_the_skills_a_famous_game_answer_updates(client: TestClient) -> None:
    registered = client.post("/v1/players", json={"id": "famous-names"})
    assert registered.status_code == 200, registered.text
    headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
    answered = client.post(
        "/v1/content/famous-games/morphy-opera-1858/attempts",
        headers=headers,
        json={
            "player_id": "famous-names",
            "decision_id": "opera-open-lines",
            "hint_assisted": False,
            "response_payload": {"move": "Nxb5"},
        },
    )
    assert answered.status_code == 200, answered.text

    progress = client.get("/v1/players/famous-names/progress", headers=headers)
    assert progress.status_code == 200, progress.text
    names = {skill["concept"]: skill["name"] for skill in progress.json()["skills"]}
    assert names["tactics.sacrifice"] == "Sacrifices"
    assert names["tactics.development"] == "Development"
