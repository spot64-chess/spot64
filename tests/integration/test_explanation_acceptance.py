from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel

from spot64.chess.analysis.models import PersistedLessonOpportunity
from spot64.chess.games.models import Game
from spot64.chess.positions.models import Position
from spot64.cli.narrator_stats import stats_command
from spot64.explanations.acceptance import wilson_interval
from spot64.explanations.settings import OPERATOR_LLM_CONFIG, OwnerExplanationSettings
from spot64.persistence.database import create_database_engine

OWNER = "acceptance-owner"
OTHER = "acceptance-other"
OWNER_PATH = f"/v1/players/{OWNER}/explanation-settings/acceptance"
START = datetime(2026, 12, 1, tzinfo=UTC)


def _register(client: TestClient, player: str) -> dict[str, str]:
    response = client.post("/v1/players", json={"id": player})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _save_lessons(
    session: Session,
    player_id: str,
    outcomes: list[tuple[int, str | None, str | None, str | None]],
) -> None:
    """Save ``count`` lessons per (count, outcome, model, reason), one minute apart."""
    game = Game(pgn="", owner_player_id=player_id)
    session.add(game)
    session.flush()
    position = Position(
        game_id=game.id,
        fen="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        side_to_move="w",
        canonical_id="initial",
    )
    session.add(position)
    session.flush()
    minute = 0
    for count, kind, model, reason in outcomes:
        for _ in range(count):
            minute += 1
            session.add(
                PersistedLessonOpportunity(
                    game_id=game.id,
                    source_position_id=position.id,
                    player_id=player_id,
                    created_at=START + timedelta(minutes=minute),
                    lesson_spec={},
                    explanation_outcome=kind,
                    explanation_model=model,
                    explanation_reason=reason,
                )
            )
    session.commit()


def _owner_history(session: Session) -> None:
    _save_lessons(
        session,
        OWNER,
        [
            # An earlier model, then a third one, then the model in use.
            (2, "accepted", "ollama/local:a", None),
            (1, "invalid_evidence", "ollama/local:a", None),
            (1, "accepted", "openai/remote", None),
            (18, "accepted", "ollama/local:b", None),
            (3, "rejected", "ollama/local:b", "unrecognised_claim"),
            (1, "rejected", "ollama/local:b", "illegal_move"),
            (2, "timeout", "ollama/local:b", None),
            (1, "provider_error", "ollama/local:b", None),
            # Not sent to the model, so not tried: counted apart.
            (2, "not_attempted", "ollama/local:b", "request_too_large"),
            # Neither a model that was not tried nor an unrecorded lesson counts.
            (5, "not_attempted", None, None),
            (7, None, None, None),
        ],
    )
    _save_lessons(session, OTHER, [(10, "rejected", "ollama/local:b", "illegal_move")])


