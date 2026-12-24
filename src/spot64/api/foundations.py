"""The foundations path: its units, and taking a unit's checkpoint.

Opening the path (a POST) installs Spot64's shipped path file for the player as a
built-in lesson pack, or replaces an older copy, and the engine checks it like any
pack; reading it starts no engine work. A checkpoint shows positions the player
has not been shown and records the first move of each before any engine work: a
checked answer counts, and any other move is saved as not accepted until a fresh
engine search rates it as good. A closed app resumes where it stopped. Nothing
here updates a skill estimate.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Literal, cast

import chess
import chess.engine
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.engine import Engine
from sqlalchemy.orm import QueryableAttribute, defer
from sqlmodel import Session, col, delete, select

from spot64.api.auth import require_authenticated_player
from spot64.api.lesson_packs import (
    ConceptRead,
    add_pack_lessons,
    concept_reads,
    course_of,
    enqueue_verification,
    restart_verification,
    write_owner,
)
from spot64.api.reports import DiagnosisPatternRead, read_player_patterns
from spot64.content.puzzle_modes import source_themes
from spot64.learning.concept_graph import load_concept_graph
from spot64.learning.curriculum import (
    PATH_PACK_ID,
    Pools,
    UnitState,
    draw,
    finish,
    pools,
    read_path,
    unit_status,
    units_for_code,
)
from spot64.learning.curriculum_models import CheckpointAttempt, CheckpointPosition, UnitOpening
from spot64.learning.diagnosis.trust import TRUSTED_CODES
from spot64.learning.exercises.sound_moves import analyze_lesson_source, sound_moves
from spot64.lesson_packs.course import find_page
from spot64.lesson_packs.models import LessonPack, PackLesson
from spot64.lesson_packs.schema import (
    LessonPage,
    Uci,
    UnitChapter,
    UnitCoursePackDocument,
    UnitLessonPage,
    position_key,
)
from spot64.persistence.database import get_session
from spot64.providers.engine import EngineCapabilityError
from spot64.providers.stockfish.pool import EnginePoolManager

router = APIRouter(prefix="/v1/foundations", tags=["foundations"])
# A checkpoint answer waits at most this long for the engine.
JUDGE_TIMEOUT_S = 120
REPLY_NODES = 1_000_000
INTERRUPTED = "The path was updated while this checkpoint was open, so it ended without a result."
NOT_IN_PATH = (
    "This checkpoint's positions are not in the installed path, so it ended without a result."
)
NOT_OPENED = "Open the foundations path first."
# A check that failed or could not run, such as one a restart interrupted, runs again on opening.
RETRY_STATES = frozenset({"failed", "unavailable"})

Verdict = Literal["accepted", "sound", "not_accepted"]
FEEDBACK: dict[Verdict, str] = {
    "accepted": "Correct.",
    "sound": (
        "The engine rates your move as good too, so it counts as correct, although the "
        "position's answer is another move."
    ),
    "not_accepted": (
        "Not this time. The board shows the engine's reply to your move, and the answer below."
    ),
}
# Not accepted, with no reply to show: the engine was unavailable or the move ended the game.
NOT_ACCEPTED_ALONE = "Not this time. The answer is below."


class PathPageRead(BaseModel):
    id: str
    title: str
    kind: Literal["prose", "lesson"]
    # An example's check state; an introduction opens once the path is checked.
    state: str | None


class BuildsOnRead(BaseModel):
    concept: ConceptRead
    # The unit of this path that teaches it, if any. Prerequisites advise and never lock.
    unit_id: str | None
    unit_title: str | None
    passed: bool


class CheckpointNumbersRead(BaseModel):
    positions: int
    review: int
    pass_mark: int
    attempts: int


class UnitPracticeRead(BaseModel):
    """Somewhere to practise a unit's idea, computed from what exists, never a placeholder."""

    kind: Literal["introduction", "example", "theme", "mistakes"]
    page_id: str | None
    title: str
    # A theme of the imported puzzle catalogue; False when the catalogue lacks it.
    theme: str | None
    available: bool


class SuggestionRead(BaseModel):
    """Why a unit is suggested: a trusted diagnosis recurring in the player's own games."""

    diagnosis: str
    name: str
    # Different games it was found in; at least the patterns report's minimum.
    games: int
    # Found in part by an engine without a passing result of its own for this type.
    provisional: bool


