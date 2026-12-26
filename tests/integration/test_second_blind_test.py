"""The second blind transfer test, and the rest before it (#648)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, select

from spot64.api import blind_test as api
from spot64.chess.analysis.models import PersistedLessonOpportunity
from spot64.chess.games.clocks import as_utc
from spot64.content.models import LessonAttempt
from spot64.learning.blind_test import GRACE, resting_ideas
from spot64.learning.blind_test_models import BlindTest, BlindTestPosition
from spot64.learning.curriculum_models import UnitOpening
from spot64.learning.scheduling.spaced_repetition import ReviewSchedule
from tests.integration import test_puzzle_mistakes as mistakes
from tests.integration.test_blind_test_api import (
    BASE,
    BY_ID,
    CAPTURE,
    CHECK,
    FORK,
    HANGING,
    IDEAS,
    MATE,
    NOTHING,
    OWNER,
    THREAT,
    _finish_part,
    _lesson,
    _open,
    _register,
    _restores,
    _state,
)

# The day the first test ended.
DAY = datetime(2026, 12, 25, 10, tzinfo=UTC)


def _day(number: float) -> datetime:
    return DAY + timedelta(days=number)


@pytest.fixture
def headers(client: TestClient) -> dict[str, str]:
    return _register(client, OWNER)


@pytest.fixture
def at(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Set the day the API believes it is."""

    def move(number: float) -> None:
        monkeypatch.setattr(api, "_now", lambda: _day(number))

    return move


def _first_test(session: Session, ideas: set[str] = IDEAS, ended: datetime = DAY) -> None:
    """A finished first test with one answer for each idea, all from the first set."""
    opened = ended - timedelta(hours=1)
    test = BlindTest(
        player_id=OWNER,
        kind="first",
        created_at=opened,
        test_set=1,
        opened_at=opened,
        closed_at=ended,
    )
    session.add(test)
    session.flush()
    for number, idea in enumerate(sorted(ideas)):
        position = next(one for one in BY_ID.values() if one.idea == idea and one.test_set == 1)
        session.add(
            BlindTestPosition(
                test_id=test.id,
                player_id=OWNER,
                part=1,
                number=number,
                position_id=position.id,
                fen=position.fen,
                idea=idea,
                served_at=opened,
                answered_at=ended,
                move=position.accepted_moves[0],
                passed=True,
            )
        )
    session.commit()


# Each of these units teaches one idea.
UNITS = {
    FORK: "double-attacks-and-forks",
    MATE: "mate-threats",
    THREAT: "opponent-threats",
    CHECK: "forcing-moves",
}


def _train(session: Session, days: dict[str, float]) -> None:
    """Open the unit about each idea on that day, or open it again."""
    for idea, day in days.items():
        opening = session.exec(
            select(UnitOpening).where(UnitOpening.unit_id == UNITS[idea])
        ).one_or_none() or UnitOpening(
            player_id=OWNER,
            pack_id="spot64-foundations",
            unit_id=UNITS[idea],
            first_opened_at=_day(day),
            last_opened_at=_day(day),
        )
        opening.last_opened_at = _day(day)
        session.add(opening)
    session.commit()


def _second(session: Session) -> tuple[BlindTest, list[BlindTestPosition]]:
    session.expire_all()
    test = session.exec(select(BlindTest).where(BlindTest.kind == "second")).one()
    rows = session.exec(
        select(BlindTestPosition)
        .where(BlindTestPosition.test_id == test.id)
        .order_by(col(BlindTestPosition.number))
    ).all()
    return test, list(rows)


def _post(client: TestClient, headers: dict[str, str], action: str, status: int = 200) -> Any:
    response = client.post(f"{BASE}/{action}", headers=headers)
    assert response.status_code == status, response.text
    return response.json()


