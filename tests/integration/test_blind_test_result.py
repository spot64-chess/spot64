"""Comparing the two blind transfer tests once the second one is over (#648)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import chess
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from spot64.api import blind_test as api
from spot64.api.skill_names import skill_name
from spot64.content.transfer_probes import probe_positions
from spot64.learning.blind_test_models import BlindTest, BlindTestPosition
from spot64.learning.result_rates import difference_bounds
from tests.integration.test_blind_test_api import BASE, CAPTURE, FORK, HANGING, OWNER, _register
from tests.integration.test_second_blind_test import _day

EMPTY = {"right": 0, "answered": 0, "interval_95": None}
# Right answers out of ten for an idea, and when it was last trained at the time of the answer.
Results = dict[str | None, tuple[int, datetime | None]]


@pytest.fixture
def headers(client: TestClient) -> dict[str, str]:
    return _register(client, OWNER)


def _result(client: TestClient, headers: dict[str, str]) -> Any:
    response = client.get(f"{BASE}/result", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _test(session: Session, kind: str, day: float, results: Results, **values: Any) -> None:
    """A finished test on that day, with ten answers for each idea."""
    at = _day(day)
    number = {"first": 1, "second": 2}[kind]
    values = {"opened_at": at, "closed_at": at, "test_set": number, **values}
    test = BlindTest(player_id=OWNER, kind=kind, created_at=at, **values)
    session.add(test)
    session.flush()
    order = 0
    for idea, (right, trained) in results.items():
        shipped = [
            one for one in probe_positions() if one.idea == idea and one.test_set == test.test_set
        ]
        for place, position in enumerate(shipped[:10]):
            legal = [move.uci() for move in chess.Board(position.fen).legal_moves]
            passed = place < right
            session.add(
                BlindTestPosition(
                    test_id=test.id,
                    player_id=OWNER,
                    part=1,
                    number=order,
                    position_id=position.id,
                    fen=position.fen,
                    idea=idea,
                    served_at=at,
                    answered_at=at,
                    move=next(m for m in legal if (m in position.accepted_moves) == passed),
                    passed=passed,
                    last_trained_at=trained,
                )
            )
            order += 1
    session.commit()


def test_the_result_waits_for_the_end_of_the_second_test(
    client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    assert _result(client, headers) is None
    _test(db_session, "first", 0, {FORK: (2, None)})
    assert _result(client, headers) is None
    # A rest that was declined isn't the test itself.
    rest = {"opened_at": None, "test_set": None, "rest_until": _day(40), "rest_ideas": [FORK]}
    _test(db_session, "second", 25, {}, **rest)
    assert _result(client, headers) is None
    _test(db_session, "second", 50, {FORK: (9, _day(20))}, closed_at=None)
    assert _result(client, headers) is None


def test_trained_untrained_and_safe_positions_are_compared_apart(
    client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    _test(
        db_session,
        "first",
        0,
        # The capture was trained during the first test, and the hanging piece just before the
        # second. Neither says anything about training.
        {FORK: (2, None), CAPTURE: (9, _day(0)), HANGING: (5, None), None: (4, None)},
    )
    _test(
        db_session,
        "second",
        50,
        {
            FORK: (9, _day(50) - timedelta(days=21)),
            CAPTURE: (9, _day(20)),
            HANGING: (6, _day(49)),
            None: (5, None),
        },
    )
    result = _result(client, headers)
    fork = result["trained"]
    assert (fork["first"]["right"], fork["first"]["answered"]) == (2, 10)
    assert (fork["second"]["right"], fork["second"]["answered"]) == (9, 10)
    assert fork["second"]["interval_95"] == pytest.approx([0.596, 0.982], abs=0.001)
    assert fork["change"] == "more"
    assert result["untrained"] == {"first": EMPTY, "second": EMPTY, "change": None}
    # From 4 to 5 of 10 says nothing.
    assert (result["safe"]["first"]["right"], result["safe"]["second"]["right"]) == (4, 5)
    assert result["safe"]["change"] is None
    assert result["ideas"] == [
        {"code": FORK, "name": skill_name(FORK), "trained": True, **result["trained"]}
    ]

    # Every answer is shown, also those that don't count.
    assert (len(result["first"]), len(result["second"])) == (40, 40)
    shipped = {one.fen: one for one in probe_positions()}
    for answer in result["first"] + result["second"]:
        position = shipped[answer["fen"]]
        assert answer["accepted"] == list(position.accepted_moves)
        assert answer["passed"] == (answer["move"] in answer["accepted"])
        assert answer["idea"] == (None if position.idea is None else skill_name(position.idea))


def test_an_untrained_idea_can_get_worse(
    client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    _test(db_session, "first", 0, {HANGING: (9, None)})
    _test(db_session, "second", 50, {HANGING: (2, None)})
    result = _result(client, headers)
    assert result["untrained"]["change"] == "fewer"
    assert result["trained"]["change"] is None


def test_declining_the_second_test_shows_the_answers_of_the_first(
    client: TestClient, db_session: Session, headers: dict[str, str]
) -> None:
    _test(db_session, "first", 0, {FORK: (2, None)})
    _test(db_session, "second", 50, {}, opened_at=None, test_set=None)
    result = _result(client, headers)
    assert result["ideas"] == [] and result["trained"]["second"] == EMPTY
    assert (len(result["first"]), len(result["second"])) == (10, 0)


def test_a_withdrawn_position_keeps_its_verdict_without_a_right_move(
    client: TestClient, db_session: Session, headers: dict[str, str], monkeypatch: Any
) -> None:
    _test(db_session, "first", 0, {FORK: (2, None)})
    _test(db_session, "second", 50, {FORK: (3, None)})
    monkeypatch.setattr(api, "probe_positions", lambda: ())
    result = _result(client, headers)
    assert result["untrained"]["first"]["right"] == 2
    assert all(answer["accepted"] == [] for answer in result["first"])


def test_difference_bounds_match_the_published_example() -> None:
    """Newcombe (1998), method 10: 56 of 70 against 48 of 80."""
    assert difference_bounds((48, 80), (56, 70)) == pytest.approx((0.0524, 0.3339), abs=0.0001)
    low, high = difference_bounds((0, 5), (5, 5))
    assert 0 < low < 1 == high