class UnitRead(BaseModel):
    id: str
    title: str
    concepts: list[ConceptRead]
    builds_on: list[BuildsOnRead]
    pages: list[PathPageRead]
    checkpoint: CheckpointNumbersRead
    state: UnitState
    reason: str | None
    passed_version: str | None
    retry_from: datetime | None
    open_attempt: str | None
    practice: list[UnitPracticeRead]
    # Empty unless a trusted diagnosis recurs in the player's games; a suggestion never locks.
    suggested: list[SuggestionRead]


class PathRead(BaseModel):
    pack_id: str
    title: str
    version: str
    sha256: str
    licence: str
    attribution: str | None
    state: str
    reason: str | None
    # The check's progress: the lesson pages and checkpoint positions it has finished, of all.
    pages_checked: int
    pages_total: int
    units: list[UnitRead]


class CheckpointMoveRead(BaseModel):
    move: str
    san: str


class CheckpointPositionRead(BaseModel):
    """A position of an attempt: shown with its task, and after the answer with its result."""

    position: int
    page_id: str
    title: str
    fen: str
    objective: str
    review: bool
    concepts: list[ConceptRead]
    # Set once answered.
    move: CheckpointMoveRead | None
    verdict: Verdict | None
    correct: bool | None
    accepted: list[CheckpointMoveRead]
    # The author's text about the position, shown after the answer.
    explanation: str | None


class CheckpointAttemptRead(BaseModel):
    id: str
    unit_id: str
    unit_title: str
    pack_version: str
    state: Literal["open", "passed", "failed", "interrupted"]
    positions: int
    review: int
    pass_mark: int
    correct: int
    started_at: datetime
    finished_at: datetime | None
    retry_from: datetime | None
    answered: list[CheckpointPositionRead]
    # The position to answer now, while the attempt is open.
    current: CheckpointPositionRead | None
    practice: list[UnitPracticeRead]


class UnitOpeningRead(BaseModel):
    unit_id: str
    first_opened_at: datetime
    last_opened_at: datetime


class CheckpointAnswerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    position: int = Field(ge=0)
    # A checkpoint answer is a pack move: a move no board can read is refused with 422.
    move: Uci


class CheckpointAnswerRead(BaseModel):
    result: CheckpointPositionRead
    feedback: str
    # The engine's reply to a move that is not counted correct.
    reply: CheckpointMoveRead | None
    attempt: CheckpointAttemptRead


def _now() -> datetime:
    return datetime.now(UTC)


def _utc(value: datetime | None) -> datetime | None:
    # SQLite returns naive datetimes; every stored time is UTC.
    return None if value is None else value.replace(tzinfo=UTC)


def _path_pack(player_id: str, session: Session) -> LessonPack | None:
    original = cast(QueryableAttribute[bytes | None], LessonPack.original)
    return session.exec(
        select(LessonPack)
        .options(defer(original))
        .where(LessonPack.player_id == player_id, LessonPack.pack_id == PATH_PACK_ID)
    ).one_or_none()


def _refuse_added_pack(pack: LessonPack) -> None:
    if not pack.builtin:
        raise HTTPException(
            status_code=409,
            detail=(
                f"A lesson pack you added uses the id {PATH_PACK_ID!r}. Uninstall it in "
                "Library → Community lesson packs to use the foundations path."
            ),
        )


