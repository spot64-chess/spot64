"""Verify a pack with one borrowed engine, without writing trusted learning data.

Format 1 lessons are one line, checked move by move. A format 2 or 3 lesson is
a tree of accepted answers: every move to find in every answer must be among the
engine's sound moves, and each position is analysed once per pack. A format 3
checkpoint position must also accept every sound move, so a test never marks a
good move wrong. A lesson is verified only when all of its answers are, and its
state and every answer's result are written together, so an interrupted check
never leaves a lesson verified with an answer unchecked.
"""

from __future__ import annotations

import asyncio
from typing import Any, Literal
from uuid import UUID

import chess
from sqlalchemy import Engine, update
from sqlmodel import Session, col, select

from spot64.content.validate import validate_solution_line
from spot64.learning.exercises.sound_moves import (
    analyze_lesson_source,
    sound_moves,
    sound_set_status,
)
from spot64.lesson_packs.explanation_check import explanation_problem
from spot64.lesson_packs.models import LessonPack, LessonState, PackLesson, PackState
from spot64.lesson_packs.schema import (
    Answer,
    LessonPage,
    PackLessonDocument,
    UnitLessonPage,
    course_lesson,
    lesson_positions,
    line_positions,
)
from spot64.providers.stockfish.adapter import EngineAdapter
from spot64.providers.stockfish.pool import EnginePoolManager

UNCONFIRMED = "The engine does not confirm this move as a good move"
TOO_MANY_GOOD_MOVES = (
    "Too many good moves for a test: the engine rates more moves as good than it can list"
)
UNSCORED_LINES = (
    "The engine did not score every move it found, so the good moves for a test are unknown"
)
# A position's sound moves, and whether they are all of them.
Confirmed = dict[str, tuple[list[chess.Move], Literal["complete", "unscored", "too_many"]]]


def _also_good(san: str) -> str:
    return f"The engine also rates {san} as good; a checkpoint must accept every good move"


def _reset_lessons(session: Session, pack_id: UUID) -> None:
    # No answer result survives a reset: every answer is unchecked again.
    session.execute(
        update(PackLesson)
        .where(col(PackLesson.pack_id) == pack_id)
        .values(state="pending", failing_ply=None, reason=None, answers=None)
    )


def fail_interrupted_packs(engine: Engine) -> None:
    """Startup never makes a partly verified pack playable, even after a crash."""
    with Session(engine) as session:
        interrupted = session.exec(
            select(LessonPack).where(col(LessonPack.state).in_(("pending", "verifying")))
        ).all()
        for pack in interrupted:
            _reset_lessons(session, pack.id)
            pack.state = "failed"
            pack.reason = "Verification interrupted by restart. Retry to verify this pack."
        session.commit()


def _start_pack(
    engine: Engine, pack_id: UUID
) -> tuple[int, list[tuple[UUID, dict[str, Any]]]] | None:
    with Session(engine) as session:
        pack = session.get(LessonPack, pack_id)
        if pack is None or pack.state != "pending":
            return None
        pack.state = "verifying"
        pack.reason = None
        format_version = pack.format_version
        _reset_lessons(session, pack_id)
        lessons = [
            (lesson.id, dict(lesson.payload))
            for lesson in session.exec(
                select(PackLesson)
                .where(col(PackLesson.pack_id) == pack_id)
                .order_by(col(PackLesson.position))
            ).all()
        ]
        session.commit()
        return format_version, lessons


def _is_verifying(engine: Engine, pack_id: UUID) -> bool:
    with Session(engine) as session:
        pack = session.get(LessonPack, pack_id)
        return pack is not None and pack.state == "verifying"


def _store_result(
    engine: Engine,
    pack_id: UUID,
    lesson_id: UUID,
    state: LessonState,
    failing_ply: int | None = None,
    reason: str | None = None,
    answers: list[dict[str, Any]] | None = None,
) -> bool:
    with Session(engine) as session:
        # Fetch fresh after every engine await. UPDATE only: an uninstall must
        # never be undone by adding a stale, detached object back to the session.
        pack = session.get(LessonPack, pack_id)
        if pack is None or pack.state != "verifying":
            return False
        session.execute(
            update(PackLesson)
            .where(col(PackLesson.id) == lesson_id, col(PackLesson.pack_id) == pack_id)
            .values(state=state, failing_ply=failing_ply, reason=reason, answers=answers)
        )
        session.commit()
        return True


