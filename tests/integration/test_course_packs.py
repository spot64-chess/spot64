"""Format 2 courses through the API: install, outline, play every answer, prose and saving."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from hashlib import sha256
from pathlib import Path
from typing import Any

import chess
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from spot64.api import lesson_packs as lesson_packs_api
from spot64.api.app import app
from spot64.chess.analysis.models import EngineAnalysis
from spot64.learning.concept_graph import GRAPH_PATH, ConceptGraph, parse_concept_graph
from spot64.lesson_packs import schema

EXAMPLE = Path(__file__).parents[2] / "docs/course-pack-example.json"
QUEEN = "7k/5Q2/6K1/8/8/8/8/8 w - - 0 1"
ROOK = "k7/8/2K5/8/8/8/8/7R w - - 0 1"
# What a strong engine finds in each position of the example course: Qe6 stalemates.
SOUND = {
    QUEEN: ["f7g7", "f7f8"],
    ROOK: ["c6b6", "c6c7"],
    "1k6/8/1K6/8/8/8/8/7R w - - 2 2": ["h1h8"],
    "8/k1K5/8/8/8/8/8/7R w - - 2 2": ["h1a1"],
}
BASE = "/v1/lesson-packs/first-mates-course"


class Adapter:
    async def analyze_position(self, fen: str, **kwargs: Any) -> EngineAnalysis:
        await asyncio.sleep(0)
        sound = SOUND[fen]
        worse = next(m.uci() for m in chess.Board(fen).legal_moves if m.uci() not in sound)
        return EngineAnalysis(
            config=kwargs,
            raw_result=[
                *({"pv": [move], "score_cp": 900} for move in sound),
                {"pv": [worse], "score_cp": -900},
            ],
        )


class Pool:
    @asynccontextmanager
    async def acquire(self) -> AsyncIterator[Adapter]:
        yield Adapter()


class Manager:
    batch_pool = Pool()


@pytest.fixture(autouse=True)
def scripted_engine(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    # After the client's startup, which sets the real engine pool.
    monkeypatch.setattr(app.state, "engine_pool_manager", Manager())


def register(client: TestClient, player: str) -> dict[str, str]:
    response = client.post("/v1/players", json={"id": player, "display_name": player})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def finished(client: TestClient, headers: dict[str, str], base: str = BASE) -> dict[str, Any]:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        result: dict[str, Any] = client.get(base, headers=headers).json()
        if result["state"] not in {"pending", "verifying"}:
            return result
        time.sleep(0.02)
    pytest.fail("Course verification did not finish")


def install(client: TestClient, headers: dict[str, str], raw: bytes) -> dict[str, Any]:
    response = client.post("/v1/lesson-packs", content=raw, headers=headers)
    assert response.status_code == 201, response.text
    return finished(client, headers, f"/v1/lesson-packs/{json.loads(raw)['id']}")


def outline(pack: dict[str, Any]) -> list[tuple[str, list[tuple[str, str, str | None]]]]:
    return [
        (chapter["id"], [(page["kind"], page["id"], page["state"]) for page in chapter["pages"]])
        for chapter in pack["chapters"]
    ]


def check(
    client: TestClient, headers: dict[str, str], lesson: str, body: dict[str, Any]
) -> dict[str, Any]:
    response = client.post(f"{BASE}/lessons/{lesson}/check", json=body, headers=headers)
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def test_a_course_installs_in_file_order_and_saves_back_unchanged(
    client: TestClient, db_session: Session
) -> None:
    owner = register(client, "course-owner")
    raw = EXAMPLE.read_bytes()
    pack = install(client, owner, raw)
    assert (pack["state"], pack["format_version"], pack["file_kept"]) == ("verified", 2, True)
    assert pack["attribution"] == "Spot64 contributors"
    expected = [
        (
            "queen-mates",
            [
                ("prose", "what-mate-is", None),
                ("lesson", "two-queen-mates", "verified"),
                ("lesson", "rejected-stalemate", "rejected"),
            ],
        ),
        ("rook-mates", [("lesson", "king-and-rook", "verified")]),
    ]
    assert outline(pack) == expected
    rejected = pack["chapters"][0]["pages"][2]
    assert (rejected["failing_answer"], rejected["failing_ply"]) == ("qe6", 1)
    assert rejected["reason"] == "The engine does not confirm this move as a good move"

    saved = client.get(f"{BASE}/file", headers=owner)
    assert saved.content == raw and sha256(saved.content).hexdigest() == pack["sha256"]
    assert client.delete(BASE, headers=owner).status_code == 204
    again = install(client, owner, saved.content)
    assert outline(again) == expected
    assert again["sha256"] == pack["sha256"]


def test_any_accepted_answer_plays_and_completion_shows_the_others(
    client: TestClient, db_session: Session
) -> None:
    owner = register(client, "course-player")
    install(client, owner, EXAMPLE.read_bytes())

    mate = check(client, owner, "two-queen-mates", {"move": "f7f8"})
    assert (mate["accepted"], mate["complete"], mate["answer"]) == (True, True, "qf8")
    assert mate["comment"] == "The queen covers the whole back rank."
    assert mate["explanation"].startswith("Qg7 and Qf8 both mate")
    assert [(a["ply"], a["move"], a["san"]) for a in mate["also_accepted"]] == [(1, "f7g7", "Qg7#")]
    assert not check(client, owner, "two-queen-mates", {"move": "f7e6"})["accepted"]

    first = check(client, owner, "king-and-rook", {"move": "c6c7"})
    assert (first["accepted"], first["reply"], first["complete"], first["ply"]) == (
        True,
        "a8a7",
        False,
        2,
    )
    assert first["also_accepted"] == [] and first["explanation"] is None
    final = check(client, owner, "king-and-rook", {"played": ["c6c7", "a8a7"], "move": "h1a1"})
    assert (final["complete"], final["answer"], final["ply"]) == (True, "ra1", 3)
    assert [(a["ply"], a["san"]) for a in final["also_accepted"]] == [(1, "Kb6")]
    hint = check(client, owner, "king-and-rook", {"played": ["c6b6", "a8b8"], "hint": True})
    assert hint["fen"] == "1k6/8/1K6/8/8/8/8/7R w - - 2 2"

    for played in (["c6b6", "a8a7"], ["c6c7", "a8b8"], ["h1h8", "a8a7"]):
        response = client.post(
            f"{BASE}/lessons/king-and-rook/check",
            json={"played": played, "move": "h1a1"},
            headers=owner,
        )
        assert response.status_code == 422, played


def test_a_rejected_lesson_never_opens_and_prose_waits_for_the_check(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = register(client, "course-guard")
    install(client, owner, EXAMPLE.read_bytes())
    assert client.get(f"{BASE}/lessons/rejected-stalemate", headers=owner).status_code == 404
    response = client.post(
        f"{BASE}/lessons/rejected-stalemate/check", json={"move": "f7g7"}, headers=owner
    )
    assert response.status_code == 404
    # A pack without a usable engine is never checked: no lesson and no prose page opens.
    assert client.delete(BASE, headers=owner).status_code == 204
    monkeypatch.setattr(app.state, "engine_pool_manager", None)
    unchecked = install(client, owner, EXAMPLE.read_bytes())
    assert (unchecked["state"], unchecked["chapters"]) == ("unavailable", [])
    assert client.get(f"{BASE}/pages/what-mate-is", headers=owner).status_code == 404
    assert client.get(f"{BASE}/lessons/two-queen-mates", headers=owner).status_code == 404


def test_pages_show_concepts_prerequisites_and_the_licence_that_applies(
    client: TestClient, db_session: Session
) -> None:
    owner = register(client, "course-reader")
    other = register(client, "course-stranger")
    install(client, owner, EXAMPLE.read_bytes())

    prose = client.get(f"{BASE}/pages/what-mate-is", headers=owner)
    assert prose.status_code == 200, prose.text
    page = prose.json()
    assert page["chapter_title"] == "Mate with the queen"
    assert [(b["text"] is not None, b["fen"]) for b in page["blocks"]] == [
        (True, None),
        (False, "7k/6Q1/6K1/8/8/8/8/8 b - - 1 1"),
    ]
    assert [(c["id"], c["name"], c["status"]) for c in page["concepts"]] == [
        ("checkmate", "Checkmate", "active")
    ]
    assert [(c["id"], c["taught_in"]) for c in page["prerequisites"]] == [("check", [])]
    assert page["licence"] == {
        "licence": "CC0-1.0",
        "licence_from": "pack",
        "attribution": "Spot64 contributors",
        "source": "Original composed examples",
    }
    assert client.get(f"{BASE}/pages/what-mate-is", headers=other).status_code == 404
    assert client.get(f"{BASE}/pages/two-queen-mates", headers=owner).status_code == 404

    lesson = client.get(f"{BASE}/lessons/king-and-rook", headers=owner).json()
    assert lesson["chapter_title"] == "Mate with the rook"
    assert lesson["licence"] == {
        "licence": "CC-BY-4.0",
        "licence_from": "chapter",
        "attribution": "Spot64 contributors, rook chapter",
        "source": "Original composed examples",
    }
    (prerequisite,) = lesson["prerequisites"]
    assert prerequisite["id"] == "checkmate"
    assert [link["id"] for link in prerequisite["taught_in"]] == [
        "what-mate-is",
        "two-queen-mates",
    ]
    # The saved file keeps exactly what the author wrote: nothing inherited is written in.
    saved = json.loads(client.get(f"{BASE}/file", headers=owner).content)
    assert "licence" not in saved["chapters"][1]["pages"][0]


def graph_with_old_concepts() -> ConceptGraph:
    data: dict[str, Any] = json.loads(GRAPH_PATH.read_text(encoding="utf-8"))
    area = data["concepts"][0]["area"]
    version = data["version"]
    data["concepts"] += [
        {
            "id": "old_idea",
            "name": "Old idea",
            "definition": "A retired test idea.",
            "area": area,
            "since": version,
            "retirement": {
                "in_version": version,
                "reason": "Test.",
                "replacement": "renamed",
                "replaced_by": ["fork"],
            },
        },
        {
            "id": "faded_idea",
            "name": "Faded idea",
            "definition": "A deprecated test idea.",
            "area": area,
            "since": version,
            "deprecation": {"in_version": version, "reason": "Test.", "prefer": ["pin"]},
        },
    ]
    return parse_concept_graph(json.dumps(data))


def test_retired_and_deprecated_concepts_show_as_written_with_their_pointer(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    graph = graph_with_old_concepts()
    monkeypatch.setattr(schema, "load_concept_graph", lambda: graph)
    monkeypatch.setattr(lesson_packs_api, "load_concept_graph", lambda: graph)
    owner = register(client, "course-old-concepts")
    value = json.loads(EXAMPLE.read_bytes())
    value["id"] = "old-concepts"
    value["chapters"][0]["pages"][1]["concepts"] = ["old_idea", "faded_idea"]
    install(client, owner, json.dumps(value).encode())
    lesson = client.get(
        "/v1/lesson-packs/old-concepts/lessons/two-queen-mates", headers=owner
    ).json()
    assert lesson["concepts"] == [
        {
            "id": "old_idea",
            "name": "Old idea",
            "status": "retired",
            "replaced_by": [{"id": "fork", "name": graph.concept("fork").name}],
            "prefer": [],
        },
        {
            "id": "faded_idea",
            "name": "Faded idea",
            "status": "deprecated",
            "replaced_by": [],
            "prefer": [{"id": "pin", "name": graph.concept("pin").name}],
        },
    ]


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        ({"signature": "c0ffee"}, "signature"),
        ({"format_version": 4}, "format version 4"),
        ({"licence": "Public domain"}, "SPDX"),
    ],
)
def test_a_refused_course_changes_nothing(
    client: TestClient, db_session: Session, change: dict[str, Any], detail: str
) -> None:
    owner = register(client, "course-refused")
    value = {**json.loads(EXAMPLE.read_bytes()), **change}
    response = client.post("/v1/lesson-packs", content=json.dumps(value), headers=owner)
    assert response.status_code == 422
    assert detail in response.json()["detail"]
    assert client.get("/v1/lesson-packs", headers=owner).json() == []