def _open(request: Request, session: Session) -> tuple[str, LessonPack, bool]:
    """The player's copy of the shipped path, flushed for the caller to commit.

    Installs it, replaces it when the file changed, or resets a check that failed or
    could not run. Replacing it ends any open attempt as interrupted: its positions
    may have changed. Progress refers to unit and page IDs, so it is kept. Returns
    whether a check must start once the change is committed.
    """
    player_id = write_owner(request, session)
    raw, document = read_path()
    digest = sha256(raw).hexdigest()
    pack = _path_pack(player_id, session)
    if pack is not None:
        _refuse_added_pack(pack)
        if pack.sha256 == digest:
            if pack.state not in RETRY_STATES:
                return player_id, pack, False
            restart_verification(pack, session)
            session.flush()
            return player_id, pack, True
        now = _now()
        for attempt in session.exec(
            select(CheckpointAttempt).where(
                CheckpointAttempt.player_id == player_id,
                CheckpointAttempt.pack_id == PATH_PACK_ID,
                CheckpointAttempt.state == "open",
            )
        ).all():
            attempt.state, attempt.finished_at = "interrupted", now
            session.add(attempt)
        session.exec(delete(PackLesson).where(col(PackLesson.pack_id) == pack.id))
        pack.title, pack.author, pack.licence = document.title, document.author, document.licence
        pack.version, pack.description, pack.source = (
            document.version,
            document.description,
            document.source,
        )
        pack.sha256, pack.format_version, pack.original = digest, document.format_version, raw
        pack.state, pack.reason = "pending", None
    else:
        pack = LessonPack(
            player_id=player_id,
            pack_id=PATH_PACK_ID,
            builtin=True,
            title=document.title,
            author=document.author,
            licence=document.licence,
            version=document.version,
            description=document.description,
            source=document.source,
            sha256=digest,
            format_version=document.format_version,
            original=raw,
        )
    session.add(pack)
    session.flush()
    add_pack_lessons(session, pack, document)
    session.flush()
    return player_id, pack, True


def _installed(player_id: str, session: Session) -> LessonPack:
    pack = _path_pack(player_id, session)
    if pack is None:
        raise HTTPException(status_code=409, detail=NOT_OPENED)
    _refuse_added_pack(pack)
    return pack


def _document(pack: LessonPack) -> UnitCoursePackDocument:
    document = course_of(pack)
    if not isinstance(document, UnitCoursePackDocument):
        raise RuntimeError("The foundations path is always a format 3 pack")
    return document


def _usable(pack: LessonPack, session: Session) -> set[str]:
    if pack.state != "verified":
        return set()
    return set(
        session.exec(
            select(PackLesson.lesson_id).where(
                PackLesson.pack_id == pack.id, PackLesson.state == "verified"
            )
        ).all()
    )


def _attempts(player_id: str, session: Session) -> list[CheckpointAttempt]:
    return list(
        session.exec(
            select(CheckpointAttempt)
            .where(
                CheckpointAttempt.player_id == player_id,
                CheckpointAttempt.pack_id == PATH_PACK_ID,
            )
            .order_by(col(CheckpointAttempt.started_at), col(CheckpointAttempt.id))
        ).all()
    )


def _seen(player_id: str, session: Session) -> tuple[set[str], set[str]]:
    """Page IDs and positions any attempt at the path has shown the player."""
    rows = session.exec(
        select(CheckpointPosition.page_id, CheckpointPosition.position_key)
        .join(CheckpointAttempt, col(CheckpointAttempt.id) == col(CheckpointPosition.attempt_id))
        .where(
            CheckpointPosition.player_id == player_id,
            CheckpointAttempt.pack_id == PATH_PACK_ID,
            col(CheckpointPosition.served_at).is_not(None),
        )
    ).all()
    return {page for page, _ in rows}, {key for _, key in rows}


def _unit(document: UnitCoursePackDocument, unit_id: str) -> UnitChapter:
    unit = next((unit for unit in document.units() if unit.id == unit_id), None)
    if unit is None:
        raise HTTPException(status_code=404, detail="Unit not found")
    return unit


@dataclass(frozen=True)
class _Diagnoses:
    """The player's trusted diagnoses as the patterns report has them, read once per request."""

    # Recurring in at least the report's minimum number of games.
    recurring: list[DiagnosisPatternRead]
    # Any visible lesson from the player's games has this code.
    visible: frozenset[str]
    provisional: frozenset[str]


def _diagnoses(player_id: str, session: Session) -> _Diagnoses:
    report = read_player_patterns(player_id, session)
    return _Diagnoses(
        recurring=[
            pattern for pattern in report.recurring_diagnoses if pattern.diagnosis in TRUSTED_CODES
        ],
        visible=frozenset(
            code for code, moves in report.skill_moves.items() if moves and code in TRUSTED_CODES
        ),
        provisional=frozenset(report.provisional),
    )