def test_counts_each_model_of_the_owner_with_the_model_in_use_first(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(OPERATOR_LLM_CONFIG, raising=False)
    owner = _register(client, OWNER)
    _register(client, OTHER)
    db_session.add(OwnerExplanationSettings(player_id=OWNER, model="local:b"))
    _owner_history(db_session)

    response = client.get(OWNER_PATH, headers=owner)

    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "no-store"
    body = response.json()
    assert body["minimum_tried"] == 20
    assert [entry["model"] for entry in body["models"]] == [
        "ollama/local:b",
        "openai/remote",
        "ollama/local:a",
    ]
    current, remote, earlier = body["models"]
    expected = wilson_interval(18, 25)
    assert current == {
        "model": "ollama/local:b",
        "current": True,
        "tried": 25,
        "passed": 18,
        "rate": pytest.approx(0.72),
        "low": pytest.approx(expected.low),
        "high": pytest.approx(expected.high),
        "fallbacks": {"rejected": 4, "timeout": 2, "provider_error": 1},
        "rejections": {"unrecognised_claim": 3, "illegal_move": 1},
        "too_large": 2,
    }
    assert remote["current"] is False
    assert (remote["tried"], remote["passed"], remote["rate"]) == (1, 1, None)
    assert earlier["fallbacks"] == {"invalid_evidence": 1}
    assert (earlier["tried"], earlier["passed"], earlier["rate"]) == (3, 2, None)


def test_lists_a_new_grant_before_it_has_tried_and_no_current_model_for_an_operator(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(OPERATOR_LLM_CONFIG, raising=False)
    owner = _register(client, OWNER)
    db_session.add(OwnerExplanationSettings(player_id=OWNER, model="local:new"))
    db_session.commit()

    models = client.get(OWNER_PATH, headers=owner).json()["models"]
    assert models == [
        {
            "model": "ollama/local:new",
            "current": True,
            "tried": 0,
            "passed": 0,
            "rate": None,
            "low": None,
            "high": None,
            "fallbacks": {},
            "rejections": {},
            "too_large": 0,
        }
    ]

    monkeypatch.setenv(OPERATOR_LLM_CONFIG, "/operator/llm.toml")
    _save_lessons(db_session, OWNER, [(1, "accepted", "openai/managed", None)])
    models = client.get(OWNER_PATH, headers=owner).json()["models"]
    assert [(entry["model"], entry["current"]) for entry in models] == [("openai/managed", False)]


def test_a_player_never_reads_another_players_counts(
    client: TestClient, db_session: Session
) -> None:
    _register(client, OWNER)
    other = _register(client, OTHER)
    _owner_history(db_session)

    assert client.get(OWNER_PATH, headers=other).status_code == 403
    assert client.get(OWNER_PATH).status_code == 401


def test_shows_a_rate_from_twenty_tried(client: TestClient, db_session: Session) -> None:
    owner = _register(client, OWNER)
    _save_lessons(db_session, OWNER, [(19, "accepted", "ollama/m", None)])
    assert client.get(OWNER_PATH, headers=owner).json()["models"][0]["rate"] is None
    _save_lessons(db_session, OWNER, [(1, "timeout", "ollama/m", None)])
    entry = client.get(OWNER_PATH, headers=owner).json()["models"][0]
    assert (entry["tried"], entry["rate"]) == (20, pytest.approx(0.95))


@pytest.mark.parametrize(
    ("passed", "tried", "low", "high"),
    # Newcombe (1998), Statistics in Medicine 17:857-872, table I, method 3.
    [(81, 263, 0.2553, 0.3662), (15, 148, 0.0624, 0.1605), (0, 10, 0.0, 0.2775)],
)
def test_wilson_interval_matches_published_values(
    passed: int, tried: int, low: float, high: float
) -> None:
    interval = wilson_interval(passed, tried)
    assert interval.rate == passed / tried
    assert interval.low == pytest.approx(low, abs=5e-5)
    assert interval.high == pytest.approx(high, abs=5e-5)


def _file_database(path: Path) -> str:
    url = f"sqlite:///{path}"
    engine = create_database_engine(url)
    try:
        SQLModel.metadata.create_all(engine)
        with Session(engine) as session:
            _owner_history(session)
    finally:
        engine.dispose()
    return url


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_cli_prints_each_player_and_model_without_writing(tmp_path: Path) -> None:
    path = tmp_path / "spot64 data" / "spot64.db"
    path.parent.mkdir()
    url = _file_database(path)
    before = _digest(path)
    lines: list[str] = []

    assert stats_command(argparse.Namespace(player=None, json=False), url, lines.append) == 0

    assert lines == [
        f"Player {OTHER}",
        "  ollama/local:b: worded 0 of 10 lesson explanations it tried; "
        "too few to estimate a rate (needs 20)",
        "    built-in wording: rejected 10 (illegal_move 10)",
        f"Player {OWNER}",
        "  ollama/local:b: worded 18 of 25 lesson explanations it tried "
        "(72%, 95% between 52% and 86%)",
        "    built-in wording: provider_error 1, rejected 4 (illegal_move 1, "
        "unrecognised_claim 3), timeout 2",
        "    not sent, over the prompt budget: 2",
        "  openai/remote: worded 1 of 1 lesson explanation it tried; "
        "too few to estimate a rate (needs 20)",
        "  ollama/local:a: worded 2 of 3 lesson explanations it tried; "
        "too few to estimate a rate (needs 20)",
        "    built-in wording: invalid_evidence 1",
    ]
    assert _digest(path) == before

    lines.clear()
    assert stats_command(argparse.Namespace(player=OTHER, json=True), url, lines.append) == 0
    assert json.loads(lines[0]) == {
        "minimum_tried": 20,
        "players": {
            OTHER: [
                {
                    "model": "ollama/local:b",
                    "current": False,
                    "tried": 10,
                    "passed": 0,
                    "rate": None,
                    "low": None,
                    "high": None,
                    "fallbacks": {"rejected": 10},
                    "rejections": {"illegal_move": 10},
                    "too_large": 0,
                }
            ]
        },
    }


def test_cli_refuses_a_missing_database_without_creating_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "missing.db"
    args = argparse.Namespace(player=None, json=False)

    assert stats_command(args, f"sqlite:///{path}", print) == 1

    assert not path.exists()
    assert f"No Spot64 database at {path.resolve()}" in capsys.readouterr().err