def _finish_pack(
    engine: Engine, pack_id: UUID, state: PackState, reason: str | None = None
) -> None:
    with Session(engine) as session:
        session.execute(
            update(LessonPack)
            .where(col(LessonPack.id) == pack_id, col(LessonPack.state) == "verifying")
            .values(state=state, reason=reason)
        )
        session.commit()


def _line_error(lesson: PackLessonDocument) -> tuple[int | None, str | None]:
    error = validate_solution_line(lesson.fen, lesson.solution)
    if error is not None:
        board = chess.Board(lesson.fen)
        for ply, uci in enumerate(lesson.solution, start=1):
            try:
                move = chess.Move.from_uci(uci)
            except ValueError:
                return ply, error
            if move not in board.legal_moves:
                return ply, error
            board.push(move)
        return None, error
    if len(lesson.solution) % 2 != 1:
        return len(lesson.solution), "Solution line must end on a solver move"
    return None, None


class _Stopped(Exception):
    """The pack left the verifying state, for example by uninstall, mid-lesson."""


def _unmatched(board: chess.Board, uci: str) -> str:
    """Why an answer is not one of the position's moves as a player's move is written."""
    try:
        move = board.parse_uci(uci)
    except ValueError:
        return "This move is illegal in the lesson position"
    # Legal but written another way, such as castling king onto rook (e1h1).
    return f"Write this move as {move.uci()}"


def _result(answer: Answer, failure: tuple[int, str] | None) -> dict[str, Any]:
    if failure is None:
        return {"id": answer.id, "state": "verified", "failing_ply": None, "reason": None}
    return {"id": answer.id, "state": "rejected", "failing_ply": failure[0], "reason": failure[1]}


async def _check_course_lesson(
    engine: Engine,
    pack_id: UUID,
    adapter: EngineAdapter,
    lesson: LessonPage,
    confirmed: Confirmed,
) -> tuple[list[dict[str, Any]], tuple[int | None, str] | None]:
    """One result per answer, in file order, and what else rejects the whole lesson.

    ``confirmed`` caches each position's sound moves. A checkpoint position whose
    answers are all verified is still rejected when the engine rates a move it
    does not accept as good, or rates more moves as good than its search can list.
    A lesson whose explanation states a move or piece no position it describes
    supports is rejected first, with no answer checked.
    """
    # In a thread: a long text about a large tree takes seconds.
    problem = await asyncio.to_thread(
        explanation_problem, lesson_positions(lesson), lesson.explanation
    )
    if problem is not None:
        return [], (None, problem)
    results: list[dict[str, Any]] = []

    async def decide(
        board: chess.Board, answers: list[Answer], ply: int, failure: tuple[int, str] | None
    ) -> None:
        sound: list[chess.Move] = []
        if failure is None and board.is_game_over(claim_draw=False):
            failure = (ply, "The game is already over where a move must be found")
        if failure is None:
            fen = board.fen()
            if fen not in confirmed:
                if not _is_verifying(engine, pack_id):
                    raise _Stopped
                analysis = await analyze_lesson_source(adapter, fen)
                confirmed[fen] = (sound_moves(board, analysis), sound_set_status(board, analysis))
            sound = confirmed[fen][0]
        for answer in answers:
            own = failure
            after = board.copy(stack=False)
            if own is None:
                # Found by its text, as a player's move is matched with an answer.
                move = {legal.uci(): legal for legal in after.legal_moves}.get(answer.move)
                if move is None:
                    own = (ply + 1, _unmatched(after, answer.move))
                elif move not in sound:
                    own = (ply + 1, UNCONFIRMED)
                else:
                    after.push(move)
                    if answer.reply is not None:
                        # Spot64 plays the reply, so any form python-chess reads will do;
                        # a kept file may hold one no board can read (e1e1).
                        try:
                            reply = after.parse_uci(answer.reply)
                        except ValueError:
                            own = (ply + 2, "The opponent's reply is illegal")
                        else:
                            after.push(reply)
            results.append(_result(answer, own))
            if answer.then is not None:
                inherited = None
                if own is not None:
                    inherited = (own[0], f"Follows the rejected answer {answer.id!r}")
                await decide(after, answer.then, ply + 2, inherited)

    start = chess.Board(lesson.fen)
    checkpoint = isinstance(lesson, UnitLessonPage) and lesson.role == "checkpoint"
    await decide(start, lesson.answers, 0, None)
    if not checkpoint or any(result["state"] == "rejected" for result in results):
        return results, None
    sound, status = confirmed[start.fen()]
    if status != "complete":
        return results, (1, TOO_MANY_GOOD_MOVES if status == "too_many" else UNSCORED_LINES)
    accepted = {answer.move for answer in lesson.answers}
    missing = [move for move in sound if move.uci() not in accepted]
    if missing:
        return results, (1, _also_good(start.san(missing[0])))
    return results, None