def _suggestions(
    document: UnitCoursePackDocument, diagnoses: _Diagnoses
) -> dict[str, list[SuggestionRead]]:
    """The recurring diagnoses about each unit, by unit ID."""
    suggested: dict[str, list[SuggestionRead]] = {}
    for pattern in diagnoses.recurring:
        for unit in units_for_code(document, pattern.diagnosis):
            suggested.setdefault(unit.id, []).append(
                SuggestionRead(
                    diagnosis=pattern.diagnosis,
                    name=pattern.name,
                    games=pattern.occurrence_count,
                    provisional=pattern.diagnosis in diagnoses.provisional,
                )
            )
    return suggested


def _practice(
    unit: UnitChapter, catalogue: list[str], diagnoses: _Diagnoses
) -> list[UnitPracticeRead]:
    graph = load_concept_graph()
    links = [
        UnitPracticeRead(
            kind="introduction" if page.role == "introduction" else "example",
            page_id=page.id,
            title=page.title,
            theme=None,
            available=True,
        )
        for page in unit.pages
        if page.role in ("introduction", "example")
    ]
    # The catalogue's theme tags the concept graph links to the unit's concepts.
    links += [
        UnitPracticeRead(
            kind="theme", page_id=None, title=theme, theme=theme, available=theme in catalogue
        )
        for theme in sorted(graph.linked_terms("puzzle_themes", unit.concepts))
    ]
    # The player's own mistakes whose trusted diagnosis is about this unit's concepts.
    if any(
        set(unit.concepts) & set(graph.linked_concepts("diagnosis_codes", code))
        for code in diagnoses.visible
    ):
        links.append(
            UnitPracticeRead(
                kind="mistakes", page_id=None, title="Your mistakes", theme=None, available=True
            )
        )
    return links


def _read_path_state(
    player_id: str, pack: LessonPack, session: Session, diagnoses: _Diagnoses
) -> PathRead:
    document = _document(pack)
    usable = _usable(pack, session)
    attempts = _attempts(player_id, session)
    seen_pages, seen_positions = _seen(player_id, session)
    catalogue = source_themes(session)
    checks = {
        row.lesson_id: row.state
        for row in session.exec(select(PackLesson).where(PackLesson.pack_id == pack.id)).all()
    }
    now = _now()
    passed_units = {attempt.unit_id for attempt in attempts if attempt.state == "passed"}
    units = document.units()
    suggested = _suggestions(document, diagnoses)
    reads: list[UnitRead] = []
    for unit in units:
        numbers = unit.checkpoint
        if numbers is None:
            raise RuntimeError("A unit always has a checkpoint")
        status = unit_status(
            unit,
            pack.state,
            pack.reason,
            [attempt for attempt in attempts if attempt.unit_id == unit.id],
            pools(unit, usable),
            pools(unit, usable, seen_pages, seen_positions),
            now,
        )
        builds_on = []
        for concept in concept_reads(list(unit.prerequisites)):
            teacher = next((other for other in units if concept.id in other.concepts), None)
            builds_on.append(
                BuildsOnRead(
                    concept=concept,
                    unit_id=None if teacher is None else teacher.id,
                    unit_title=None if teacher is None else teacher.title,
                    passed=teacher is not None and teacher.id in passed_units,
                )
            )
        reads.append(
            UnitRead(
                id=unit.id,
                title=unit.title,
                concepts=concept_reads(list(unit.concepts)),
                builds_on=builds_on,
                pages=[
                    PathPageRead(
                        id=page.id,
                        title=page.title,
                        kind=page.kind,
                        state=checks.get(page.id) if isinstance(page, LessonPage) else None,
                    )
                    for page in unit.pages
                    if page.role != "checkpoint"
                ],
                checkpoint=CheckpointNumbersRead(
                    positions=numbers.positions,
                    review=numbers.review,
                    pass_mark=numbers.pass_mark,
                    attempts=numbers.attempts,
                ),
                state=status.state,
                reason=status.reason,
                passed_version=status.passed_version,
                retry_from=_utc(status.retry_from),
                open_attempt=status.open_attempt,
                practice=_practice(unit, catalogue, diagnoses),
                suggested=suggested.get(unit.id, []),
            )
        )
    return PathRead(
        pack_id=PATH_PACK_ID,
        title=document.title,
        version=document.version,
        sha256=pack.sha256,
        licence=document.licence,
        attribution=document.attribution,
        state=pack.state,
        reason=pack.reason,
        pages_checked=sum(state != "pending" for state in checks.values()),
        pages_total=len(checks),
        units=reads,
    )


