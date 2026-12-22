"""Read saved practice with its owned, verifiable source; never repair it on read."""

from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import UUID

import chess
from chess_lesson_spec import LessonSpec
from pydantic import ValidationError
from sqlalchemy import select as sql_select
from sqlmodel import Session, col, select

from spot64.chess.analysis.models import EngineAnalysis, PersistedLessonOpportunity
from spot64.chess.boards import board_from
from spot64.chess.games.models import Game
from spot64.chess.positions.models import Position
from spot64.content.models import (
    ContentAttempt,
    ContentItem,
    LessonAttempt,
    StudySession,
    UncountedContentAttempt,
)
from spot64.content.puzzle_runs import PuzzleRun
from spot64.learning.diagnosis.visibility import visible_game_lesson
from spot64.learning.evidence.models import Evidence
from spot64.learning.evidence.support import supports_saved_diagnosis
from spot64.learning.verification.verifier import LessonVerificationError, verify_lesson


def utc_time(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def verified_lesson_answers(
    player_id: str, session: Session, boundary: datetime | None
) -> Iterator[tuple[LessonAttempt, str, str, LessonSpec, EngineAnalysis]]:
    """Yield verified answers with the canonical position and diagnosis, oldest first."""
    rows = session.execute(
        sql_select(
            LessonAttempt,
            StudySession,
            PersistedLessonOpportunity,
            Game,
            Position,
            EngineAnalysis,
        )
        .join(StudySession, col(StudySession.id) == col(LessonAttempt.session_id))
        .join(
            PersistedLessonOpportunity,
            col(PersistedLessonOpportunity.id) == col(LessonAttempt.opportunity_id),
        )
        .join(Game, col(Game.id) == col(PersistedLessonOpportunity.game_id))
        .join(Position, col(Position.id) == col(PersistedLessonOpportunity.source_position_id))
        .join(
            EngineAnalysis,
            col(EngineAnalysis.id) == col(PersistedLessonOpportunity.verification_analysis_id),
        )
        .where(
            col(LessonAttempt.player_id) == player_id,
            col(StudySession.player_id) == player_id,
            col(PersistedLessonOpportunity.player_id) == player_id,
            col(Game.owner_player_id) == player_id,
            col(LessonAttempt.grading_status) == "verified",
            col(LessonAttempt.source_kind) == "persisted_opportunity",
            col(PersistedLessonOpportunity.verification_status) == "verified",
            col(Position.game_id) == col(Game.id),
            col(EngineAnalysis.position_id) == col(Position.id),
        )
        .order_by(col(LessonAttempt.completed_at), col(LessonAttempt.id))
        .execution_options(yield_per=200)
    ).tuples()
    for attempt, study, opportunity, game, position, analysis in rows:
        when = utc_time(attempt.completed_at)
        if (
            (boundary is not None and when < boundary)
            or attempt.lesson_id != str(opportunity.id)
            or attempt.success is None
            or attempt.submitted_move is None
            or not analysis.raw_result
            or when < utc_time(study.started_at)
        ):
            continue
        try:
            spec = visible_game_lesson(opportunity, session, mark_invalid=False)
            if (
                spec is None
                or spec.diagnosis is None
                or spec.verification.status != "verified"
                or spec.source.fen != position.fen
                or not spec.diagnosis.evidence_refs
            ):
                continue
            code = spec.diagnosis.primary
            for reference in spec.diagnosis.evidence_refs:
                proof = session.get(Evidence, reference)
                if proof is None:
                    break
                proof_position = session.get(Position, UUID(proof.position_id))
                proof_analysis = session.get(EngineAnalysis, UUID(proof.engine_analysis_id))
                if (
                    proof_position is None
                    or proof_position.game_id != game.id
                    or proof_analysis is None
                    or proof_analysis.position_id != proof_position.id
                    or not supports_saved_diagnosis(code, proof.payload)
                ):
                    break
            else:
                board = board_from(game.headers.get("FEN"))
                for uci in game.moves:
                    if board.fen() == position.fen:
                        if (
                            "white" if board.turn else "black"
                        ) == game.owner_color and board.parse_uci(uci):
                            yield attempt, board.epd(), code, spec, analysis
                        break
                    board.push_uci(uci)
        except (KeyError, TypeError, ValidationError, ValueError, LessonVerificationError):
            continue


def verified_puzzle_finishes(
    player_id: str, session: Session, boundary: datetime | None
) -> Iterator[tuple[ContentAttempt, PuzzleRun, ContentItem]]:
    """Yield the recorded outcomes of real puzzle runs, oldest first."""
    rows = session.exec(
        select(ContentAttempt, PuzzleRun, ContentItem, StudySession)
        .join(PuzzleRun, col(PuzzleRun.id) == col(ContentAttempt.id))
        .join(ContentItem, col(ContentItem.id) == col(PuzzleRun.item_id))
        .join(StudySession, col(StudySession.id) == col(PuzzleRun.session_id))
        .outerjoin(
            UncountedContentAttempt,
            col(UncountedContentAttempt.attempt_id) == col(ContentAttempt.id),
        )
        .where(
            ContentAttempt.player_id == player_id,
            PuzzleRun.player_id == player_id,
            StudySession.player_id == player_id,
            StudySession.domain == "puzzles",
            ContentItem.domain == "puzzles",
            col(ContentAttempt.completed_at).is_not(None),
            col(PuzzleRun.completed_at).is_not(None),
            col(PuzzleRun.state).in_(("solved", "failed")),
            col(UncountedContentAttempt.attempt_id).is_(None),
        )
        .order_by(col(PuzzleRun.completed_at), col(PuzzleRun.id))
        .execution_options(yield_per=200)
    )
    for attempt, run, item, study in rows:
        if attempt.completed_at is None or run.completed_at is None:
            continue
        when = utc_time(run.completed_at)
        if (
            (boundary is not None and when < boundary)
            or attempt.session_id != run.session_id
            or attempt.item_id != item.id
            or not isinstance(attempt.response_payload, dict)
            or not isinstance(item.payload, dict)
            or not isinstance(run.hint_steps, dict)
            or not isinstance(run.played_moves, list)
            or attempt.response_payload.get("run_id") != run.id
            or attempt.response_payload.get("wrong_attempts") != run.wrong_attempts
            or utc_time(attempt.completed_at) != when
            or utc_time(attempt.started_at) != utc_time(run.started_at)
            or when < max(utc_time(run.started_at), utc_time(study.started_at))
            or attempt.success != (run.state == "solved")
            or attempt.hint_assisted != bool(run.hint_steps)
        ):
            continue
        try:
            lesson = LessonSpec.model_validate(item.payload.get("lesson"))
            if lesson.source.kind != "external" or lesson.verification.status != "source_verified":
                continue
            verify_lesson(lesson)
            line = lesson.interaction.solution
            board = chess.Board(lesson.source.fen)
            for move in run.played_moves:
                board.push_uci(move)
            if board.fen() != run.fen or run.cursor != len(run.played_moves):
                continue
            if run.state == "solved":
                if not (
                    run.cursor % 2 == 1
                    and 0 <= run.wrong_attempts < lesson.interaction.maximum_attempts
                    and run.cursor <= len(line)
                    and (
                        run.played_moves == line
                        or run.played_moves[:-1] == line[: run.cursor - 1]
                        and board.is_checkmate()
                    )
                ):
                    continue
            elif (
                run.wrong_attempts != lesson.interaction.maximum_attempts
                or run.cursor % 2 != 0
                or run.cursor >= len(line)
                or run.played_moves != line[: run.cursor]
            ):
                continue
            if any(
                not index.isdecimal()
                or str(int(index)) != index
                or int(index) % 2
                or int(index) > run.cursor
                or int(index) >= len(line)
                or type(step) is not int
                or not 1 <= step <= 3
                for index, step in run.hint_steps.items()
            ) or run.revision < (run.cursor + 1) // 2 + run.wrong_attempts + len(run.hint_steps):
                continue
        except (KeyError, TypeError, ValidationError, ValueError, LessonVerificationError):
            continue
        yield attempt, run, item
