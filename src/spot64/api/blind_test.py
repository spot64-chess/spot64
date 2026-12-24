"""Taking a blind transfer test: opening it, its parts, its answers and stopping it.

What a response says is all a player may know before the last test: a board and how
far the test is. It never names an idea, a position's ID or set, or whether an answer
passed. An answer is graded from the shipped file, without an engine. Nothing here
updates a rating, a streak, a review schedule or a skill estimate.
"""

from __future__ import annotations

from datetime import UTC, datetime

import chess
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session, col, select

from spot64.api.auth import require_authenticated_player
from spot64.api.lesson_packs import write_owner
from spot64.chess.games.clocks import as_utc
from spot64.content.transfer_probes import ProbePosition, probe_positions
from spot64.learning.blind_test import choose_set, last_trained, next_part, unmet
from spot64.learning.blind_test_models import TEST_PARTS, BlindTest, BlindTestPosition
from spot64.lesson_packs.schema import Uci
from spot64.persistence.database import get_session

router = APIRouter(prefix="/v1/blind-test", tags=["blind test"])

NOT_OFFERED = "No blind test is open to you now."
CLOSED = "This blind test has ended."


class BlindPositionRead(BaseModel):
    # Its place in the whole test, from 0; an answer names it.
    number: int
    fen: str


class BlindTestRead(BaseModel):
    id: str
    part: int
    parts: int
    # In the current part: how many positions it has, and how many are answered.
    positions: int
    answered: int
    # The position to answer, or null when the part is finished and the next one can start.
    current: BlindPositionRead | None


class BlindTestStateRead(BaseModel):
    # The first test is offered once, while an idea is untrained: open it or decline it.
    offered: bool
    # The test under way, which resumes where it stopped.
    test: BlindTestRead | None


class BlindAnswerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    number: int = Field(ge=0)
    move: Uci


def _now() -> datetime:
    return datetime.now(UTC)


def _tests(player_id: str, session: Session) -> list[BlindTest]:
    return list(session.exec(select(BlindTest).where(BlindTest.player_id == player_id)).all())


def _rows(test: BlindTest, session: Session) -> list[BlindTestPosition]:
    return list(
        session.exec(
            select(BlindTestPosition)
            .where(BlindTestPosition.test_id == test.id)
            .order_by(col(BlindTestPosition.number))
        ).all()
    )


def _moment(test: BlindTest, rows: list[BlindTestPosition]) -> datetime:
    """Now, but never before anything the test has recorded, should the clock be set back."""
    times = [test.created_at, test.opened_at, *(row.served_at for row in rows)]
    times += [row.answered_at for row in rows]
    return max(_now(), *(as_utc(at) for at in times if at is not None))


def _shipped(row: BlindTestPosition) -> ProbePosition | None:
    """The row's position, while the file still has it on the same board."""
    return next(
        (one for one in probe_positions() if one.id == row.position_id and one.fen == row.fen),
        None,
    )


def _current(rows: list[BlindTestPosition]) -> BlindTestPosition | None:
    """The first position to answer; one that a later version withdrew is passed over."""
    return next((row for row in rows if row.answered_at is None and _shipped(row)), None)


def _untrained(player_id: str, session: Session) -> set[str]:
    ideas = {position.idea for position in probe_positions() if position.idea is not None}
    return ideas - last_trained(player_id, session).keys()


def _part(test: BlindTest, rows: list[BlindTestPosition], session: Session) -> list[ProbePosition]:
    """The next part's positions; a first test leaves out an idea trained since it opened."""
    if test.test_set is None or rows and rows[-1].part >= TEST_PARTS:
        return []
    left = unmet(test.player_id, probe_positions(), session)
    return next_part(test.id, test.test_set, _untrained(test.player_id, session), left)


def _add_part(
    test: BlindTest,
    rows: list[BlindTestPosition],
    positions: list[ProbePosition],
    now: datetime,
    session: Session,
) -> None:
    part = rows[-1].part + 1 if rows else 1
    start = rows[-1].number + 1 if rows else 0
    session.add_all(
        BlindTestPosition(
            test_id=test.id,
            player_id=test.player_id,
            part=part,
            number=start + place,
            position_id=position.id,
            fen=position.fen,
            idea=position.idea,
            # The first position is shown now; each next one when the one before is answered.
            served_at=now if place == 0 else None,
        )
        for place, position in enumerate(positions)
    )
    session.flush()


def _offered(player_id: str, session: Session) -> bool:
    if _tests(player_id, session):
        return False
    ideas = _untrained(player_id, session)
    return any(one.idea in ideas for one in unmet(player_id, probe_positions(), session))


def _under_way(player_id: str, session: Session) -> BlindTest | None:
    return next(
        (one for one in _tests(player_id, session) if one.opened_at and one.closed_at is None), None
    )


def _state(player_id: str, session: Session) -> BlindTestStateRead:
    test = _under_way(player_id, session)
    if test is None:
        return BlindTestStateRead(offered=_offered(player_id, session), test=None)
    rows = _rows(test, session)
    part = rows[-1].part if rows else 1
    current = _current(rows)
    # A withdrawn position no longer counts, unless it was answered.
    shown = [row for row in rows if row.part == part and (row.answered_at or _shipped(row))]
    return BlindTestStateRead(
        offered=False,
        test=BlindTestRead(
            id=test.id,
            part=part,
            parts=TEST_PARTS,
            positions=len(shown),
            answered=sum(row.answered_at is not None for row in shown),
            current=(
                None
                if current is None
                else BlindPositionRead(number=current.number, fen=current.fen)
            ),
        ),
    )