def _san(board: chess.Board, uci: str) -> CheckpointMoveRead:
    return CheckpointMoveRead(move=uci, san=board.san(chess.Move.from_uci(uci)))


def _page(
    row: CheckpointPosition, document: UnitCoursePackDocument | None
) -> UnitLessonPage | None:
    """The row's page, while the path still has it in the position the row stored.

    Spot64 stores the page's own position; a page in another position, which only an
    imported archive can bring, is treated as one the path no longer has.
    """
    found = None if document is None else find_page(document, row.page_id)
    if found is None or not isinstance(found[1], UnitLessonPage):
        return None
    return found[1] if position_key(found[1].fen) == row.position_key else None


def _position_read(
    row: CheckpointPosition, document: UnitCoursePackDocument | None
) -> CheckpointPositionRead:
    """A stored position, with its page's text while the path still has that page."""
    page = _page(row, document)
    fen = page.fen if page is not None else f"{row.position_key} 0 1"
    board = chess.Board(fen)
    answered = row.move is not None
    verdict = cast(Verdict | None, row.verdict)
    return CheckpointPositionRead(
        position=row.position,
        page_id=row.page_id,
        title=page.title if page is not None else row.page_id,
        fen=fen,
        objective=page.objective if page is not None else "",
        review=row.review,
        concepts=concept_reads(list(row.concepts)),
        move=_san(board, row.move) if row.move is not None else None,
        verdict=verdict,
        correct=None if verdict is None else verdict != "not_accepted",
        accepted=(
            [_san(board, answer.move) for answer in page.answers]
            if answered and page is not None
            else []
        ),
        explanation=page.explanation if answered and page is not None else None,
    )


def _attempt_read(
    attempt: CheckpointAttempt, pack: LessonPack, session: Session, diagnoses: _Diagnoses | None
) -> CheckpointAttemptRead:
    """The attempt; ``diagnoses`` are needed once it has failed, for its practice links."""
    if attempt.state == "failed" and diagnoses is None:
        raise RuntimeError("A failed attempt's practice links need the player's diagnoses")
    document = _document(pack) if pack.sha256 == attempt.pack_sha256 else None
    rows = list(
        session.exec(
            select(CheckpointPosition)
            .where(CheckpointPosition.attempt_id == attempt.id)
            .order_by(col(CheckpointPosition.position))
        ).all()
    )
    answered = [_position_read(row, document) for row in rows if row.move is not None]
    current_row = next((row for row in rows if row.move is None), None)
    unit = None
    if document is not None:
        unit = next((u for u in document.units() if u.id == attempt.unit_id), None)
    return CheckpointAttemptRead(
        id=attempt.id,
        unit_id=attempt.unit_id,
        unit_title=unit.title if unit is not None else attempt.unit_id,
        pack_version=attempt.pack_version,
        state=cast(Literal["open", "passed", "failed", "interrupted"], attempt.state),
        positions=attempt.positions,
        review=attempt.review,
        pass_mark=attempt.pass_mark,
        correct=sum(1 for row in rows if row.verdict in ("accepted", "sound")),
        started_at=attempt.started_at.replace(tzinfo=UTC),
        finished_at=_utc(attempt.finished_at),
        retry_from=_utc(attempt.retry_from),
        answered=answered,
        current=(
            _position_read(current_row, document)
            if attempt.state == "open" and current_row is not None
            else None
        ),
        practice=(
            _practice(unit, source_themes(session), cast(_Diagnoses, diagnoses))
            if unit is not None and attempt.state == "failed"
            else []
        ),
    )


def _owned_attempt(attempt_id: str, player_id: str, session: Session) -> CheckpointAttempt:
    attempt = session.get(CheckpointAttempt, attempt_id)
    if attempt is None or attempt.player_id != player_id or attempt.pack_id != PATH_PACK_ID:
        raise HTTPException(status_code=404, detail="Checkpoint attempt not found")
    return attempt


# Reading the path builds the player's patterns report for its suggestions, which replays every
# analysed game: the reads run in the thread pool, never on the event loop.
@router.get("", response_model=PathRead)
def read_foundations(request: Request, session: Session = Depends(get_session)) -> PathRead:
    """The opened path's units and what the player can do in each. Starts no engine work."""
    player_id = require_authenticated_player(request, session)
    pack = _path_pack(player_id, session)
    if pack is None:
        raise HTTPException(status_code=404, detail=NOT_OPENED)
    _refuse_added_pack(pack)
    return _read_path_state(player_id, pack, session, _diagnoses(player_id, session))