def test_a_rest_leads_to_a_second_test_with_trained_and_untrained_ideas(
    client: TestClient, db_session: Session, headers: dict[str, str], at: Any
) -> None:
    _first_test(db_session)
    _train(db_session, {FORK: 5, MATE: 8, THREAT: 15, CHECK: 20})
    # Three weeks to train come first.
    at(20)
    assert _state(client, headers) == NOTHING
    # Then at most half of the four ideas rest: those that already rested longest.
    at(21)
    state = _state(client, headers)
    assert (state["offer"], state["rest"]["agreed"], state["test"]) == ("rest", False, None)
    assert [idea["code"] for idea in state["rest"]["ideas"]] == [FORK, MATE]
    assert state["rest"]["until"] == _day(29).isoformat().replace("+00:00", "Z")
    assert client.post(f"{BASE}/tests", headers=headers).status_code == 409
    state = _post(client, headers, "rest", 201)
    assert state["offer"] is None and state["rest"]["agreed"]
    assert _post(client, headers, "rest", 409)

    # The others go on, so the second test leaves them out.
    _train(db_session, {THREAT: 25, CHECK: 28})
    at(28.9)
    assert _state(client, headers)["offer"] is None
    at(29)
    assert _state(client, headers)["offer"] == "second"
    test = _open(client, headers)
    assert test["positions"] == 12
    saved, rows = _second(db_session)
    assert {row.idea for row in rows} == {FORK, MATE, HANGING, CAPTURE, None}
    assert saved.test_set != 1 and {BY_ID[row.position_id].test_set for row in rows} == {
        saved.test_set
    }
    assert "rest" in _state(client, headers) and _state(client, headers)["rest"] is None
    state = {"test": test}
    while state["test"] is not None:
        state = _finish_part(client, headers, state["test"])
        if state["test"] is not None:
            state = _post(client, headers, f"tests/{test['id']}/parts")
    saved, rows = _second(db_session)
    assert {
        (row.idea, row.last_trained_at and as_utc(row.last_trained_at)) for row in rows if row.idea
    } == {
        (FORK, _day(5)),
        (MATE, _day(8)),
        (HANGING, None),
        (CAPTURE, None),
    }
    # The second test is given once, however long the player waits.
    at(200)
    assert state == NOTHING == _state(client, headers)
    _restores(client, headers)


def test_ideas_that_rested_by_themselves_need_no_agreed_rest(
    client: TestClient, db_session: Session, headers: dict[str, str], at: Any
) -> None:
    _first_test(db_session)
    _train(db_session, {FORK: 1, MATE: 3})
    at(21.9)
    assert _state(client, headers)["offer"] == "rest"
    at(22)
    # Half of two ideas is one, and one has rested.
    assert _state(client, headers)["offer"] == "second"
    _open(client, headers)
    _, rows = _second(db_session)
    assert {row.idea for row in rows} == {*IDEAS - {MATE}, None}


def test_one_idea_alone_never_rests_but_can_be_tested(
    client: TestClient, db_session: Session, headers: dict[str, str], at: Any
) -> None:
    """Pausing the only idea would pause all of the player's lessons."""
    _first_test(db_session)
    _train(db_session, {FORK: 15})
    at(35)
    assert _state(client, headers) == NOTHING
    at(36)
    assert _state(client, headers)["offer"] == "second"


def test_a_lesson_still_to_come_counts_as_an_idea_that_goes_on(
    client: TestClient, db_session: Session, headers: dict[str, str], at: Any
) -> None:
    _first_test(db_session)
    _train(db_session, {FORK: 15})
    _lesson(db_session, MATE)
    db_session.delete(db_session.exec(select(LessonAttempt)).one())
    lesson = db_session.exec(select(PersistedLessonOpportunity)).one()
    schedule = ReviewSchedule(
        player_id=OWNER, item_id=str(lesson.id), skill_id=MATE, next_review_at=_day(1)
    )
    db_session.add(schedule)
    db_session.commit()
    at(21)
    state = _state(client, headers)
    assert state["offer"] == "rest" and [idea["code"] for idea in state["rest"]["ideas"]] == [FORK]
    # A retired lesson is not offered any more, so nothing would go on.
    schedule.retired_at = _day(1)
    db_session.add(schedule)
    db_session.commit()
    assert _state(client, headers) == NOTHING


def test_a_declined_rest_is_not_proposed_again_and_does_not_use_up_the_test(
    client: TestClient, db_session: Session, headers: dict[str, str], at: Any
) -> None:
    _first_test(db_session)
    _train(db_session, {FORK: 10, MATE: 20})
    at(21)
    assert _state(client, headers)["offer"] == "rest"
    assert _post(client, headers, "decline") == NOTHING
    assert resting_ideas(OWNER, _day(21), db_session) == frozenset()
    at(30)
    assert _state(client, headers) == NOTHING
    assert client.post(f"{BASE}/decline", headers=headers).status_code == 409
    at(31)
    assert _state(client, headers)["offer"] == "second"
    # Declining the test itself is final.
    assert _post(client, headers, "decline") == NOTHING
    at(90)
    assert _state(client, headers) == NOTHING
    _restores(client, headers)


def test_stopping_a_rest_early_brings_the_lessons_back(
    client: TestClient, db_session: Session, headers: dict[str, str], at: Any
) -> None:
    _first_test(db_session)
    _train(db_session, {FORK: 10, MATE: 20})
    at(21)
    _post(client, headers, "rest", 201)
    assert resting_ideas(OWNER, _day(22), db_session) == {FORK}
    at(25)
    assert _post(client, headers, "decline") == NOTHING
    assert resting_ideas(OWNER, _day(25), db_session) == frozenset()


