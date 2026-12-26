"""Taking the blind transfer tests, and the rest before the second one.

What a response says is all a player may know before the last test: a board and how
far the test is. During a test it never names an idea, a position's ID or set, or
whether an answer passed. A rest names the ideas whose lessons pause. An answer is
graded from the shipped file, without an engine. The result, with every answer, comes
once the second test is over. Nothing here updates a rating, a streak, a review schedule
or a skill estimate.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Literal

import chess
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session, col, select

from spot64.api.auth import require_authenticated_player
from spot64.api.lesson_packs import write_owner
from spot64.api.skill_names import skill_name
from spot64.chess.games.clocks import as_utc
from spot64.content.transfer_probes import ProbePosition, probe_positions
from spot64.learning.blind_test import (
    Offer,
    ideas_to_show,
    last_trained,
    next_part,
    offer,
    pause_end,
    player_tests,
    ready_from,
    unmet,
)
from spot64.learning.blind_test_models import TEST_PARTS, BlindTest, BlindTestPosition
from spot64.learning.blind_test_results import Comparison, Count, blind_test_result
from spot64.learning.result_rates import wilson_bounds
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
    kind: Literal["first", "second"]
    part: int
    parts: int
    # In the current part: how many positions it has, and how many are answered.
    positions: int
    answered: int
    # The position to answer, or null when the part is finished and the next one can start.
    current: BlindPositionRead | None


class RestingIdeaRead(BaseModel):
    code: str
    name: str


class BlindRestRead(BaseModel):
    """A rest before the second test: lessons on these ideas pause until the test ends."""

    # Agreed and running, or only proposed.
    agreed: bool
    ideas: list[RestingIdeaRead]
    # When the second test can open; later than agreed if the player trained since.
    until: datetime
    # When the lessons come back although the test can't open yet; null while the pause
    # lasts long enough. Training a resting idea moves the test, not the end of the pause.
    lessons_return: datetime | None


class BlindTestStateRead(BaseModel):
    # What the player can open, agree to or decline now. A rest is agreed to, a test opened.
    offer: Literal["first", "second", "rest"] | None
    rest: BlindRestRead | None
    # The test under way, which resumes where it stopped.
    test: BlindTestRead | None


class BlindCountRead(BaseModel):
    right: int
    answered: int
    # The share of right answers that fits this count, from 0 to 1; null without answers.
    interval_95: tuple[float, float] | None


class BlindComparisonRead(BaseModel):
    first: BlindCountRead
    second: BlindCountRead
    # Whether the second test has more or fewer right answers; null when the numbers can't tell.
    change: Literal["more", "fewer"] | None


class BlindIdeaRead(BlindComparisonRead):
    code: str
    name: str
    # Trained between the two tests.
    trained: bool


class BlindAnswerRead(BaseModel):
    fen: str
    move: str
    passed: bool
    # The moves that pass; empty when a later version withdrew the position.
    accepted: list[str]
    # The idea measured; null where nothing special was needed.
    idea: str | None


class BlindTestResultRead(BaseModel):
    trained: BlindComparisonRead
    untrained: BlindComparisonRead
    safe: BlindComparisonRead
    ideas: list[BlindIdeaRead]
    first: list[BlindAnswerRead]
    second: list[BlindAnswerRead]


class BlindAnswerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    number: int = Field(ge=0)
    move: Uci


def _now() -> datetime:
    return datetime.now(UTC)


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


def _part(test: BlindTest, rows: list[BlindTestPosition], session: Session) -> list[ProbePosition]:
    """The next part's positions; an idea trained since the test opened is left out."""
    if test.test_set is None or rows and rows[-1].part >= TEST_PARTS:
        return []
    left = unmet(test.player_id, probe_positions(), session)
    return next_part(test.id, test.test_set, ideas_to_show(test, _now(), session), left)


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


def _waiting(player_id: str, session: Session) -> BlindTest | None:
    """The second test the player agreed to, while it has not opened."""
    return next(
        (
            test
            for test in player_tests(player_id, session)
            if test.kind == "second" and test.opened_at is None and test.closed_at is None
        ),
        None,
    )


def _choices(player_id: str, session: Session) -> BlindTestStateRead:
    """The state without a test under way."""
    offered = offer(player_id, _now(), session)
    waiting = _waiting(player_id, session)
    ideas: Sequence[str] = ()
    until = lessons_return = None
    if waiting is not None and waiting.rest_until is not None:
        ideas, until = waiting.rest_ideas, ready_from(waiting, session)
        end = pause_end(waiting.rest_until)
        lessons_return = end if until is not None and end < until else None
    elif offered is not None and offered.kind == "rest":
        ideas, until = offered.ideas, offered.until
    return BlindTestStateRead(
        offer=None if offered is None else offered.kind,
        rest=(
            None
            if until is None
            else BlindRestRead(
                agreed=waiting is not None,
                ideas=[RestingIdeaRead(code=code, name=skill_name(code)) for code in ideas],
                until=until,
                lessons_return=lessons_return,
            )
        ),
        test=None,
    )


def _under_way(player_id: str, session: Session) -> BlindTest | None:
    return next(
        (
            one
            for one in player_tests(player_id, session)
            if one.opened_at and one.closed_at is None
        ),
        None,
    )


