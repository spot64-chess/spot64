"""Format 3 courses through the API: install, check, open a unit's pages and save the file."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from hashlib import sha256
from typing import Any

import chess
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from spot64.api.app import app
from spot64.chess.analysis.models import EngineAnalysis
from spot64.lesson_packs.models import LessonPack
from tests.integration.test_course_packs import install, register
from tests.unit.test_unit_packs import course, raw

EXAMPLE = "4k3/8/8/8/8/8/8/R3K3 w - - 0 1"
BASE = "/v1/lesson-packs/units"


class Adapter:
    async def analyze_position(self, fen: str, **kwargs: Any) -> EngineAnalysis:
        await asyncio.sleep(0)
        sound = "a1a8" if fen == EXAMPLE else "e1e2"
        worse = next(m.uci() for m in chess.Board(fen).legal_moves if m.uci() != sound)
        return EngineAnalysis(
            config=kwargs,
            raw_result=[{"pv": [sound], "score_cp": 900}, {"pv": [worse], "score_cp": -900}],
        )


class Pool:
    @asynccontextmanager
    async def acquire(self) -> AsyncIterator[Adapter]:
        yield Adapter()


class Manager:
    batch_pool = Pool()


@pytest.fixture(autouse=True)
def scripted_engine(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app.state, "engine_pool_manager", Manager())


def test_a_unit_course_installs_checks_and_opens_its_pages(client: TestClient) -> None:
    owner = register(client, "unit-owner")
    file = raw(course())
    pack = install(client, owner, file)
    assert pack["state"] == "verified"
    assert pack["format_version"] == 3
    states = {
        page["id"]: page["state"] for chapter in pack["chapters"] for page in chapter["pages"]
    }
    assert states["check-intro"] is None
    assert states["check-example"] == "verified"

    intro = client.get(f"{BASE}/pages/check-intro", headers=owner)
    assert intro.status_code == 200, intro.text
    assert intro.json()["blocks"] == [{"text": "Read this first.", "fen": None, "caption": None}]

    lesson = client.get(f"{BASE}/lessons/check-example", headers=owner)
    assert lesson.status_code == 200, lesson.text
    assert [concept["id"] for concept in lesson.json()["concepts"]] == []
    played = client.post(
        f"{BASE}/lessons/check-example/check", json={"move": "a1a8"}, headers=owner
    )
    assert played.status_code == 200, played.text
    assert played.json()["accepted"] is True
    assert played.json()["complete"] is True

    saved = client.get(f"{BASE}/file", headers=owner)
    assert saved.content == file
    assert sha256(saved.content).hexdigest() == pack["sha256"]


def test_a_checkpoint_explanation_the_board_contradicts_is_listed_by_number(
    client: TestClient,
) -> None:
    owner = register(client, "unit-explainer")
    value = course()
    value["chapters"][0]["pages"][3]["explanation"] = "The queen on e1 steps up."
    pack = install(client, owner, raw(value))
    # The rejected position is counted with its number and reason, never its board.
    assert pack["chapters"][0]["checkpoint"] == {
        "positions": 3,
        "confirmed": 2,
        "rejected": [
            {
                "id": "check-c1",
                "number": 2,
                "reason": "The explanation puts a queen on e1, but no position it describes "
                "has one there",
            }
        ],
    }


def test_a_pack_with_a_move_that_goes_nowhere_is_refused_naming_the_answer(
    client: TestClient,
) -> None:
    owner = register(client, "unit-nowhere")
    value = course()
    value["chapters"][0]["pages"][2]["answers"] = [{"id": "up", "move": "e1e1"}]
    response = client.post("/v1/lesson-packs", content=raw(value), headers=owner)
    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert "chapters.0.pages.2.lesson.answers.0.move" in detail
    assert "e1e1 is not a move: it starts and ends on the same square" in detail
    assert client.get("/v1/lesson-packs", headers=owner).json() == []


def test_a_kept_pack_added_before_the_rule_still_lists(
    client: TestClient, db_session: Session
) -> None:
    owner = register(client, "unit-kept")
    added = install(client, owner, raw(course()))
    # The file as a Spot64 without the rule kept it: its check failed on e1e1.
    value = course()
    value["chapters"][0]["pages"][2]["answers"] = [{"id": "up", "move": "e1e1"}]
    old = raw(value)
    pack = db_session.exec(select(LessonPack).where(LessonPack.pack_id == "units")).one()
    pack.original, pack.sha256, pack.state = old, sha256(old).hexdigest(), "failed"
    db_session.commit()
    listed = client.get("/v1/lesson-packs", headers=owner)
    assert listed.status_code == 200, listed.text
    assert [(p["id"], p["state"]) for p in listed.json()] == [(added["id"], "failed")]
    opened = client.get(f"/v1/lesson-packs/{added['id']}", headers=owner)
    assert opened.status_code == 200, opened.text
    assert opened.json()["chapters"][0]["checkpoint"]["positions"] == 3


def test_checkpoint_positions_are_checked_but_never_listed_or_opened(client: TestClient) -> None:
    owner = register(client, "unit-hider")
    value = course()
    # The second unit's example builds on what the first unit's checkpoint positions test.
    value["chapters"][1]["pages"][1]["prerequisites"] = ["check"]
    pack = install(client, owner, raw(value))
    assert pack["state"] == "verified"
    assert [
        (chapter["id"], [page["id"] for page in chapter["pages"]]) for chapter in pack["chapters"]
    ] == [
        ("check", ["check-intro", "check-example"]),
        ("checkmate", ["checkmate-intro", "checkmate-example"]),
    ]
    # Their check results are counted, without their boards or titles.
    assert [chapter["checkpoint"] for chapter in pack["chapters"]] == [
        {"positions": 3, "confirmed": 3, "rejected": []},
        {"positions": 3, "confirmed": 3, "rejected": []},
    ]
    for page in ("check-c0", "checkmate-r0"):
        opened = client.get(f"{BASE}/lessons/{page}", headers=owner)
        assert opened.status_code == 404, opened.text
        played = client.post(f"{BASE}/lessons/{page}/check", json={"move": "e1e2"}, headers=owner)
        assert played.status_code == 404, played.text
        assert client.get(f"{BASE}/pages/{page}", headers=owner).status_code == 404
    example = client.get(f"{BASE}/lessons/checkmate-example", headers=owner).json()
    # Only checkpoint positions name 'check' in this pack, so no page is offered for it.
    assert [(p["id"], p["taught_in"]) for p in example["prerequisites"]] == [("check", [])]