@router.post("", response_model=PathRead)
async def open_foundations(request: Request, session: Session = Depends(get_session)) -> PathRead:
    """Install the path, replace an older copy, or check again a copy whose check did not finish.

    Async like installing any pack, because a check starts on the event loop.
    """
    # The patterns report replays every analysed game: read it in the thread pool before
    # the write lock, so no other request waits on this one's lock while it runs.
    diagnoses = await run_in_threadpool(
        _diagnoses, require_authenticated_player(request, session), session
    )
    session.rollback()
    player_id, pack, check = _open(request, session)
    result = _read_path_state(player_id, pack, session, diagnoses)
    installed_id = pack.id
    engine = session.get_bind()
    session.commit()
    if check:
        enqueue_verification(request, cast(Engine, engine), installed_id)
    return result


@router.post("/units/{unit_id}/openings", response_model=UnitOpeningRead)
def record_opening(
    unit_id: str, request: Request, session: Session = Depends(get_session)
) -> UnitOpeningRead:
    """Record that the player opened the unit: the first and the last time are kept."""
    player_id = write_owner(request, session)
    unit = _unit(_document(_installed(player_id, session)), unit_id)
    now = _now()
    opening = session.exec(
        select(UnitOpening).where(
            UnitOpening.player_id == player_id,
            UnitOpening.pack_id == PATH_PACK_ID,
            UnitOpening.unit_id == unit.id,
        )
    ).one_or_none()
    if opening is None:
        first = last = now
        opening = UnitOpening(
            player_id=player_id,
            pack_id=PATH_PACK_ID,
            unit_id=unit.id,
            first_opened_at=first,
            last_opened_at=last,
        )
    else:
        first = opening.first_opened_at.replace(tzinfo=UTC)
        # A clock set back never moves the last opening back.
        last = max(opening.last_opened_at.replace(tzinfo=UTC), now)
        opening.last_opened_at = last
    session.add(opening)
    session.commit()
    return UnitOpeningRead(unit_id=unit.id, first_opened_at=first, last_opened_at=last)


@router.post("/units/{unit_id}/attempts", response_model=CheckpointAttemptRead, status_code=201)
async def start_attempt(
    unit_id: str, request: Request, session: Session = Depends(get_session)
) -> CheckpointAttemptRead:
    player_id = write_owner(request, session)
    pack = _installed(player_id, session)
    document = _document(pack)
    unit = _unit(document, unit_id)
    usable = _usable(pack, session)
    seen_pages, seen_positions = _seen(player_id, session)
    unseen: Pools = pools(unit, usable, seen_pages, seen_positions)
    status = unit_status(
        unit,
        pack.state,
        pack.reason,
        [attempt for attempt in _attempts(player_id, session) if attempt.unit_id == unit.id],
        pools(unit, usable),
        unseen,
        _now(),
    )
    if status.state != "ready":
        detail = {
            "passed": "This unit's checkpoint is already passed.",
            "in_progress": "This unit's checkpoint is already open.",
            "waiting": "A new attempt at this checkpoint opens after the retry date.",
        }.get(status.state, status.reason)
        raise HTTPException(status_code=409, detail=detail)
    numbers = unit.checkpoint
    if numbers is None:
        raise RuntimeError("A unit always has a checkpoint")
    now = _now()
    attempt = CheckpointAttempt(
        player_id=player_id,
        pack_id=PATH_PACK_ID,
        pack_version=pack.version,
        pack_sha256=pack.sha256,
        unit_id=unit.id,
        positions=numbers.positions,
        review=numbers.review,
        pass_mark=numbers.pass_mark,
        started_at=now,
    )
    session.add(attempt)
    session.flush()
    for place, (page, review) in enumerate(draw(unit, unseen)):
        session.add(
            CheckpointPosition(
                attempt_id=attempt.id,
                player_id=player_id,
                position=place,
                page_id=page.id,
                review=review,
                position_key=position_key(page.fen),
                concepts=list(page.concepts),
                # The first position is shown now; each next one when the one before is answered.
                served_at=now if place == 0 else None,
            )
        )
    # The player lock above keeps a second open attempt out; the response is what commits.
    session.flush()
    result = _attempt_read(attempt, pack, session, None)
    session.commit()
    return result


