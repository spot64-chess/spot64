from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from spot64.api.models import Player
from spot64.api.player_archive import ARCHIVE_VERSION
from spot64.content.transfer_probes import ProbePosition, probe_positions
from spot64.learning.blind_test_models import BlindTest, BlindTestPosition

OWNER = "blind-test-owner"
OTHER = "other-blind-test-owner"
START = datetime(2026, 12, 1, 10)
SECOND = START + timedelta(days=30)
TESTS = "blind_tests"
POSITIONS = "blind_test_positions"
EMPTY: dict[str, list[dict[str, Any]]] = {TESTS: [], POSITIONS: []}
FORK = "tactics.fork.knight"


def _register(client: TestClient, player_id: str) -> dict[str, str]:
    response = client.post("/v1/players", json={"id": player_id, "display_name": player_id})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _probe(test_set: int, *, safe: bool = False, skip: int = 0) -> ProbePosition:
    chosen = [
        probe
        for probe in probe_positions()
        if probe.test_set == test_set and (probe.idea is None if safe else probe.idea == FORK)
    ]
    return chosen[skip]


def _position(player_id: str, test: str, number: int, probe: ProbePosition) -> BlindTestPosition:
    return BlindTestPosition(
        id=f"{player_id}-{test}-{number}",
        test_id=f"{player_id}-{test}",
        player_id=player_id,
        part=1,
        number=number,
        position_id=probe.id,
        fen=probe.fen,
        idea=probe.idea,
    )


def _seed(session: Session, player_id: str) -> None:
    """A declined test, a finished first test and a second one under way after a rest."""
    session.add_all(
        [
            BlindTest(
                id=f"{player_id}-declined",
                player_id=player_id,
                kind="first",
                created_at=START - timedelta(days=1),
                closed_at=START - timedelta(days=1),
            ),
            BlindTest(
                id=f"{player_id}-first",
                player_id=player_id,
                kind="first",
                created_at=START,
                test_set=1,
                opened_at=START,
                closed_at=START + timedelta(hours=1),
            ),
            BlindTest(
                id=f"{player_id}-second",
                player_id=player_id,
                kind="second",
                created_at=START + timedelta(days=5),
                rest_ideas=[FORK],
                rest_until=START + timedelta(days=26),
                test_set=2,
                opened_at=SECOND,
            ),
        ]
    )
    session.flush()
    never_trained = _position(player_id, "first", 0, _probe(1))
    safe = _position(player_id, "first", 1, _probe(1, safe=True))
    trained = _position(player_id, "second", 0, _probe(2))
    shown = _position(player_id, "second", 1, _probe(2, skip=1))
    waiting = _position(player_id, "second", 2, _probe(2, skip=2))
    for row, opened, passed in ((never_trained, START, False), (safe, START, True)):
        row.served_at = opened
        row.answered_at = opened + timedelta(seconds=30)
        row.move = _probe(1, safe=row.idea is None).accepted_moves[0]
        row.passed = passed
    trained.served_at = SECOND
    trained.answered_at = SECOND + timedelta(seconds=30)
    trained.move = _probe(2).accepted_moves[0]
    trained.passed = True
    trained.last_trained_at = START + timedelta(days=5)
    shown.served_at = SECOND + timedelta(minutes=1)
    session.add_all([waiting, shown, trained, safe, never_trained])
    session.commit()


def _records(session: Session, player_id: str) -> dict[str, list[dict[str, Any]]]:
    return {
        TESTS: [
            row.model_dump(mode="json")
            for row in session.exec(
                select(BlindTest)
                .where(col(BlindTest.player_id) == player_id)
                .order_by(col(BlindTest.created_at))
            )
        ],
        POSITIONS: [
            row.model_dump(mode="json")
            for row in session.exec(
                select(BlindTestPosition)
                .where(col(BlindTestPosition.player_id) == player_id)
                .order_by(col(BlindTestPosition.test_id), col(BlindTestPosition.number))
            )
        ],
    }