def _end_if_done(test: BlindTest, rows: list[BlindTestPosition], session: Session) -> bool:
    """End a test that has nothing left to answer and no further part."""
    if _current(rows) is not None or _part(test, rows, session):
        return False
    test.closed_at = _moment(test, rows)
    session.add(test)
    session.flush()
    return True


def _open_test(test_id: str, player_id: str, session: Session) -> BlindTest:
    test = session.get(BlindTest, test_id)
    if test is None or test.player_id != player_id:
        raise HTTPException(status_code=404, detail="Blind test not found")
    if test.opened_at is None or test.closed_at is not None:
        raise HTTPException(status_code=409, detail=CLOSED)
    return test


@router.get("", response_model=BlindTestStateRead)
def read_blind_test(
    request: Request, session: Session = Depends(get_session)
) -> BlindTestStateRead:
    player_id = require_authenticated_player(request, session)
    state = _state(player_id, session)
    if state.test is None or state.test.current is not None:
        return state
    # Between two parts, training the last untrained idea leaves nothing to test.
    player_id = write_owner(request, session)
    test = _under_way(player_id, session)
    if test is not None:
        _end_if_done(test, _rows(test, session), session)
    state = _state(player_id, session)
    session.commit()
    return state


@router.post("/tests", response_model=BlindTestStateRead, status_code=201)
def open_blind_test(
    request: Request, session: Session = Depends(get_session)
) -> BlindTestStateRead:
    """Open the first test and show the first position of its first part."""
    player_id = write_owner(request, session)
    if _tests(player_id, session):
        raise HTTPException(status_code=409, detail=NOT_OFFERED)
    now = _now()
    ideas = _untrained(player_id, session)
    left = unmet(player_id, probe_positions(), session)
    test = BlindTest(player_id=player_id, kind="first", created_at=now, opened_at=now)
    test.test_set = choose_set(test.id, (), ideas, left)
    if test.test_set is None:
        raise HTTPException(status_code=409, detail=NOT_OFFERED)
    session.add(test)
    session.flush()
    _add_part(test, [], next_part(test.id, test.test_set, ideas, left), now, session)
    result = _state(player_id, session)
    session.commit()
    return result


@router.post("/decline", response_model=BlindTestStateRead)
def decline_blind_test(
    request: Request, session: Session = Depends(get_session)
) -> BlindTestStateRead:
    """Skip the first test; it is not offered again."""
    player_id = write_owner(request, session)
    if not _offered(player_id, session):
        raise HTTPException(status_code=409, detail=NOT_OFFERED)
    now = _now()
    session.add(BlindTest(player_id=player_id, kind="first", created_at=now, closed_at=now))
    session.commit()
    return BlindTestStateRead(offered=False, test=None)


@router.post("/tests/{test_id}/parts", response_model=BlindTestStateRead)
def start_part(
    test_id: str, request: Request, session: Session = Depends(get_session)
) -> BlindTestStateRead:
    """Start the next part once the one before is answered, or end a test that has none."""
    player_id = write_owner(request, session)
    test = _open_test(test_id, player_id, session)
    rows = _rows(test, session)
    if _current(rows) is not None:
        raise HTTPException(status_code=409, detail="Finish this part first.")
    if not _end_if_done(test, rows, session):
        _add_part(test, rows, _part(test, rows, session), _moment(test, rows), session)
    result = _state(player_id, session)
    session.commit()
    return result


@router.post("/tests/{test_id}/answers", response_model=BlindTestStateRead)
def answer_position(
    test_id: str,
    body: BlindAnswerCreate,
    request: Request,
    session: Session = Depends(get_session),
) -> BlindTestStateRead:
    """Save the answer and show the next position; a last part's last answer ends the test."""
    player_id = write_owner(request, session)
    test = _open_test(test_id, player_id, session)
    rows = _rows(test, session)
    row = _current(rows)
    if row is None or row.number != body.number:
        raise HTTPException(
            status_code=409, detail="This position is already answered; reload the blind test."
        )
    position = _shipped(row)
    if position is None:
        raise RuntimeError("The current position is always a shipped one")
    try:
        move = chess.Board(row.fen).parse_uci(body.move)
    except ValueError as error:
        raise HTTPException(status_code=422, detail="This move is not legal here.") from error
    trained = None if row.idea is None else last_trained(player_id, session).get(row.idea)
    now = _moment(test, rows)
    row.answered_at = now if trained is None else max(now, trained)
    # A position moved up because a later version withdrew the one before it.
    row.served_at = row.served_at or row.answered_at
    row.move, row.passed = move.uci(), move.uci() in position.accepted_moves
    row.last_trained_at = trained
    session.add(row)
    following = _current(rows)
    if following is not None:
        following.served_at = row.answered_at
        session.add(following)
    session.flush()
    _end_if_done(test, rows, session)
    result = _state(player_id, session)
    session.commit()
    return result


@router.post("/tests/{test_id}/close", response_model=BlindTestStateRead)
def close_blind_test(
    test_id: str, request: Request, session: Session = Depends(get_session)
) -> BlindTestStateRead:
    """Stop the test. Its answers stay, and it does not open again."""
    player_id = write_owner(request, session)
    test = _open_test(test_id, player_id, session)
    test.closed_at = _moment(test, _rows(test, session))
    session.add(test)
    session.commit()
    return BlindTestStateRead(offered=False, test=None)
