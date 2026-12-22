"""The foundations path through the API: built-in install, checkpoints, retries and updates."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import chess
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from spot64.api import foundations
from spot64.api.app import app
from spot64.api.reports import DiagnosisPatternRead, PlayerPatterns, SkillMoveRead
from spot64.chess.analysis.models import EngineAnalysis
from spot64.learning import curriculum
from spot64.learning.curriculum_models import CheckpointAttempt, CheckpointPosition
from spot64.lesson_packs.models import LessonPack, PackLesson
from spot64.providers.engine import EngineCapabilityError
from tests.integration.test_course_packs import register
from tests.integration.test_reports_from_real_data import create_report_game, create_report_lesson
from tests.unit.test_unit_packs import pawn_fen, unit

EXAMPLE = "4k3/8/8/8/8/8/8/R3K3 w - - 0 1"
BASE = "/v1/foundations"


class Adapter:
    """Ke2 is the one good move in every test position; ``also_good`` adds more later."""

    def __init__(self) -> None:
        self.also_good: set[str] = set()
        self.unconfirmed: set[str] = set()

    async def analyze_position(self, fen: str, **kwargs: Any) -> EngineAnalysis:
        await asyncio.sleep(0)
        board = chess.Board(fen)
        if fen == EXAMPLE:
            good = ["a1a8"]
        elif fen in self.unconfirmed:
            good = ["e1d2"]
        else:
            good = [m.uci() for m in board.legal_moves if m.uci() in {"e1e2", *self.also_good}]
            if not good:
                # A position after the player's move: the engine replies with any legal move.
                good = [next(iter(board.legal_moves)).uci()]
        worse = [m.uci() for m in board.legal_moves if m.uci() not in good]
        lines = [*({"pv": [m], "score_cp": 50} for m in good)]
        lines += [{"pv": [m], "score_cp": -900} for m in worse]
        return EngineAnalysis(config=kwargs, raw_result=lines[: kwargs["multipv"]])


class Pool:
    def __init__(self, adapter: Adapter) -> None:
        self.adapter = adapter

    @asynccontextmanager
    async def acquire(self) -> AsyncIterator[Adapter]:
        yield self.adapter


class Manager:
    def __init__(self) -> None:
        self.adapter = Adapter()
        self.batch_pool = Pool(self.adapter)
        self.interactive_pool = Pool(self.adapter)


def path(**changes: Any) -> dict[str, Any]:
    value: dict[str, Any] = {
        "format": "spot64-lesson-pack",
        "format_version": 3,
        "id": "spot64-foundations",
        "title": "Foundations",
        "author": "Spot64 contributors",
        "version": "1.0.0",
        "licence": "CC0-1.0",
        "attribution": "Spot64 contributors",
        "chapters": [
            unit(
                "check",
                ["check"],
                ["a2", "b2", "c2", "d2", "f2", "g2"],
                checkpoint={"positions": 3, "review": 0, "pass": 2, "attempts": 2},
            ),
            unit(
                "checkmate",
                ["checkmate"],
                ["h2", "a3"],
                review=["b3"],
                review_concepts=["check"],
                checkpoint={"positions": 3, "review": 1, "pass": 2, "attempts": 1},
            ),
        ],
    }
    value["chapters"][1]["prerequisites"] = ["check"]
    value.update(changes)
    return value


@pytest.fixture
def manager(client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Manager:
    scripted = Manager()
    monkeypatch.setattr(app.state, "engine_pool_manager", scripted)
    install_path(monkeypatch, tmp_path, path())
    return scripted


def install_path(monkeypatch: pytest.MonkeyPatch, folder: Path, value: dict[str, Any]) -> None:
    file = folder / f"path-{value['version']}.json"
    file.write_text(json.dumps(value))
    monkeypatch.setattr(curriculum, "PATH_FILE", file)


def opened(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    """Open the path as the screen does, then read it until its check has finished."""
    response = client.post(BASE, headers=headers)
    assert response.status_code == 200, response.text
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        response = client.get(BASE, headers=headers)
        assert response.status_code == 200, response.text
        result: dict[str, Any] = response.json()
        if result["state"] not in {"pending", "verifying"}:
            return result
        time.sleep(0.02)
    pytest.fail("The path's check did not finish")


def units(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {entry["id"]: entry for entry in result["units"]}


def start(client: TestClient, headers: dict[str, str], unit_id: str) -> dict[str, Any]:
    response = client.post(f"{BASE}/units/{unit_id}/attempts", headers=headers)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


def answer(
    client: TestClient, headers: dict[str, str], attempt: dict[str, Any], move: str
) -> dict[str, Any]:
    response = client.post(
        f"{BASE}/attempts/{attempt['id']}/answers",
        json={"position": attempt["current"]["position"], "move": move},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def later(monkeypatch: pytest.MonkeyPatch, hours: float) -> None:
    moved = datetime.now(UTC) + timedelta(hours=hours)
    monkeypatch.setattr(foundations, "_now", lambda: moved)


def test_opening_the_path_installs_it_as_a_built_in_pack(
    client: TestClient, manager: Manager
) -> None:
    owner = register(client, "path-owner")
    result = opened(client, owner)
    assert result["state"] == "verified"
    assert result["version"] == "1.0.0"
    check = units(result)["check"]
    assert check["state"] == "ready"
    assert [page["id"] for page in check["pages"]] == ["check-intro", "check-example"]
    assert check["checkpoint"] == {"positions": 3, "review": 0, "pass_mark": 2, "attempts": 2}
    builds_on = units(result)["checkmate"]["builds_on"]
    assert [(b["concept"]["id"], b["unit_id"], b["passed"]) for b in builds_on] == [
        ("check", "check", False)
    ]
    # Not one of the player's added packs: not listed, not counted, not removable.
    assert client.get("/v1/lesson-packs", headers=owner).json() == []
    assert client.delete("/v1/lesson-packs/spot64-foundations", headers=owner).status_code == 409
    pack = client.get("/v1/lesson-packs/spot64-foundations", headers=owner).json()
    assert pack["builtin"] is True
    page = client.get("/v1/lesson-packs/spot64-foundations/pages/check-intro", headers=owner)
    assert page.status_code == 200 and page.json()["builtin"] is True
    saved = client.get("/v1/lesson-packs/spot64-foundations/file", headers=owner)
    assert saved.content == curriculum.PATH_FILE.read_bytes()
    # Opening it again changes nothing.
    assert opened(client, owner)["sha256"] == result["sha256"]


def test_a_pack_file_with_the_paths_id_cannot_be_added(
    client: TestClient, manager: Manager
) -> None:
    owner = register(client, "path-copier")
    opened(client, owner)
    saved = client.get("/v1/lesson-packs/spot64-foundations/file", headers=owner).content
    added = client.post("/v1/lesson-packs", content=saved, headers=owner)
    assert added.status_code == 409
    assert "belongs to Spot64's foundations path" in added.json()["detail"]


def test_a_checkpoint_counts_checked_answers_and_passes_at_the_mark(
    client: TestClient, manager: Manager, db_session: Session
) -> None:
    owner = register(client, "path-taker")
    opened(client, owner)
    attempt = start(client, owner, "check")
    assert attempt["state"] == "open"
    assert attempt["current"]["position"] == 0
    assert attempt["current"]["page_id"] == "check-c0"
    assert attempt["current"]["move"] is None
    assert attempt["current"]["accepted"] == [] and attempt["current"]["explanation"] is None

    first = answer(client, owner, attempt, "e1e2")
    assert first["feedback"] == "Correct."
    assert first["result"]["verdict"] == "accepted" and first["result"]["correct"] is True
    assert first["reply"] is None

    second = answer(client, owner, first["attempt"], "e1d2")
    assert second["result"]["verdict"] == "not_accepted"
    assert second["result"]["accepted"] == [{"move": "e1e2", "san": "Ke2"}]
    assert second["result"]["explanation"] == "The king steps up."
    assert second["reply"] is not None

    third = answer(client, owner, second["attempt"], "e1e2")
    finished = third["attempt"]
    assert finished["state"] == "passed"
    assert finished["correct"] == 2 and finished["current"] is None
    assert [p["page_id"] for p in finished["answered"]] == ["check-c0", "check-c1", "check-c2"]
    check = units(opened(client, owner))["check"]
    assert check["state"] == "passed" and check["passed_version"] == "1.0.0"
    assert client.post(f"{BASE}/units/check/attempts", headers=owner).status_code == 409
    builds_on = units(opened(client, owner))["checkmate"]["builds_on"]
    assert builds_on[0]["passed"] is True
    # Every step was stored as it happened.
    rows = db_session.exec(select(CheckpointPosition).order_by(CheckpointPosition.position)).all()
    assert [(row.move, row.verdict) for row in rows] == [
        ("e1e2", "accepted"),
        ("e1d2", "not_accepted"),
        ("e1e2", "accepted"),
    ]


def test_a_failed_checkpoint_waits_then_retries_on_positions_never_shown(
    client: TestClient, manager: Manager, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = register(client, "path-retrier")
    opened(client, owner)
    attempt = start(client, owner, "check")
    for move in ("e1d2", "e1d2", "e1e2"):
        attempt = answer(client, owner, attempt, move)["attempt"]
    assert attempt["state"] == "failed"
    assert attempt["correct"] == 1
    assert [link["kind"] for link in attempt["practice"]][:2] == ["introduction", "example"]
    retry_from = datetime.fromisoformat(attempt["retry_from"])
    assert retry_from - datetime.fromisoformat(attempt["finished_at"]) == timedelta(hours=24)

    check = units(opened(client, owner))["check"]
    assert check["state"] == "waiting"
    refused = client.post(f"{BASE}/units/check/attempts", headers=owner)
    assert refused.status_code == 409

    later(monkeypatch, 25)
    assert units(opened(client, owner))["check"]["state"] == "ready"
    second = start(client, owner, "check")
    assert second["current"]["page_id"] == "check-c3"
    # Kf1 is legal in every test position; only Ke2 is good.
    for move in ("e1f1", "e1f1", "e1f1"):
        second = answer(client, owner, second, move)["attempt"]
    assert [p["page_id"] for p in second["answered"]] == ["check-c3", "check-c4", "check-c5"]

    later(monkeypatch, 50)
    check = units(opened(client, owner))["check"]
    # Every position was shown once: nothing repeats.
    assert check["state"] == "used_up"
    assert "shown every position" in check["reason"]
    assert client.post(f"{BASE}/units/check/attempts", headers=owner).status_code == 409


def test_review_positions_are_spread_through_an_attempt(
    client: TestClient, manager: Manager
) -> None:
    owner = register(client, "path-reviewer")
    opened(client, owner)
    attempt = start(client, owner, "checkmate")
    order = [attempt["current"]["page_id"]]
    reviews = [attempt["current"]["review"]]
    for _ in range(2):
        attempt = answer(client, owner, attempt, "e1e2")["attempt"]
        if attempt["current"] is not None:
            order.append(attempt["current"]["page_id"])
            reviews.append(attempt["current"]["review"])
    assert order == ["checkmate-c0", "checkmate-r0", "checkmate-c1"]
    assert reviews == [False, True, False]


def test_a_move_the_engine_rates_as_good_counts_as_correct(
    client: TestClient, manager: Manager
) -> None:
    owner = register(client, "path-alternative")
    opened(client, owner)
    attempt = start(client, owner, "check")
    # On this computer the engine now also rates Kd2 as good.
    manager.adapter.also_good = {"e1d2"}
    result = answer(client, owner, attempt, "e1d2")
    assert result["result"]["verdict"] == "sound"
    assert result["result"]["correct"] is True
    assert result["reply"] is None
    assert "counts as correct" in result["feedback"]


def test_a_move_no_board_can_read_is_refused_and_the_position_stays_open(
    client: TestClient, manager: Manager
) -> None:
    owner = register(client, "path-nowhere")
    opened(client, owner)
    attempt = start(client, owner, "check")
    refused = client.post(
        f"{BASE}/attempts/{attempt['id']}/answers",
        json={"position": 0, "move": "e1e1"},
        headers=owner,
    )
    assert refused.status_code == 422, refused.text
    assert "e1e1 is not a move: it starts and ends on the same square" in refused.text
    # Nothing was saved: the same position can still be answered.
    assert answer(client, owner, attempt, "e1e2")["result"]["verdict"] == "accepted"


def test_without_an_engine_the_first_move_still_decides(
    client: TestClient, manager: Manager, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = register(client, "path-no-engine")
    opened(client, owner)
    attempt = start(client, owner, "check")
    monkeypatch.setattr(app.state, "engine_pool_manager", None)
    result = answer(client, owner, attempt, "e1d2")
    assert result["result"]["verdict"] == "not_accepted"
    assert result["reply"] is None
    assert result["feedback"] == "Not this time. The answer is below."
    # The move was saved: the position cannot be answered again.
    again = client.post(
        f"{BASE}/attempts/{attempt['id']}/answers",
        json={"position": 0, "move": "e1e2"},
        headers=owner,
    )
    assert again.status_code == 409
    current = client.get(f"{BASE}/attempts/{attempt['id']}", headers=owner).json()
    assert [p["move"]["move"] for p in current["answered"]] == ["e1d2"]
    assert current["current"]["position"] == 1
    # A checked answer needs no engine.
    assert answer(client, owner, current, "e1e2")["result"]["verdict"] == "accepted"


def test_an_engine_that_cannot_search_like_the_check_leaves_the_move_not_accepted(
    client: TestClient, manager: Manager, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = register(client, "path-one-line")
    opened(client, owner)
    attempt = start(client, owner, "check")

    async def one_line(fen: str, **kwargs: Any) -> EngineAnalysis:
        raise EngineCapabilityError("The engine gives at most 1 analysis line")

    monkeypatch.setattr(manager.adapter, "analyze_position", one_line)
    result = answer(client, owner, attempt, "e1d2")
    assert (result["result"]["verdict"], result["reply"]) == ("not_accepted", None)
    assert result["attempt"]["current"]["position"] == 1


def test_a_last_move_the_engine_rates_as_good_decides_the_attempt(
    client: TestClient, manager: Manager
) -> None:
    owner = register(client, "path-late-sound")
    opened(client, owner)
    attempt = start(client, owner, "check")
    attempt = answer(client, owner, attempt, "e1e2")["attempt"]
    attempt = answer(client, owner, attempt, "e1f1")["attempt"]
    manager.adapter.also_good = {"e1d2"}
    last = answer(client, owner, attempt, "e1d2")
    assert last["result"]["verdict"] == "sound"
    assert (last["attempt"]["state"], last["attempt"]["correct"]) == ("passed", 2)
    assert last["attempt"]["retry_from"] is None
    stored = client.get(f"{BASE}/attempts/{attempt['id']}", headers=owner).json()
    assert (stored["state"], stored["correct"]) == ("passed", 2)


def test_reading_the_path_starts_no_check(client: TestClient, manager: Manager) -> None:
    owner = register(client, "path-reader")
    unopened = client.get(BASE, headers=owner)
    assert unopened.status_code == 404
    assert unopened.json()["detail"] == "Open the foundations path first."
    assert client.post(f"{BASE}/units/check/attempts", headers=owner).status_code == 409
    assert client.get("/v1/lesson-packs/spot64-foundations", headers=owner).status_code == 404
    assert opened(client, owner)["state"] == "verified"


def test_opening_again_checks_a_path_whose_check_was_interrupted(
    client: TestClient, manager: Manager, db_session: Session
) -> None:
    owner = register(client, "path-interrupted")
    opened(client, owner)
    pack = db_session.exec(
        select(LessonPack).where(LessonPack.pack_id == "spot64-foundations")
    ).one()
    pack.state, pack.reason = (
        "failed",
        "Verification interrupted by restart. Retry to verify this pack.",
    )
    db_session.add(pack)
    db_session.commit()
    # The requests share this session: kept here, the row would hide what the check writes.
    db_session.expunge(pack)
    assert client.get(BASE, headers=owner).json()["state"] == "failed"
    result = opened(client, owner)
    assert result["state"] == "verified"
    assert units(result)["check"]["state"] == "ready"


def test_answers_are_checked_against_the_current_position(
    client: TestClient, manager: Manager
) -> None:
    owner = register(client, "path-strict")
    other = register(client, "path-stranger")
    opened(client, owner)
    attempt = start(client, owner, "check")
    url = f"{BASE}/attempts/{attempt['id']}/answers"
    assert client.post(url, json={"position": 0, "move": "a2a5"}, headers=owner).status_code == 422
    assert client.post(url, json={"position": 1, "move": "e1e2"}, headers=owner).status_code == 409
    assert client.post(url, json={"position": 0, "move": "e1e2"}, headers=other).status_code == 404
    assert client.get(f"{BASE}/attempts/{attempt['id']}", headers=other).status_code == 404
    answer(client, owner, attempt, "e1e2")
    # Sending the same answer twice records it once.
    assert client.post(url, json={"position": 0, "move": "e1e2"}, headers=owner).status_code == 409


def test_a_path_update_interrupts_an_open_attempt_and_keeps_its_positions_seen(
    client: TestClient, manager: Manager, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    owner = register(client, "path-updater")
    opened(client, owner)
    attempt = start(client, owner, "check")
    attempt = answer(client, owner, attempt, "e1e2")["attempt"]
    install_path(monkeypatch, tmp_path, path(version="1.1.0"))
    result = opened(client, owner)
    assert result["version"] == "1.1.0"
    stale = client.post(
        f"{BASE}/attempts/{attempt['id']}/answers",
        json={"position": 1, "move": "e1e2"},
        headers=owner,
    )
    assert stale.status_code == 409
    assert "updated" in stale.json()["detail"]
    assert client.get(f"{BASE}/attempts/{attempt['id']}", headers=owner).json()["state"] == (
        "interrupted"
    )
    # No wait after an interruption, and the two positions it showed stay seen.
    check = units(result)["check"]
    assert check["state"] == "ready"
    again = start(client, owner, "check")
    assert again["current"]["page_id"] == "check-c2"


def stored(db_session: Session, attempt: dict[str, Any], position: int) -> CheckpointPosition:
    return db_session.exec(
        select(CheckpointPosition).where(
            CheckpointPosition.attempt_id == attempt["id"],
            CheckpointPosition.position == position,
        )
    ).one()


def test_an_answer_stored_in_another_position_than_its_page_reads_on_its_own_board(
    client: TestClient, manager: Manager, db_session: Session
) -> None:
    owner = register(client, "path-importer")
    opened(client, owner)
    attempt = start(client, owner, "check")
    answer(client, owner, attempt, "e1e2")
    # An imported archive can store a position other than its page's, with a move legal there.
    row = stored(db_session, attempt, 0)
    row.position_key, row.move = EXAMPLE.removesuffix(" 0 1"), "a1a8"
    db_session.add(row)
    db_session.commit()

    response = client.get(f"{BASE}/attempts/{attempt['id']}", headers=owner)
    assert response.status_code == 200, response.text
    first = response.json()["answered"][0]
    assert first["fen"] == EXAMPLE and first["title"] == "check-c0"
    assert first["move"] == {"move": "a1a8", "san": "Ra8+"}
    assert first["accepted"] == [] and first["explanation"] is None


@pytest.mark.parametrize(
    "change",
    [{"position_key": EXAMPLE.removesuffix(" 0 1")}, {"page_id": "check-missing"}],
    ids=["another position", "missing page"],
)
def test_an_open_attempt_whose_position_is_not_in_the_path_ends_as_interrupted(
    client: TestClient, manager: Manager, db_session: Session, change: dict[str, str]
) -> None:
    owner = register(client, "path-importer")
    opened(client, owner)
    attempt = start(client, owner, "check")
    row = stored(db_session, attempt, 0)
    for field, value in change.items():
        setattr(row, field, value)
    db_session.add(row)
    db_session.commit()

    response = client.post(
        f"{BASE}/attempts/{attempt['id']}/answers",
        json={"position": 0, "move": "e1e2"},
        headers=owner,
    )
    assert response.status_code == 409
    assert "not in the installed path" in response.json()["detail"]
    assert client.get(f"{BASE}/attempts/{attempt['id']}", headers=owner).json()["state"] == (
        "interrupted"
    )
    assert start(client, owner, "check")["state"] == "open"


def test_a_unit_with_too_few_confirmed_positions_cannot_start(
    client: TestClient, manager: Manager
) -> None:
    manager.adapter.unconfirmed = {pawn_fen("h2")}
    owner = register(client, "path-unconfirmed")
    checkmate = units(opened(client, owner))["checkmate"]
    assert checkmate["state"] == "unavailable"
    assert checkmate["reason"].startswith("1 of this unit's positions were not confirmed")
    assert client.post(f"{BASE}/units/checkmate/attempts", headers=owner).status_code == 409
    assert client.post(f"{BASE}/units/nothing/attempts", headers=owner).status_code == 404


def test_theme_practice_names_only_linked_themes_the_catalogue_holds(
    client: TestClient, manager: Manager
) -> None:
    owner = register(client, "path-practice")
    practice = units(opened(client, owner))["checkmate"]["practice"]
    themes = [link for link in practice if link["kind"] == "theme"]
    # The concept graph links mate themes to checkmate; no catalogue is imported here.
    assert themes and all(link["available"] is False for link in themes)
    assert "mateIn1" in {link["theme"] for link in themes}


def test_the_records_hold_the_attempts_numbers_and_pack_version(
    client: TestClient, manager: Manager, db_session: Session
) -> None:
    owner = register(client, "path-records")
    opened(client, owner)
    start(client, owner, "checkmate")
    attempt = db_session.exec(select(CheckpointAttempt)).one()
    assert (attempt.pack_id, attempt.pack_version, attempt.unit_id) == (
        "spot64-foundations",
        "1.0.0",
        "checkmate",
    )
    assert (attempt.positions, attempt.review, attempt.pass_mark) == (3, 1, 2)
    rows = db_session.exec(select(CheckpointPosition).order_by(CheckpointPosition.position)).all()
    assert [row.served_at is not None for row in rows] == [True, False, False]
    assert rows[1].concepts == ["check"] and rows[1].review is True


def test_the_path_says_how_much_of_its_check_is_done(
    client: TestClient, db_session: Session, manager: Manager
) -> None:
    owner = register(client, "path-progress")
    result = opened(client, owner)
    lessons = db_session.exec(select(PackLesson)).all()
    assert result["pages_checked"] == result["pages_total"] == len(lessons)
    # As while the check runs: a rejected page is checked too, only pending ones are left.
    pack = db_session.exec(select(LessonPack)).one()
    pack.state = "verifying"
    lessons[0].state, lessons[1].state, lessons[2].state = "rejected", "pending", "pending"
    db_session.add_all([pack, *lessons])
    db_session.commit()
    result = client.get(BASE, headers=owner).json()
    assert (result["pages_checked"], result["pages_total"]) == (len(lessons) - 2, len(lessons))


SHIPPED = Path(__file__).parents[2] / "src/spot64/learning/foundations-path.json"
MISSED_CAPTURE = "threat_processing.missed_capture"


def patterns(games: dict[str, int]) -> Any:
    """A patterns report with each code recurring in that many games, as the report counts them."""

    def report(player_id: str, session: Session) -> PlayerPatterns:
        move = SkillMoveRead(
            game_id="g", ply=1, move_number=1, colour="white", san="e4", opponent="X", loss=None
        )
        return PlayerPatterns(
            player_id=player_id,
            minimum_occurrences=3,
            eligible_game_count=5,
            recent_game_count=5,
            recent_mistakes=[],
            status="recurring_diagnosis",
            recurring_diagnoses=[
                DiagnosisPatternRead(
                    diagnosis=code,
                    name=f"Name of {code}",
                    template="",
                    occurrence_count=count,
                    total_occurrences=count,
                    scored_occurrences=0,
                    observed_loss=None,
                    game_ids=[],
                    evidence_references=[],
                    supporting_moves=[],
                    practice_themes=[],
                )
                for code, count in games.items()
            ],
            provisional=[MISSED_CAPTURE],
            skill_moves={code: [move] for code in games},
        )

    return report


def test_a_recurring_trusted_diagnosis_suggests_its_unit_and_its_mistakes(
    client: TestClient, manager: Manager, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    install_path(monkeypatch, tmp_path, json.loads(SHIPPED.read_text(encoding="utf-8")))
    monkeypatch.setattr(foundations, "read_player_patterns", patterns({MISSED_CAPTURE: 4}))
    owner = register(client, "path-suggested")
    result = units(opened(client, owner))
    assert result["hanging-pieces"]["suggested"] == [
        {
            "diagnosis": MISSED_CAPTURE,
            "name": f"Name of {MISSED_CAPTURE}",
            "games": 4,
            "provisional": True,
        }
    ]
    assert "mistakes" in {link["kind"] for link in result["hanging-pieces"]["practice"]}
    for other in set(result) - {"hanging-pieces"}:
        assert result[other]["suggested"] == []
        assert "mistakes" not in {link["kind"] for link in result[other]["practice"]}
    # A suggestion opens nothing that was closed: the unit's state is its own.
    assert result["hanging-pieces"]["state"] == result["attack-and-defence"]["state"]


def test_real_analysed_games_suggest_the_unit_of_a_recurring_diagnosis(
    client: TestClient,
    db_session: Session,
    manager: Manager,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    install_path(monkeypatch, tmp_path, json.loads(SHIPPED.read_text(encoding="utf-8")))
    owner = register(client, "path-real-games")

    def missed_a_capture(evidence_ref: str) -> None:
        game = create_report_game(db_session, "path-real-games")
        create_report_lesson(db_session, game, MISSED_CAPTURE, evidence_ref)
        db_session.commit()

    missed_a_capture("first")
    missed_a_capture("second")
    # Two games are not yet a pattern, though the player's mistakes can already be practised.
    hanging = units(opened(client, owner))["hanging-pieces"]
    assert hanging["suggested"] == []
    assert "mistakes" in {link["kind"] for link in hanging["practice"]}
    missed_a_capture("third")
    result = units(opened(client, owner))
    [suggestion] = result["hanging-pieces"]["suggested"]
    assert (suggestion["diagnosis"], suggestion["games"]) == (MISSED_CAPTURE, 3)
    assert [name for name, entry in result.items() if entry["suggested"]] == ["hanging-pieces"]


def test_a_diagnosis_that_is_not_trusted_suggests_nothing(
    client: TestClient, manager: Manager, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    install_path(monkeypatch, tmp_path, json.loads(SHIPPED.read_text(encoding="utf-8")))
    monkeypatch.setattr(foundations, "read_player_patterns", patterns({MISSED_CAPTURE: 6}))
    monkeypatch.setattr(foundations, "TRUSTED_CODES", frozenset())
    owner = register(client, "path-untrusted")
    for entry in opened(client, owner)["units"]:
        assert entry["suggested"] == []
        assert "mistakes" not in {link["kind"] for link in entry["practice"]}