async def verify_pack(engine: Engine, pack_id: UUID, manager: EnginePoolManager | None) -> None:
    """Caller serializes pack jobs; no DB session is retained across an await.

    The public batch_adapter facade leases per search, so acquire the underlying
    batch pool once instead: MultiPV widening and every solver ply share one
    borrowed engine while all other batch engines remain available to analysis.
    """
    started = _start_pack(engine, pack_id)
    if started is None:
        return
    format_version, lessons = started
    if manager is None:
        _finish_pack(engine, pack_id, "unavailable", "Verification unavailable: no engine pool.")
        return
    acquired = False
    try:
        async with manager.batch_pool.acquire() as adapter:
            acquired = True
            confirmed: Confirmed = {}
            for lesson_id, payload in lessons:
                if not _is_verifying(engine, pack_id):
                    return
                if format_version != 1:
                    page = course_lesson(payload, format_version)
                    try:
                        answers, failure = await _check_course_lesson(
                            engine, pack_id, adapter, page, confirmed
                        )
                    except _Stopped:
                        return
                    rejected = next((a for a in answers if a["state"] == "rejected"), None)
                    if rejected is not None:
                        failure = (rejected["failing_ply"], rejected["reason"])
                    if not _store_result(
                        engine,
                        pack_id,
                        lesson_id,
                        "verified" if failure is None else "rejected",
                        None if failure is None else failure[0],
                        None if failure is None else failure[1],
                        answers,
                    ):
                        return
                    continue
                lesson = PackLessonDocument.model_validate(payload)
                failing_ply, reason = _line_error(lesson)
                if reason is None:
                    positions = line_positions(lesson.fen, lesson.solution)
                    reason = await asyncio.to_thread(
                        explanation_problem, positions, lesson.explanation
                    )
                if reason is not None:
                    if not _store_result(
                        engine, pack_id, lesson_id, "rejected", failing_ply, reason
                    ):
                        return
                    continue
                board = chess.Board(lesson.fen)
                for ply, uci in enumerate(lesson.solution):
                    move = chess.Move.from_uci(uci)
                    if ply % 2 == 0:
                        if not _is_verifying(engine, pack_id):
                            return
                        analysis = await analyze_lesson_source(adapter, board.fen())
                        if move not in sound_moves(board, analysis):
                            failing_ply = ply + 1
                            reason = UNCONFIRMED
                            break
                    board.push(move)
                if not _store_result(
                    engine,
                    pack_id,
                    lesson_id,
                    "verified" if reason is None else "rejected",
                    failing_ply,
                    reason,
                ):
                    return
        _finish_pack(engine, pack_id, "verified")
    except asyncio.CancelledError:
        _finish_pack(engine, pack_id, "failed", "Verification interrupted. Retry this pack.")
        raise
    except Exception as error:
        state: PackState = "unavailable" if not acquired else "failed"
        label = "Verification unavailable" if state == "unavailable" else "Verification failed"
        _finish_pack(engine, pack_id, state, f"{label}: {type(error).__name__}: {error}"[:2000])
