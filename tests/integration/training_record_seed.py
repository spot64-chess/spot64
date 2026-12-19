"""Players with reviews of every kind, made through the scheduler's own update.

Each review moves its schedule with ``ReviewSchedule.update``, the step every review
path in the app takes, and its attempt row matches what that path records.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import chess
from fastapi.testclient import TestClient
from sqlmodel import Session, col, select

from spot64.content.models import ContentAttempt, ContentItem, LessonAttempt, StudySession
from spot64.content.puzzle_runs import PuzzleRun
from spot64.content.transfer_catalog import TRANSFER_POSITION_CATALOG, seed_transfer_positions
from spot64.learning.evaluation.transfer_measurement import MeasurementPoint, TransferMeasurement
from spot64.learning.exercises.transfer import TransferKind
from spot64.learning.foreign_reviews import ForeignReview, foreign_review_id, foreign_review_time
from spot64.learning.repertoire import (
    Repertoire,
    RepertoireAttempt,
    parse_repertoire_pgn,
    repertoire_item_id,
)
from spot64.learning.scheduling.spaced_repetition import ReviewSchedule
from spot64.learning.sparring import source_item_id
from tests.integration.test_data_lifecycle import (
    authorization_header,
    create_game_records,
    create_player_token,
)
from tests.integration.test_puzzle_lifecycle import puzzle_item
from tests.integration.test_sparring_lifecycle import seed_graph

BASE = datetime(2026, 12, 1, 9, tzinfo=UTC)
START_FEN = chess.STARTING_FEN


@dataclass(frozen=True)
class TrainingSeed:
    player_id: str
    headers: dict[str, str]
    lesson_item: str
    lesson_session: str
    puzzle_item: str
    sparring_item: str
    repertoire_id: UUID
    repertoire_item: str
    transfer_item: str
    pending_transfer_item: str


def _schedule(session: Session, player_id: str, item_id: str, at: datetime) -> ReviewSchedule:
    schedule = session.get(ReviewSchedule, (player_id, item_id))
    if schedule is None:
        schedule = ReviewSchedule(player_id=player_id, item_id=item_id, next_review_at=at)
    return schedule


def review_lesson(
    session: Session,
    player_id: str,
    item_id: str,
    session_id: str,
    *,
    at: datetime,
    success: bool = True,
    hints_used: int = 0,
    elapsed_ms: int = 12_000,
) -> str:
    """A verified lesson attempt on a persisted opportunity and its review."""
    attempt = LessonAttempt(
        session_id=session_id,
        player_id=player_id,
        lesson_id=item_id,
        source_kind="persisted_opportunity",
        opportunity_id=UUID(item_id),
        submitted_move="e2e4",
        elapsed_ms=elapsed_ms,
        hints_used=hints_used,
        success=success,
        grading_status="verified",
        profile_update_result="skipped_no_skill",
        completed_at=at,
    )
    schedule = _schedule(session, player_id, item_id, at)
    observation = schedule.update(
        success,
        at,
        hints_used=hints_used,
        elapsed_ms=elapsed_ms,
        source_kind="lesson",
        source_id=attempt.id,
    )
    session.add_all([attempt, schedule, observation])
    session.commit()
    return attempt.id


def review_puzzle(
    session: Session, player_id: str, item_id: str, *, at: datetime, solved: bool = True
) -> str:
    """A finished puzzle run and its review, as puzzle practice records them."""
    study = StudySession(
        player_id=player_id, domain="puzzles", started_at=at - timedelta(minutes=1)
    )
    session.add(study)
    session.flush()
    # The puzzle's lesson starts after its setup move; its solution is one move.
    board = chess.Board(START_FEN)
    board.push_uci("e2e4")
    if solved:
        board.push_uci("e7e5")
    run = PuzzleRun(
        player_id=player_id,
        item_id=item_id,
        session_id=study.id,
        fen=board.fen(),
        state="solved" if solved else "failed",
        cursor=1 if solved else 0,
        revision=1 if solved else 3,
        wrong_attempts=0 if solved else 3,
        played_moves=["e7e5"] if solved else [],
        hint_steps={},
        started_at=at - timedelta(seconds=40),
        completed_at=at,
    )
    study.completed_at = at
    attempt = ContentAttempt(
        id=run.id,
        session_id=study.id,
        item_id=item_id,
        player_id=player_id,
        started_at=run.started_at,
        completed_at=at,
        success=solved,
        hint_assisted=False,
        response_payload={"run_id": run.id, "wrong_attempts": run.wrong_attempts},
    )
    schedule = _schedule(session, player_id, item_id, at)
    schedule.retired_at = None
    schedule.retirement_reason = None
    schedule.skill_id = None
    observation = schedule.update(
        solved,
        at,
        hints_used=0,
        elapsed_ms=40_000,
        source_kind="puzzle",
        source_id=run.id,
    )
    if solved:
        schedule.retired_at = at
        schedule.retirement_reason = "puzzle_review_passed"
    session.add_all([run, attempt, study, schedule, observation])
    session.commit()
    return run.id


def review_repertoire(
    session: Session,
    player_id: str,
    repertoire_id: UUID,
    node_id: int,
    *,
    at: datetime,
    success: bool = True,
) -> UUID:
    """A repertoire decision and its review."""
    sequence = 1 + len(
        session.exec(
            select(RepertoireAttempt).where(
                col(RepertoireAttempt.player_id) == player_id,
                col(RepertoireAttempt.repertoire_id) == repertoire_id,
                col(RepertoireAttempt.node_id) == node_id,
            )
        ).all()
    )
    attempt = RepertoireAttempt(
        id=uuid4(),
        player_id=player_id,
        repertoire_id=repertoire_id,
        node_id=node_id,
        sequence=sequence,
        submitted_move="e2e4" if success else "d2d4",
        success=success,
        completed_at=at,
    )
    schedule = _schedule(session, player_id, repertoire_item_id(repertoire_id, node_id), at)
    observation = schedule.update(
        success,
        at,
        hints_used=None,
        elapsed_ms=None,
        source_kind="repertoire",
        source_id=str(attempt.id),
    )
    session.add_all([attempt, schedule, observation])
    session.commit()
    return attempt.id


def add_foreign_review(session: Session, player_id: str, card: int, review: int) -> ForeignReview:
    row = ForeignReview(
        id=foreign_review_id(player_id, card, review),
        player_id=player_id,
        source_card_id=card,
        source_review_id=review,
        reviewed_at=foreign_review_time(review),
        source_review_type="review",
        source_grade=3,
        source_interval=10,
        source_previous_interval=4,
        source_factor=2500,
        source_answer_ms=7000,
    )
    session.add(row)
    session.commit()
    return row


def seed_training(client: TestClient, session: Session, player_id: str) -> TrainingSeed:
    """A player with one review of each kind, a scheduled transfer test and a foreign review."""
    headers = authorization_header(create_player_token(client, player_id, player_id))
    lesson_item = str(create_game_records(session, player_id)["lesson_opportunity"])
    study = StudySession(player_id=player_id, domain="lessons", started_at=BASE)
    session.add(study)
    session.add(
        ReviewSchedule(
            player_id=player_id,
            item_id=lesson_item,
            next_review_at=BASE,
            skill_id="tactics.hanging_piece",
        )
    )
    session.commit()
    review_lesson(session, player_id, lesson_item, study.id, at=BASE + timedelta(hours=1))
    # An attempt no review cites stays out of the record.
    session.add(
        LessonAttempt(
            session_id=study.id,
            player_id=player_id,
            lesson_id="opening-mission",
            source_kind="opening_mission",
            elapsed_ms=1000,
            hints_used=0,
            success=True,
            grading_status="verified",
            profile_update_result="skipped_no_skill",
            completed_at=BASE + timedelta(hours=2),
        )
    )

    if session.get(ContentItem, puzzle_item().id) is None:
        session.add(puzzle_item())
        session.commit()
    review_puzzle(session, player_id, puzzle_item().id, at=BASE + timedelta(hours=3))

    sparring = seed_graph(session, player_id, with_observation=True)

    title, pgn, tree = parse_repertoire_pgn("1. e4 e5 *")[0]
    repertoire = Repertoire(
        player_id=player_id, title=title, pgn=pgn, tree=tree.model_dump(), created_at=BASE
    )
    session.add(repertoire)
    session.commit()
    review_repertoire(session, player_id, repertoire.id, 0, at=BASE + timedelta(hours=4))

    # Transfer tests name catalogue positions, which every Spot64 seeds.
    seed_transfer_positions(session)
    transfer_position = TRANSFER_POSITION_CATALOG[0].to_transfer_position().id
    taken = TransferMeasurement(
        cohort_id="training-cohort",
        player_id=player_id,
        skill_id="tactics.hanging_piece",
        measurement_point=MeasurementPoint.IMMEDIATE_POST_TEST,
        source_position_id=transfer_position,
        source_fen=START_FEN,
        target_fen=START_FEN,
        transfer_kind=TransferKind.NEAR,
        scheduled_for=BASE,
        completed_at=BASE + timedelta(hours=5),
        target_move_uci="e2e4",
        succeeded=True,
    )
    pending = TransferMeasurement(
        cohort_id="training-cohort",
        player_id=player_id,
        skill_id="tactics.hanging_piece",
        measurement_point=MeasurementPoint.DELAYED_TEST,
        source_position_id=transfer_position,
        source_fen=START_FEN,
        target_fen=START_FEN,
        transfer_kind=TransferKind.FAR,
        scheduled_for=BASE + timedelta(days=7),
    )
    session.add_all([taken, pending])
    schedule = ReviewSchedule(player_id=player_id, item_id=taken.id, next_review_at=BASE)
    observation = schedule.update(
        True,
        BASE + timedelta(hours=5),
        hints_used=0,
        elapsed_ms=9_000,
        source_kind="transfer",
        source_id=taken.id,
    )
    schedule.retired_at = BASE + timedelta(hours=5)
    schedule.retirement_reason = "transfer_measurement_completed"
    session.add_all(
        [
            schedule,
            observation,
            ReviewSchedule(
                player_id=player_id, item_id=pending.id, next_review_at=BASE + timedelta(days=7)
            ),
        ]
    )
    session.commit()
    add_foreign_review(session, player_id, 1_700_000_000_000, 1_733_000_000_000)

    return TrainingSeed(
        player_id=player_id,
        headers=headers,
        lesson_item=lesson_item,
        lesson_session=study.id,
        puzzle_item=puzzle_item().id,
        sparring_item=source_item_id(sparring.source_review_id, sparring.source_position_id),
        repertoire_id=repertoire.id,
        repertoire_item=repertoire_item_id(repertoire.id, 0),
        transfer_item=taken.id,
        pending_transfer_item=pending.id,
    )
