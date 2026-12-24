"""Taking the first blind transfer test: who gets it, what it shows, and how it grades (#648)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import chess
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, select

from spot64.api import blind_test as api
from spot64.chess.analysis.models import PersistedLessonOpportunity
from spot64.chess.games.models import Game
from spot64.chess.positions.models import Position
from spot64.content.models import ContentAttempt, LessonAttempt, StudySession
from spot64.content.puzzle_mode_models import PuzzleModeBinding
from spot64.content.puzzle_runs import PuzzleRun
from spot64.content.transfer_probes import ProbePosition, probe_positions
from spot64.learning.blind_test_models import BlindTest, BlindTestPosition
from spot64.learning.curriculum_models import CheckpointAttempt, CheckpointPosition, UnitOpening
from tests.integration.test_puzzle_practice import seed as seed_puzzle

OWNER = "blind-player"
BASE = "/v1/blind-test"
START = datetime(2026, 12, 25, 10, tzinfo=UTC)
BY_ID = {position.id: position for position in probe_positions()}
IDEAS = {position.idea for position in probe_positions() if position.idea is not None}
FORK, HANGING = "tactics.fork.knight", "board_awareness.hanging_piece"
CAPTURE, CHECK = "threat_processing.missed_capture", "threat_processing.missed_check"
MATE, THREAT = "threat_processing.allowed_mate", "threat_processing.missed_direct_threat"


@pytest.fixture
def headers(client: TestClient) -> dict[str, str]:
    return _register(client, OWNER)


def _register(client: TestClient, player_id: str) -> dict[str, str]:
    response = client.post("/v1/players", json={"id": player_id, "display_name": player_id})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _state(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    response = client.get(BASE, headers=headers)
    assert response.status_code == 200, response.text
    state: dict[str, Any] = response.json()
    return state


def _open(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    response = client.post(f"{BASE}/tests", headers=headers)
    assert response.status_code == 201, response.text
    test: dict[str, Any] = response.json()["test"]
    return test


def _rows(session: Session) -> list[BlindTestPosition]:
    session.expire_all()
    return list(
        session.exec(select(BlindTestPosition).order_by(col(BlindTestPosition.number))).all()
    )


def _answer(
    client: TestClient, headers: dict[str, str], test: dict[str, Any], *, right: bool = True
) -> dict[str, Any]:
    """Answer the current position and return the test's new state."""
    current = test["current"]
    position = next(one for one in BY_ID.values() if one.fen == current["fen"])
    legal = [move.uci() for move in chess.Board(position.fen).legal_moves]
    move = next(one for one in legal if (one in position.accepted_moves) == right)
    response = client.post(
        f"{BASE}/tests/{test['id']}/answers",
        json={"number": current["number"], "move": move},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    state: dict[str, Any] = response.json()
    return state


def _finish_part(
    client: TestClient, headers: dict[str, str], test: dict[str, Any]
) -> dict[str, Any]:
    state: dict[str, Any] = {"test": test}
    while state["test"] is not None and state["test"]["current"] is not None:
        state = _answer(client, headers, state["test"])
    return state


def _archive(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    response = client.post("/v1/exports", json={"player_id": OWNER}, headers=headers)
    assert response.status_code == 200, response.text
    archive: dict[str, Any] = response.json()
    return archive


def _restores(client: TestClient, headers: dict[str, str]) -> None:
    """Every record a test can write is one that import accepts again."""
    archive = _archive(client, headers)
    client.request(
        "DELETE",
        f"/v1/players/{OWNER}/data",
        json={"dry_run": False, "confirmation": f"delete-{OWNER}"},
        headers=headers,
    )
    restored = client.post("/v1/imports", json=archive, headers=headers)
    assert restored.status_code == 200, restored.text
    again = _archive(client, headers)
    for section in ("blind_tests", "blind_test_positions"):
        assert again[section] == archive[section]


def test_a_whole_first_test_shows_80_positions_and_is_offered_once(
    client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    assert _state(client, headers) == {"offered": True, "test": None}
    test = _open(client, headers)
    for part in range(1, 6):
        assert (test["part"], test["positions"], test["answered"]) == (part, 16, 0)
        # Every second position gets a wrong answer; nothing in the response says so.
        state: dict[str, Any] = {"test": test}
        for place in range(16):
            state = _answer(client, headers, state["test"], right=place % 2 == 0)
        if part < 5:
            assert state["test"]["current"] is None
            following = client.post(f"{BASE}/tests/{test['id']}/parts", headers=headers)
            assert following.status_code == 200, following.text
            test = following.json()["test"]
    # The last answer ends the test, and there is no second one to open yet.
    assert state == {"offered": False, "test": None} == _state(client, headers)
    assert client.post(f"{BASE}/tests", headers=headers).status_code == 409

    rows = _rows(db_session)
    saved = db_session.exec(select(BlindTest)).one()
    assert saved.kind == "first" and saved.closed_at >= rows[-1].answered_at
    assert [row.number for row in rows] == list(range(80))
    assert {BY_ID[row.position_id].test_set for row in rows} == {saved.test_set}
    for part in range(1, 6):
        ideas = Counter(row.idea for row in rows if row.part == part)
        assert ideas == {None: 4, **dict.fromkeys(IDEAS, 2)}
    assert [row.passed for row in rows] == [number % 2 == 0 for number in range(80)]
    assert all(row.passed == (row.move in BY_ID[row.position_id].accepted_moves) for row in rows)
    assert all(row.last_trained_at is None for row in rows)
    _restores(client, headers)


def test_a_response_says_nothing_about_the_idea_the_position_or_the_result(
    client: TestClient, headers: dict[str, str]
) -> None:
    test = _open(client, headers)
    keys = {"id", "part", "parts", "positions", "answered", "current"}
    assert set(test) == keys and set(test["current"]) == {"number", "fen"}
    states = [_answer(client, headers, test, right=True)]
    states.append(_answer(client, headers, states[0]["test"], right=False))
    for state in states:
        assert set(state) == {"offered", "test"}
        assert set(state["test"]) == keys and set(state["test"]["current"]) == {"number", "fen"}


def test_an_open_test_resumes_and_refuses_a_stale_illegal_or_foreign_answer(
    client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    test = _open(client, headers)
    path = f"{BASE}/tests/{test['id']}"
    first = _answer(client, headers, test)["test"]
    assert _state(client, headers)["test"] == first and first["answered"] == 1
    # The same answer sent twice counts once.
    legal = next(iter(chess.Board(first["current"]["fen"]).legal_moves)).uci()
    stale = client.post(f"{path}/answers", json={"number": 0, "move": legal}, headers=headers)
    assert stale.status_code == 409
    illegal = client.post(f"{path}/answers", json={"number": 1, "move": "a1a1"}, headers=headers)
    assert illegal.status_code == 422
    assert client.post(f"{path}/parts", headers=headers).status_code == 409
    assert client.post(f"{BASE}/tests", headers=headers).status_code == 409
    other = _register(client, "other-player")
    for action, body in (
        ("answers", {"number": 1, "move": legal}),
        ("parts", None),
        ("close", None),
    ):
        assert client.post(f"{path}/{action}", json=body, headers=other).status_code == 404
        assert client.post(f"{path}/{action}", json=body).status_code == 401
    assert [row.answered_at is not None for row in _rows(db_session)].count(True) == 1

    closed = client.post(f"{path}/close", headers=headers)
    assert closed.json() == {"offered": False, "test": None} == _state(client, headers)
    after = client.post(f"{path}/answers", json={"number": 1, "move": legal}, headers=headers)
    assert (after.status_code, after.json()["detail"]) == (409, api.CLOSED)
    _restores(client, headers)


def test_a_declined_test_is_not_offered_again(
    client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    declined = client.post(f"{BASE}/decline", headers=headers)
    assert declined.json() == {"offered": False, "test": None} == _state(client, headers)
    saved = db_session.exec(select(BlindTest)).one()
    assert saved.opened_at is None and saved.closed_at is not None and _rows(db_session) == []
    assert client.post(f"{BASE}/decline", headers=headers).status_code == 409
    assert client.post(f"{BASE}/tests", headers=headers).status_code == 409
    _restores(client, headers)


def _lesson(session: Session, code: str) -> None:
    game = Game(owner_player_id=OWNER, pgn="", white=OWNER, black="other", result="*", moves=[])
    session.add(game)
    session.flush()
    position = Position(
        game_id=game.id,
        fen=chess.STARTING_FEN,
        side_to_move="w",
        canonical_id=chess.Board().epd(),
    )
    study = StudySession(player_id=OWNER, domain="review")
    session.add_all((position, study))
    session.flush()
    opportunity = PersistedLessonOpportunity(
        game_id=game.id,
        source_position_id=position.id,
        player_id=OWNER,
        lesson_spec={"diagnosis": {"primary": code}},
    )
    session.add(opportunity)
    session.flush()
    session.add(
        LessonAttempt(
            session_id=study.id,
            player_id=OWNER,
            lesson_id=str(opportunity.id),
            source_kind="persisted_opportunity",
            opportunity_id=opportunity.id,
            elapsed_ms=1,
            hints_used=0,
            success=False,
            grading_status="graded",
            profile_update_result="applied",
            completed_at=START,
        )
    )


def _puzzle_run(session: Session, puzzle_id: str, theme: str | None = None) -> None:
    seed_puzzle(session, puzzle_id)
    study = StudySession(player_id=OWNER, domain="puzzles")
    session.add(study)
    session.flush()
    run = PuzzleRun(
        player_id=OWNER,
        item_id=f"lichess:{puzzle_id}",
        session_id=study.id,
        state="solved",
        fen=chess.STARTING_FEN,
        started_at=START,
        completed_at=START,
    )
    session.add(run)
    session.flush()
    session.add(
        PuzzleModeBinding(
            run_id=run.id,
            player_id=OWNER,
            mode="theme" if theme else "streak",
            theme=theme,
            widening="200",
        )
    )


def _unit(session: Session, unit_id: str) -> None:
    session.add(
        UnitOpening(
            player_id=OWNER,
            pack_id="spot64-foundations",
            unit_id=unit_id,
            first_opened_at=START - timedelta(days=9),
            last_opened_at=START,
        )
    )


def _checkpoint(session: Session, concept: str, key: str = chess.Board().epd()) -> None:
    attempt = CheckpointAttempt(
        player_id=OWNER,
        pack_id="spot64-foundations",
        pack_version="1.0.0",
        pack_sha256="a" * 64,
        unit_id=f"unit-{key}",
        positions=2,
        review=1,
        pass_mark=1,
        started_at=START,
    )
    session.add(attempt)
    session.flush()
    session.add(
        CheckpointPosition(
            attempt_id=attempt.id,
            player_id=OWNER,
            position=0,
            page_id="page",
            review=True,
            position_key=key,
            concepts=[concept],
            served_at=START,
        )
    )


@pytest.mark.parametrize(
    ("train", "trained"),
    [
        (lambda session: _lesson(session, MATE), {MATE}),
        (lambda session: _puzzle_run(session, "one", "fork"), {FORK}),
        (lambda session: _puzzle_run(session, "one", "hangingPiece"), {HANGING, CAPTURE}),
        # A puzzle whose theme the player did not choose trains nothing in particular.
        (lambda session: _puzzle_run(session, "one"), set()),
        (lambda session: _unit(session, "forcing-moves"), {CHECK}),
        (lambda session: _unit(session, "attack-and-defence"), set()),
        (lambda session: _checkpoint(session, "opponent_threat"), {THREAT}),
    ],
)
def test_a_first_test_leaves_out_every_idea_already_trained(
    client: TestClient,
    db_session: Session,
    headers: dict[str, str],
    train: Callable[[Session], None],
    trained: set[str],
) -> None:
    train(db_session)
    db_session.commit()
    test = _open(client, headers)
    assert test["positions"] == 2 * len(IDEAS - trained) + 4
    assert {row.idea for row in _rows(db_session)} == {*IDEAS - trained, None}


def test_a_player_who_has_trained_every_idea_gets_no_first_test(
    client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    for unit in (
        "hanging-pieces",
        "double-attacks-and-forks",
        "mate-threats",
        "forcing-moves",
        "opponent-threats",
    ):
        _unit(db_session, unit)
    db_session.commit()
    assert _state(client, headers) == {"offered": False, "test": None}
    for action in ("tests", "decline"):
        assert client.post(f"{BASE}/{action}", headers=headers).status_code == 409
    assert db_session.exec(select(BlindTest)).all() == []


def test_training_during_a_test_is_saved_with_the_answer_and_leaves_the_next_part(
    client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    test = _open(client, headers)
    _unit(db_session, "double-attacks-and-forks")
    db_session.commit()
    state = _finish_part(client, headers, test)
    answered = _rows(db_session)
    assert {row.idea for row in answered if row.last_trained_at} == {FORK}
    following = client.post(f"{BASE}/tests/{test['id']}/parts", headers=headers).json()["test"]
    assert state["test"]["current"] is None and following["positions"] == 14
    assert {row.idea for row in _rows(db_session) if row.part == 2} == {*IDEAS - {FORK}, None}


@pytest.mark.parametrize("action", ["read", "parts"])
def test_training_the_last_idea_between_two_parts_ends_the_test(
    client: TestClient, db_session: Session, headers: dict[str, str], action: str
) -> None:
    for unit in ("hanging-pieces", "mate-threats", "forcing-moves", "opponent-threats"):
        _unit(db_session, unit)
    db_session.commit()
    test = _open(client, headers)
    state = _finish_part(client, headers, test)
    assert state["test"]["current"] is None and _state(client, headers) == state
    _unit(db_session, "double-attacks-and-forks")
    db_session.commit()
    if action == "parts":
        ended = client.post(f"{BASE}/tests/{test['id']}/parts", headers=headers)
        assert ended.status_code == 200, ended.text
        assert ended.json() == {"offered": False, "test": None}
    assert _state(client, headers) == {"offered": False, "test": None}
    db_session.expire_all()
    assert db_session.exec(select(BlindTest)).one().closed_at is not None
    _restores(client, headers)


def test_a_position_the_player_has_met_is_never_shown(
    client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    """Met in a puzzle, a checkpoint, an imported game and a game against Spot64."""
    forks: list[ProbePosition] = [one for one in BY_ID.values() if one.idea == FORK]
    ways: list[Callable[[ProbePosition], None]] = [
        lambda one: _puzzle_run(db_session, one.puzzle_id),
        lambda one: db_session.add(
            ContentAttempt(player_id=OWNER, item_id=f"lichess:{one.puzzle_id}", success=True)
        ),
        lambda one: _checkpoint(db_session, "endgame", chess.Board(one.fen).epd()),
        lambda one: _game_position(db_session, one.fen, chess.Board(one.fen).epd()),
        lambda one: _game_position(db_session, one.fen, one.fen.split(" ")[0]),
    ]
    met = set()
    for number, position in enumerate(forks):
        # Two forks stay unmet, both in the first set, so the test takes that set.
        if position.test_set == 1 and sum(one.test_set == 1 for one in forks[:number]) >= 8:
            continue
        ways[number % len(ways)](position)
        met.add(position.id)
    # The other ideas are trained, so only the forks decide the set.
    for unit in ("hanging-pieces", "mate-threats", "forcing-moves", "opponent-threats"):
        _unit(db_session, unit)
    db_session.commit()
    test = _open(client, headers)
    state = _finish_part(client, headers, test)
    rows = _rows(db_session)
    assert db_session.exec(select(BlindTest)).one().test_set == 1
    assert Counter(row.idea for row in rows) == {FORK: 2, None: 4}
    assert not met & {row.position_id for row in rows}
    # No fork is left, so the test ends after one part instead of showing only safe positions.
    assert state == {"offered": False, "test": None}


def _game_position(session: Session, fen: str, canonical_id: str) -> None:
    game = Game(owner_player_id=OWNER, pgn="", white=OWNER, black="other", result="*", moves=[])
    session.add(game)
    session.flush()
    session.add(
        Position(
            game_id=game.id, fen=fen, side_to_move=fen.split(" ")[1], canonical_id=canonical_id
        )
    )


def test_a_withdrawn_position_is_passed_over(
    client: TestClient,
    db_session: Session,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test = _open(client, headers)
    gone = {row.position_id for row in _rows(db_session)[:2]}
    left = tuple(position for position in probe_positions() if position.id not in gone)
    monkeypatch.setattr(api, "probe_positions", lambda: left)
    test = _state(client, headers)["test"]
    assert (test["current"]["number"], test["positions"], test["answered"]) == (2, 14, 0)
    test = _answer(client, headers, test)["test"]
    assert (test["current"]["number"], test["answered"]) == (3, 1)
    assert [row.answered_at is not None for row in _rows(db_session)[:4]] == [
        False,
        False,
        True,
        False,
    ]
    _restores(client, headers)


def test_a_clock_set_back_leaves_records_that_can_be_restored(
    client: TestClient,
    db_session: Session,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(api, "_now", lambda: START)
    test = _open(client, headers)
    monkeypatch.setattr(api, "_now", lambda: START - timedelta(days=1))
    test = _answer(client, headers, test)["test"]
    assert client.post(f"{BASE}/tests/{test['id']}/close", headers=headers).status_code == 200
    _restores(client, headers)


def test_no_puzzle_mode_offers_a_test_position(
    client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    seed_puzzle(db_session, next(iter(BY_ID.values())).puzzle_id, themes=["fork"])
    for body in ({"mode": "daily"}, {"mode": "theme", "theme": "fork"}, {"mode": "streak"}):
        started = client.post("/v1/puzzles/runs", json=body, headers=headers)
        assert started.status_code == 200 and started.json()["run"] is None, started.text
    seed_puzzle(db_session, "ordinary", themes=["fork"], sequence=2)
    started = client.post("/v1/puzzles/runs", json={"mode": "streak"}, headers=headers).json()
    assert started["run"]["puzzle_id"] == "lichess:ordinary"