@router.get("/attempts/{attempt_id}", response_model=CheckpointAttemptRead)
def read_attempt(
    attempt_id: str, request: Request, session: Session = Depends(get_session)
) -> CheckpointAttemptRead:
    player_id = require_authenticated_player(request, session)
    attempt = _owned_attempt(attempt_id, player_id, session)
    diagnoses = _diagnoses(player_id, session) if attempt.state == "failed" else None
    return _attempt_read(attempt, _installed(player_id, session), session, diagnoses)


async def _judge(
    manager: EnginePoolManager, board: chess.Board, move: chess.Move
) -> tuple[bool, chess.Move | None]:
    """Whether the engine rates the move as good at the checker's budget, else its reply."""
    async with manager.interactive_pool.acquire() as adapter:
        analysis = await analyze_lesson_source(adapter, board.fen())
        if move in sound_moves(board, analysis):
            return True, None
        after = board.copy(stack=False)
        after.push(move)
        if after.is_game_over(claim_draw=False):
            return False, None
        reply = await adapter.analyze_position(after.fen(), nodes=REPLY_NODES, multipv=1)
    line = reply.raw_result[0].get("pv") if reply.raw_result else None
    if not isinstance(line, list) or not line or not isinstance(line[0], str):
        raise ValueError("The engine returned no reply")
    answer = chess.Move.from_uci(line[0])
    if answer not in after.legal_moves:
        raise ValueError("The engine's reply is illegal")
    return False, answer


def _current(
    attempt: CheckpointAttempt, body: CheckpointAnswerCreate, session: Session
) -> CheckpointPosition:
    if attempt.state != "open":
        raise HTTPException(status_code=409, detail="This checkpoint attempt is finished.")
    row = session.exec(
        select(CheckpointPosition)
        .where(
            CheckpointPosition.attempt_id == attempt.id,
            col(CheckpointPosition.move).is_(None),
        )
        .order_by(col(CheckpointPosition.position))
    ).first()
    if row is None or row.position != body.position or row.served_at is None:
        raise HTTPException(
            status_code=409, detail="This position is already answered; reload the checkpoint."
        )
    return row


@router.post("/attempts/{attempt_id}/answers", response_model=CheckpointAnswerRead)
async def answer_position(
    attempt_id: str,
    body: CheckpointAnswerCreate,
    request: Request,
    session: Session = Depends(get_session),
) -> CheckpointAnswerRead:
    """The first move decides, and it is saved before any engine work.

    A checked answer counts at once. Any other move is saved as not accepted: the
    path's check confirmed that each position's answers hold every move the engine
    rated as good. A fresh search then shows the engine's reply, or rates the move
    as good after all and turns it into a correct answer. Without an engine the
    move stays not accepted.
    """
    # An answer that can end the attempt needs the player's diagnoses for the practice links.
    # The patterns report replays every analysed game, so it is read in the thread pool
    # before the write lock. Only the current position can be answered, so whether this is
    # the last one cannot change before the lock unless the answer turns out stale.
    reader = require_authenticated_player(request, session)
    diagnoses = (
        await run_in_threadpool(_diagnoses, reader, session)
        if _answers_last(attempt_id, reader, session)
        else None
    )
    session.rollback()
    player_id = write_owner(request, session)
    attempt = _owned_attempt(attempt_id, player_id, session)
    pack = _installed(player_id, session)
    if attempt.state == "interrupted" or (
        attempt.state == "open" and attempt.pack_sha256 != pack.sha256
    ):
        raise HTTPException(status_code=409, detail=INTERRUPTED)
    row = _current(attempt, body, session)
    page = _page(row, _document(pack))
    if page is None:
        # Only an imported attempt can hold a position the path does not: it ends as a
        # path update ends one, so the unit can start again.
        attempt.state, attempt.finished_at = "interrupted", _now()
        session.add(attempt)
        session.commit()
        raise HTTPException(status_code=409, detail=NOT_IN_PATH)
    board = chess.Board(page.fen)
    move = chess.Move.from_uci(body.move)
    if move not in board.legal_moves:
        raise HTTPException(status_code=422, detail="This move is illegal in the position")
    now = _now()
    checked = body.move in {answer.move for answer in page.answers}
    _record(attempt, row, body.move, "accepted" if checked else "not_accepted", now, session)
    if checked:
        result = _answer_read(attempt, row, pack, board, None, session, diagnoses)
        session.commit()
        return result
    row_id = row.id
    session.commit()

    sound, reply = False, None
    manager = cast(
        EnginePoolManager | None, getattr(request.app.state, "engine_pool_manager", None)
    )
    if manager is not None:
        try:
            async with asyncio.timeout(JUDGE_TIMEOUT_S):
                sound, reply = await _judge(manager, board, move)
        # An engine that cannot search the position as the check does leaves the saved verdict.
        except (
            TimeoutError,
            ValueError,
            chess.engine.EngineError,
            EngineCapabilityError,
            OSError,
        ):
            sound, reply = False, None
    player_id = write_owner(request, session)
    attempt = _owned_attempt(attempt_id, player_id, session)
    saved = session.get(CheckpointPosition, row_id)
    if saved is None:
        raise RuntimeError("An answered position is never removed while its attempt exists")
    if sound and saved.verdict == "not_accepted":
        saved.verdict = "sound"
        session.add(saved)
        if attempt.state in ("passed", "failed"):
            # This was the last position: decide the attempt again with the move counted.
            finish(attempt, _correct(attempt, session), now)
            session.add(attempt)
        session.flush()
    installed = _installed(player_id, session)
    result = _answer_read(attempt, saved, installed, board, reply, session, diagnoses)
    session.commit()
    return result