def _export(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    response = client.post("/v1/exports", json={"player_id": OWNER}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _delete(client: TestClient, headers: dict[str, str], *, dry_run: bool) -> dict[str, int]:
    response = client.request(
        "DELETE",
        f"/v1/players/{OWNER}/data",
        json={"dry_run": dry_run, "confirmation": f"delete-{OWNER}"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()["affected_rows"]


@pytest.fixture
def seeded(client: TestClient, db_session: Session) -> dict[str, str]:
    headers = _register(client, OWNER)
    _seed(db_session, OWNER)
    _register(client, OTHER)
    _seed(db_session, OTHER)
    return headers


def test_blind_tests_export_delete_restore_and_reset(
    client: TestClient, db_session: Session, seeded: dict[str, str]
) -> None:
    expected = _records(db_session, OWNER)
    other = _records(db_session, OTHER)
    counted = {TESTS: 3, POSITIONS: 5}
    archive = _export(client, seeded)
    assert archive["archive_version"] == ARCHIVE_VERSION
    assert {field: archive[field] for field in expected} == expected
    assert {field: len(rows) for field, rows in expected.items()} == counted

    for dry_run in (True, False):
        rows = _delete(client, seeded, dry_run=dry_run)
        assert {field: rows[field] for field in expected} == counted
        assert _records(db_session, OWNER) == (expected if dry_run else EMPTY)
        assert _records(db_session, OTHER) == other

    restored = client.post("/v1/imports", json=archive, headers=seeded)
    assert restored.status_code == 200, restored.text
    assert _records(db_session, OWNER) == expected

    reset = client.post(
        f"/v1/players/{OWNER}/progress/reset",
        json={"confirmation": "RESET PROGRESS"},
        headers=seeded,
    )
    assert reset.status_code == 200, reset.text
    assert {field: reset.json()["cleared"][field] for field in expected} == counted
    assert _records(db_session, OWNER) == EMPTY
    assert _records(db_session, OTHER) == other


def test_a_position_shown_in_a_test_restores_after_the_shipped_positions_change(
    client: TestClient, db_session: Session, seeded: dict[str, str]
) -> None:
    archive = _export(client, seeded)
    _delete(client, seeded, dry_run=False)
    for row in archive[POSITIONS]:
        row["position_id"] = f"withdrawn-{row['position_id']}"
    response = client.post("/v1/imports", json=archive, headers=seeded)
    assert response.status_code == 200, response.text
    assert _records(db_session, OWNER)[POSITIONS] == archive[POSITIONS]


Change = Callable[[dict[str, Any]], None]


def _row(table: str, name: str, **values: Any) -> Change:
    """Change one record, named by its ID without the player."""

    def change(archive: dict[str, Any]) -> None:
        next(row for row in archive[table] if row["id"] == f"{OWNER}-{name}").update(values)

    return change


def _copy(table: str, name: str, **values: Any) -> Change:
    """Add a changed copy of one record."""

    def change(archive: dict[str, Any]) -> None:
        source = next(row for row in archive[table] if row["id"] == f"{OWNER}-{name}")
        archive[table].append({**source, **values})

    return change


def _without(table: str, field: str) -> Change:
    def change(archive: dict[str, Any]) -> None:
        del archive[table][0][field]

    return change


EARLY = (START - timedelta(days=9)).isoformat()
LATE = (START + timedelta(days=90)).isoformat()
KIND = "invalid blind test kind, set or timestamps"
REST = "invalid blind test rest"
ANSWER = "invalid blind test position answer state or timestamps"
ORDER = "blind test position order outside its test"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (_row(TESTS, "first", extra=1), "unknown field extra in blind_tests"),
        (_without(TESTS, "rest_until"), "missing field rest_until in blind_tests"),
        (_without(POSITIONS, "idea"), "missing field idea in blind_test_positions"),
        (_row(TESTS, "first", test_set="1"), "malformed field test_set in blind_tests"),
        (_row(TESTS, "second", rest_ideas=[1]), "malformed field rest_ideas in blind_tests"),
        (_row(POSITIONS, "first-0", passed=1), "malformed field passed in blind_test_positions"),
        (_row(TESTS, "first", player_id=OTHER), "blind test record belongs to another player"),
        (_row(POSITIONS, "first-0", player_id=OTHER), "record belongs to another player"),
        (_row(TESTS, "first", id=f"{OTHER}-first"), "duplicate or existing blind test record ID"),
        (_copy(POSITIONS, "first-0"), "duplicate or existing blind test record ID"),
        (_row(TESTS, "first", kind="third"), KIND),
        (_row(TESTS, "first", test_set=0), KIND),
        (_row(TESTS, "first", test_set=4), KIND),
        (_row(TESTS, "first", test_set=None), KIND),
        (_row(TESTS, "declined", test_set=3), KIND),
        (_row(TESTS, "first", opened_at=EARLY), KIND),
        (_row(TESTS, "first", closed_at=EARLY), KIND),
        (_row(TESTS, "declined", closed_at=EARLY), KIND),
        (_row(TESTS, "second", kind="first"), REST),
        (_row(TESTS, "second", rest_ideas=[]), REST),
        (_row(TESTS, "second", rest_until=None), REST),
        (_row(TESTS, "second", rest_ideas=[FORK, FORK]), REST),
        (_row(TESTS, "second", rest_until=EARLY), REST),
        (_row(TESTS, "first", closed_at=None), "more than one unclosed blind test"),
        (_row(POSITIONS, "first-0", test_id="missing"), "references a test outside the archive"),
        (_row(POSITIONS, "first-0", number=-1), ORDER),
        (_row(POSITIONS, "first-0", number=80), ORDER),
        (_row(POSITIONS, "first-0", part=0), ORDER),
        (_row(POSITIONS, "first-0", part=6), ORDER),
        (_row(POSITIONS, "first-0", part=2), ORDER),
        (_row(POSITIONS, "first-1", number=0), "duplicate position order in a blind test"),
        (
            _copy(POSITIONS, "first-0", id="again", test_id=f"{OWNER}-second", number=9),
            "a position appears twice in the player's blind tests",
        ),
        (_row(POSITIONS, "first-0", test_id=f"{OWNER}-declined"), ANSWER),
        (_row(POSITIONS, "first-0", served_at=EARLY), ANSWER),
        (_row(POSITIONS, "first-0", served_at=LATE), ANSWER),
        # Nothing is shown or answered once the test is closed.
        (_row(POSITIONS, "first-0", served_at=LATE, answered_at=LATE), ANSWER),
        (_row(POSITIONS, "first-0", answered_at=LATE), ANSWER),
        (_row(POSITIONS, "first-0", served_at=None), ANSWER),
        (_row(POSITIONS, "first-0", answered_at=None), ANSWER),
        (_row(POSITIONS, "first-0", move=None), ANSWER),
        (_row(POSITIONS, "first-0", passed=None), ANSWER),
        (_row(POSITIONS, "second-0", last_trained_at=LATE), ANSWER),
        # A safe position has no idea to train, and an unanswered one has no answer time.
        (_row(POSITIONS, "first-1", last_trained_at=EARLY), ANSWER),
        (_row(POSITIONS, "second-1", last_trained_at=EARLY), ANSWER),
        (_row(POSITIONS, "second-2", fen="not a board"), "malformed blind test board"),
        (_row(POSITIONS, "second-2", fen="8/8/8/8/8/8/8/K7 w - - 0 1"), "malformed blind test"),
        (_row(POSITIONS, "first-0", move="a1a1"), "blind test move 'a1a1' is not legal"),
        (_row(POSITIONS, "first-0", move="0000"), "blind test move '0000' is not legal"),
    ],
)
def test_an_invalid_blind_test_archive_changes_nothing(
    client: TestClient,
    db_session: Session,
    seeded: dict[str, str],
    change: Change,
    message: str,
) -> None:
    archive = _export(client, seeded)
    _delete(client, seeded, dry_run=False)
    other = _records(db_session, OTHER)
    change(archive)

    response = client.post("/v1/imports", json=archive, headers=seeded)

    assert response.status_code == 400, response.text
    assert message in response.json()["detail"]
    assert db_session.get(Player, OWNER) is None
    assert _records(db_session, OWNER) == EMPTY
    assert _records(db_session, OTHER) == other


def test_the_database_keeps_one_unclosed_test_and_each_position_once(
    db_session: Session, seeded: dict[str, str]
) -> None:
    again = _position(OWNER, "second", 3, _probe(1))
    for row in (BlindTest(player_id=OWNER, kind="first"), again):
        db_session.add(row)
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()