def test_training_a_resting_idea_moves_the_date_and_a_late_player_gets_lessons_back(
    client: TestClient, db_session: Session, headers: dict[str, str], at: Any
) -> None:
    _first_test(db_session)
    _train(db_session, {FORK: 10, MATE: 20})
    at(21)
    assert _state(client, headers)["rest"]["lessons_return"] is None
    assert _post(client, headers, "rest", 201)["rest"]["lessons_return"] is None
    # The agreed end was day 31: the lessons come back two weeks later, test or no test.
    until = _day(31) + GRACE
    _train(db_session, {FORK: 24})
    at(25)
    # Trained on day 24, the test opens on day 45, as the pause ends.
    assert _state(client, headers)["rest"]["lessons_return"] is None
    _train(db_session, {FORK: 30, MATE: 35})
    at(31)
    state = _state(client, headers)
    assert state["offer"] is None
    assert state["rest"]["until"] == _day(51).isoformat().replace("+00:00", "Z")
    assert state["rest"]["lessons_return"] == until.isoformat().replace("+00:00", "Z")
    assert resting_ideas(OWNER, until - timedelta(seconds=1), db_session) == {FORK}
    assert resting_ideas(OWNER, until, db_session) == frozenset()
    at(51)
    assert _state(client, headers)["offer"] == "second"
    _open(client, headers)
    _, rows = _second(db_session)
    assert {row.idea for row in rows} == {*IDEAS - {MATE}, None}


def test_stopping_a_rest_whose_date_moved_does_not_use_up_the_test(
    client: TestClient, db_session: Session, headers: dict[str, str], at: Any
) -> None:
    _first_test(db_session)
    _train(db_session, {FORK: 10, MATE: 20})
    at(21)
    _post(client, headers, "rest", 201)
    _train(db_session, {FORK: 30, MATE: 32})
    # The agreed end, day 31, has passed, but nothing has rested long enough.
    at(33)
    assert _state(client, headers)["rest"]["agreed"]
    assert _post(client, headers, "decline") == NOTHING
    at(51)
    assert _state(client, headers)["offer"] == "second"
    _restores(client, headers)


def test_declining_the_test_after_its_rest_is_final(
    client: TestClient, db_session: Session, headers: dict[str, str], at: Any
) -> None:
    _first_test(db_session)
    _train(db_session, {FORK: 10, MATE: 20})
    at(21)
    _post(client, headers, "rest", 201)
    at(31)
    assert _state(client, headers)["offer"] == "second"
    assert _post(client, headers, "decline") == NOTHING
    assert resting_ideas(OWNER, _day(31), db_session) == frozenset()
    at(90)
    assert _state(client, headers) == NOTHING
    _restores(client, headers)


@pytest.mark.parametrize("measured", [set(), {MATE}])
def test_an_idea_the_first_test_did_not_measure_gives_no_second_test(
    client: TestClient,
    db_session: Session,
    headers: dict[str, str],
    at: Any,
    measured: set[str],
) -> None:
    _first_test(db_session, measured)
    _train(db_session, {FORK: 1, THREAT: 1})
    at(60)
    assert _state(client, headers) == NOTHING


def test_a_resting_idea_pauses_in_train_your_mistakes_and_the_daily_count(
    client: TestClient, db_session: Session
) -> None:
    headers = mistakes._register(client)
    lesson = mistakes._lesson(db_session)

    def offered() -> tuple[int, int, int, int]:
        path = f"/v1/learning/session?player_id={mistakes.PLAYER}"
        train = client.get(path, headers=headers).json()["lessons"]
        listed = client.get(mistakes.PATH, headers=headers).json()
        habit = client.get(f"/v1/players/{mistakes.PLAYER}/habit", headers=headers).json()["supply"]
        return (
            len(train),
            len(listed["items"]),
            listed["excluded"]["resting"],
            habit["eligible_lesson_retries"],
        )

    assert offered() == (1, 1, 0, 1)
    now = datetime.now(UTC)
    rest = BlindTest(
        player_id=mistakes.PLAYER,
        kind="second",
        created_at=now,
        rest_ideas=["positional.other"],
        rest_until=now + timedelta(days=21),
    )
    db_session.add(rest)
    db_session.commit()
    assert offered() == (1, 1, 0, 1)
    rest.rest_ideas = [mistakes.SKILL]
    db_session.add(rest)
    db_session.commit()
    assert offered() == (0, 0, 1, 0)
    refused = client.post(f"{mistakes.PATH}/{lesson.id}/start", headers=headers)
    assert refused.status_code == 409 and "rests" in refused.json()["detail"]
    # A lesson that would not come back after the rest isn't counted as resting.
    mistakes._attempts(db_session, lesson, 3)
    db_session.commit()
    excluded = client.get(mistakes.PATH, headers=headers).json()["excluded"]
    assert (excluded["resting"], excluded["exhausted"]) == (0, 1)
    for attempt in db_session.exec(select(LessonAttempt)).all():
        db_session.delete(attempt)
    rest.closed_at = now
    db_session.add(rest)
    db_session.commit()
    assert offered() == (1, 1, 0, 1)