def _answers_last(attempt_id: str, player_id: str, session: Session) -> bool:
    """Whether one position of the player's attempt is left to answer."""
    attempt = session.get(CheckpointAttempt, attempt_id)
    if attempt is None or attempt.player_id != player_id or attempt.state != "open":
        return False
    left = session.exec(
        select(CheckpointPosition.id).where(
            CheckpointPosition.attempt_id == attempt.id,
            col(CheckpointPosition.move).is_(None),
        )
    ).all()
    return len(left) == 1


def _record(
    attempt: CheckpointAttempt,
    row: CheckpointPosition,
    move: str,
    verdict: Verdict,
    now: datetime,
    session: Session,
) -> None:
    """Save the answer, then show the next position or decide the attempt."""
    row.answered_at, row.move, row.verdict = now, move, verdict
    session.add(row)
    session.flush()
    following = session.exec(
        select(CheckpointPosition)
        .where(
            CheckpointPosition.attempt_id == attempt.id,
            col(CheckpointPosition.move).is_(None),
        )
        .order_by(col(CheckpointPosition.position))
    ).first()
    if following is not None:
        following.served_at = now
        session.add(following)
    else:
        finish(attempt, _correct(attempt, session), now)
        session.add(attempt)
    session.flush()


def _correct(attempt: CheckpointAttempt, session: Session) -> int:
    return len(
        session.exec(
            select(CheckpointPosition.id).where(
                CheckpointPosition.attempt_id == attempt.id,
                col(CheckpointPosition.verdict).in_(("accepted", "sound")),
            )
        ).all()
    )


def _answer_read(
    attempt: CheckpointAttempt,
    row: CheckpointPosition,
    pack: LessonPack,
    board: chess.Board,
    reply: chess.Move | None,
    session: Session,
    diagnoses: _Diagnoses | None,
) -> CheckpointAnswerRead:
    """The answer and its attempt as this transaction leaves them, read before it commits."""
    move = chess.Move.from_uci(cast(str, row.move))
    verdict = cast(Verdict, row.verdict)
    document = _document(pack) if pack.sha256 == attempt.pack_sha256 else None
    return CheckpointAnswerRead(
        result=_position_read(row, document),
        feedback=(
            NOT_ACCEPTED_ALONE if verdict == "not_accepted" and reply is None else FEEDBACK[verdict]
        ),
        reply=None if reply is None else _san(_after(board, move), reply.uci()),
        attempt=_attempt_read(attempt, pack, session, diagnoses),
    )


def _after(board: chess.Board, move: chess.Move) -> chess.Board:
    after = board.copy(stack=False)
    after.push(move)
    return after