def _state(player_id: str, session: Session) -> BlindTestStateRead:
    test = _under_way(player_id, session)
    if test is None:
        return _choices(player_id, session)
    rows = _rows(test, session)
    part = rows[-1].part if rows else 1
    current = _current(rows)
    # A withdrawn position no longer counts, unless it was answered.
    shown = [row for row in rows if row.part == part and (row.answered_at or _shipped(row))]
    return BlindTestStateRead(
        offer=None,
        rest=None,
        test=BlindTestRead(
            id=test.id,
            kind="first" if test.kind == "first" else "second",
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


def _count(count: Count) -> BlindCountRead:
    share = wilson_bounds(count.right / count.answered, count.answered) if count.answered else None
    return BlindCountRead(right=count.right, answered=count.answered, interval_95=share)


def _comparison(result: Comparison) -> BlindComparisonRead:
    return BlindComparisonRead(
        first=_count(result.first), second=_count(result.second), change=result.change
    )


def _given(rows: Sequence[BlindTestPosition]) -> list[BlindAnswerRead]:
    given = []
    for row in rows:
        shipped = _shipped(row)
        given.append(
            BlindAnswerRead(
                fen=row.fen,
                move=row.move or "",
                passed=row.passed is True,
                accepted=[] if shipped is None else list(shipped.accepted_moves),
                idea=None if row.idea is None else skill_name(row.idea),
            )
        )
    return given


@router.get("/result", response_model=BlindTestResultRead | None)
def read_blind_test_result(
    request: Request, session: Session = Depends(get_session)
) -> BlindTestResultRead | None:
    """The two tests side by side, and every answer; null until the second test is over."""
    result = blind_test_result(require_authenticated_player(request, session), session)
    if result is None:
        return None
    return BlindTestResultRead(
        trained=_comparison(result.trained),
        untrained=_comparison(result.untrained),
        safe=_comparison(result.safe),
        ideas=[
            BlindIdeaRead(
                code=one.idea,
                name=skill_name(one.idea),
                trained=one.trained,
                **dict(_comparison(one.result)),
            )
            for one in result.ideas
        ],
        first=_given(result.first),
        second=_given(result.second),
    )


@router.post("/tests", response_model=BlindTestStateRead, status_code=201)
def open_blind_test(
    request: Request, session: Session = Depends(get_session)
) -> BlindTestStateRead:
    """Open the test on offer and show the first position of its first part."""
    player_id = write_owner(request, session)
    now = _now()
    offered = offer(player_id, now, session)
    if offered is None or offered.test_set is None:
        raise HTTPException(status_code=409, detail=NOT_OFFERED)
    test = _waiting(player_id, session)
    if test is None:
        test = BlindTest(player_id=player_id, kind=offered.kind, created_at=now)
    test.opened_at, test.test_set = _moment(test, []), offered.test_set
    session.add(test)
    session.flush()
    left = unmet(player_id, probe_positions(), session)
    positions = next_part(test.id, offered.test_set, offered.ideas, left)
    _add_part(test, [], positions, _moment(test, []), session)
    result = _state(player_id, session)
    session.commit()
    return result


@router.post("/rest", response_model=BlindTestStateRead, status_code=201)
def agree_to_rest(request: Request, session: Session = Depends(get_session)) -> BlindTestStateRead:
    """Pause the lessons on the proposed ideas until the second test."""
    player_id = write_owner(request, session)
    now = _now()
    offered = offer(player_id, now, session)
    if offered is None or offered.kind != "rest":
        raise HTTPException(status_code=409, detail="No rest is proposed to you now.")
    session.add(_rest(player_id, offered, now))
    session.flush()
    result = _state(player_id, session)
    session.commit()
    return result


@router.post("/decline", response_model=BlindTestStateRead)
def decline_blind_test(
    request: Request, session: Session = Depends(get_session)
) -> BlindTestStateRead:
    """Decline what is on offer, or stop a rest early.

    A declined test is not offered again. Without a rest, the second test is still offered
    should an idea happen to go untrained for long enough.
    """
    player_id = write_owner(request, session)
    now = _now()
    offered = offer(player_id, now, session)
    test = _waiting(player_id, session)
    if test is None:
        if offered is None:
            raise HTTPException(status_code=409, detail=NOT_OFFERED)
        if offered.kind == "rest":
            test = _rest(player_id, offered, now)
        else:
            test = BlindTest(player_id=player_id, kind=offered.kind, created_at=now)
    elif offered is not None:
        # The rest is over and the test itself is declined: without a rest, that is final.
        test.rest_ideas, test.rest_until = [], None
    test.closed_at = _moment(test, [])
    session.add(test)
    session.flush()
    result = _state(player_id, session)
    session.commit()
    return result


def _rest(player_id: str, offered: Offer, now: datetime) -> BlindTest:
    return BlindTest(
        player_id=player_id,
        kind="second",
        created_at=now,
        rest_ideas=list(offered.ideas),
        rest_until=offered.until,
    )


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
    session.flush()
    result = _state(player_id, session)
    session.commit()
    return result
