from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import chess
import pytest
from chess_lesson_spec import LessonSpec, check_lesson
from fastapi import Request
from fastapi.testclient import TestClient
from sqlmodel import Session, select

import spot64.api.learning as learning_api
from spot64.api.models import Player, PlayerCredential, PlayerProfile, issue_player_token
from spot64.chess.analysis.models import EngineAnalysis, GameMoveReview, PersistedLessonOpportunity
from spot64.chess.analysis.review import stage_game_review
from spot64.chess.games.models import Game
from spot64.chess.positions.models import Position
from spot64.content.models import LessonAttempt, StudySession
from spot64.content.transfer_catalog import seed_transfer_positions
from spot64.learning.evaluation.transfer_measurement import (
    MeasurementPoint,
    TransferMeasurement,
    assign_production_transfer_measurements,
    due_transfer_measurements,
)
from spot64.learning.evidence.composer import DIAGNOSIS_RULE_VERSION
from spot64.learning.evidence.models import Evidence
from spot64.learning.exercises.transfer import TransferKind
from spot64.learning.profiling.models import SkillState
from spot64.learning.scheduling.spaced_repetition import ReviewSchedule, ScheduleReviewObservation
from spot64.learning.verification.verifier import LessonVerificationError, verify_lesson
from spot64.providers.engine import tablebase
from tests.integration.test_habit_archive import PLAYER as ARCHIVE_PLAYER
from tests.integration.test_habit_archive import _delete, _export, _register


def lesson_spec() -> dict[str, object]:
    return {
        "schema_version": "0.2.0",
        "lesson_id": "generated-lesson",
        "source": {
            "kind": "custom",
            "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        },
        "diagnosis": {"primary": "threat_processing.missed_capture", "confidence": 1.0},
        "objective": {"type": "find_best_move", "instruction": "Play e4."},
        "interaction": {
            "input": "click",
            "maximum_attempts": 3,
            "accepted_moves": [{"san": "e4"}],
        },
        "verification": {"status": "verified", "engine": "test"},
        "hints": [],
        "explanation": {"text": "Develop the centre."},
    }


def create_persisted_lesson(
    db_session: Session, player_id: str, **lesson_metadata: str
) -> PersistedLessonOpportunity:
    game = Game(pgn="", owner_player_id=player_id)
    db_session.add(game)
    db_session.flush()
    source_position = Position(
        game_id=game.id,
        fen="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        side_to_move="w",
        canonical_id="initial",
    )
    db_session.add(source_position)
    db_session.flush()
    evidence_id = f"lesson-proof-{source_position.id}"
    spec = lesson_spec()
    spec["diagnosis"] = {
        "primary": "threat_processing.missed_capture",
        "confidence": 1.0,
        "evidence_refs": [evidence_id],
    }
    db_session.add(
        Evidence(
            evidence_id=evidence_id,
            kind="missed_opportunity",
            position_id=str(source_position.id),
            engine_analysis_id="lesson-analysis",
            claim="Lesson-serving diagnosis fixture",
            payload={"diagnosis_rule_version": DIAGNOSIS_RULE_VERSION},
        )
    )
    opportunity = PersistedLessonOpportunity(
        game_id=game.id,
        source_position_id=source_position.id,
        player_id=player_id,
        lesson_spec=spec,
        **lesson_metadata,
    )
    db_session.add(opportunity)
    db_session.flush()
    db_session.add(
        ReviewSchedule(
            player_id=player_id,
            item_id=str(opportunity.id),
            skill_id="threat_processing.missed_capture",
            next_review_at=datetime.now(UTC),
        )
    )
    db_session.commit()
    return opportunity


def create_study_session(db_session: Session, player_id: str) -> StudySession:
    study_session = StudySession(player_id=player_id, domain="daily_training")
    db_session.add(study_session)
    db_session.commit()
    return study_session


def authorize(client: TestClient, db_session: Session, player_id: str) -> None:
    token, token_hash = issue_player_token()
    db_session.add(PlayerCredential(player_id=player_id, token_hash=token_hash))
    db_session.commit()
    client.headers["Authorization"] = f"Bearer {token}"


@pytest.mark.parametrize("schema_version", ["0.1.0", "0.2.0"])
@pytest.mark.parametrize("elapsed_ms,expected_rating", [(4200, 4), (30_001, 3)])
def test_served_session_and_verified_lesson_attempt_update_profile_and_schedule(
    client: TestClient,
    db_session: Session,
    schema_version: str,
    elapsed_ms: int,
    expected_rating: int,
) -> None:
    player_id = "lesson-player"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    opportunity = create_persisted_lesson(db_session, player_id)
    opportunity.lesson_spec = {**opportunity.lesson_spec, "schema_version": schema_version}
    db_session.add(opportunity)
    db_session.commit()
    authorize(client, db_session, player_id)

    served = client.get(f"/v1/learning/session?player_id={player_id}")
    assert served.status_code == 200
    served_session_id = served.json()["session_id"]
    assert db_session.get(StudySession, served_session_id) is not None
    assert [lesson["lesson_id"] for lesson in served.json()["lessons"]] == [str(opportunity.id)]
    # The fixture game has no owner colour or move review, so it names no game move.
    assert served.json()["contexts"] == {}

    response = client.post(
        "/v1/learning/lesson-attempts",
        json={
            "session_id": served_session_id,
            "lesson_id": str(opportunity.id),
            "source_kind": "persisted_opportunity",
            "submitted_move": "e2e4",
            "elapsed_ms": elapsed_ms,
            "hints_used": 0,
        },
    )
    assert response.status_code == 200
    assert response.json() == {
        "id": response.json()["id"],
        "success": True,
        "grading_status": "verified",
        "profile_update_result": "applied",
        "attempts_used": 1,
        "judged_by": "engine",
        "reply_uci": "e7e5",
    }

    attempt = db_session.get(LessonAttempt, response.json()["id"])
    assert attempt is not None
    assert attempt.session_id == served_session_id
    assert attempt.opportunity_id == opportunity.id
    schedule = db_session.get(ReviewSchedule, (player_id, str(opportunity.id)))
    assert schedule is not None
    assert schedule.last_reviewed_at is not None
    observation = db_session.exec(
        select(ScheduleReviewObservation).where(
            ScheduleReviewObservation.source_id == str(attempt.id)
        )
    ).one()
    assert observation.source_kind == "lesson"
    assert observation.success is True
    assert observation.hints_used == 0
    assert observation.elapsed_ms == elapsed_ms
    assert observation.rating == expected_rating
    assert observation.input_provenance == "app_reported"
    skill = db_session.get(SkillState, (player_id, "threat_processing.missed_capture"))
    assert skill is not None
    assert skill.alpha == skill.prior_alpha + 1.0


@pytest.mark.parametrize("recorded_outcome", [False, True])
def test_game_learning_opportunity_serves_owned_context_for_verified_attempt(
    client: TestClient, db_session: Session, recorded_outcome: bool
) -> None:
    player_id = "game-learning-player"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    metadata = (
        {
            "explanation_outcome": "rejected",
            "explanation_model": "ollama/lesson-fixture",
            "explanation_reason": "unrecognised_claim",
        }
        if recorded_outcome
        else {}
    )
    opportunity = create_persisted_lesson(db_session, player_id, **metadata)
    authorize(client, db_session, player_id)

    served = client.get(
        f"/v1/games/{opportunity.game_id}/learning-opportunities?player_id={player_id}"
    )

    assert served.status_code == 200
    served_session_id = served.json()["session_id"]
    [served_lesson] = served.json()["lessons"]
    assert served_lesson["lesson_id"] == str(opportunity.id)
    assert "explanation_outcome" not in served_lesson
    assert served.json()["explanation_outcomes"] == (
        {
            str(opportunity.id): {
                "kind": "rejected",
                "model": "ollama/lesson-fixture",
                "reason": "unrecognised_claim",
            }
        }
        if recorded_outcome
        else {}
    )
    study_session = db_session.get(StudySession, served_session_id)
    assert study_session is not None
    assert study_session.player_id == player_id
    assert study_session.domain == f"game_analysis:{opportunity.game_id}"
    repeated = client.get(
        f"/v1/games/{opportunity.game_id}/learning-opportunities?player_id={player_id}"
    )
    assert repeated.status_code == 200
    assert repeated.json()["session_id"] == served_session_id

    study_sessions = db_session.exec(
        select(StudySession).where(StudySession.player_id == player_id)
    ).all()
    assert [session.id for session in study_sessions] == [served_session_id]
    training = client.get("/v1/learning/session", params={"player_id": player_id})
    assert training.status_code == 200
    assert [lesson["lesson_id"] for lesson in training.json()["lessons"]] == [str(opportunity.id)]
    assert training.json()["explanation_outcomes"] == served.json()["explanation_outcomes"]
    recorded = client.post(
        "/v1/learning/lesson-attempts",
        json={
            "session_id": served_session_id,
            "lesson_id": str(opportunity.id),
            "source_kind": "persisted_opportunity",
            "submitted_move": "e2e4",
            "elapsed_ms": 4200,
            "hints_used": 0,
        },
    )

    assert recorded.status_code == 200
    assert recorded.json()["grading_status"] == "verified"
    attempt = db_session.get(LessonAttempt, recorded.json()["id"])
    assert attempt is not None
    assert attempt.session_id == served_session_id
    assert attempt.opportunity_id == opportunity.id


def test_game_learning_opportunities_require_authentication_before_ownership(
    client: TestClient, db_session: Session
) -> None:
    owner_id = "protected-game-owner"
    other_player_id = "other-game-player"
    db_session.add(Player(id=owner_id))
    db_session.add(Player(id=other_player_id))
    db_session.add(PlayerProfile(player_id=owner_id, rating=1500))
    db_session.commit()
    opportunity = create_persisted_lesson(db_session, owner_id)

    missing_token_response = client.get(
        f"/v1/games/{opportunity.game_id}/learning-opportunities?player_id={owner_id}"
    )

    authorize(client, db_session, other_player_id)
    wrong_token_response = client.get(
        f"/v1/games/{opportunity.game_id}/learning-opportunities?player_id={owner_id}"
    )
    unowned_game_response = client.get(
        f"/v1/games/{opportunity.game_id}/learning-opportunities?player_id={other_player_id}"
    )

    assert missing_token_response.status_code == 401
    assert wrong_token_response.status_code == 403
    assert unowned_game_response.status_code == 404
    assert (
        db_session.exec(select(StudySession).where(StudySession.player_id == owner_id)).all() == []
    )


def test_empty_game_learning_opportunities_do_not_create_a_study_session(
    client: TestClient, db_session: Session
) -> None:
    player_id = "empty-game-learning-player"
    db_session.add(Player(id=player_id))
    game = Game(pgn="", owner_player_id=player_id)
    db_session.add(game)
    db_session.commit()
    authorize(client, db_session, player_id)

    response = client.get(f"/v1/games/{game.id}/learning-opportunities?player_id={player_id}")

    assert response.status_code == 200
    assert response.json() == {
        "session_id": None,
        "lessons": [],
        "explanation_outcomes": {},
        "explanation_sentences": {},
        "next_cursor": None,
        "skill_names": {},
    }
    assert (
        db_session.exec(select(StudySession).where(StudySession.player_id == player_id)).all() == []
    )


def test_served_session_without_owned_opportunities_is_explicitly_empty(
    client: TestClient, db_session: Session
) -> None:
    player_id = "no-eligible-lessons-player"
    db_session.add(Player(id=player_id))
    db_session.commit()
    authorize(client, db_session, player_id)

    response = client.get(f"/v1/learning/session?player_id={player_id}")

    assert response.status_code == 200
    assert response.json()["lessons"] == []
    assert db_session.get(StudySession, response.json()["session_id"]) is not None


def test_training_session_rejects_missing_and_wrong_player_tokens(
    client: TestClient, db_session: Session
) -> None:
    owner_id = "protected-training-owner"
    other_player_id = "wrong-training-player"
    db_session.add(Player(id=owner_id))
    db_session.add(Player(id=other_player_id))
    db_session.commit()

    authorize(client, db_session, owner_id)
    client.headers.pop("Authorization")
    missing_token_response = client.get(f"/v1/learning/session?player_id={owner_id}")

    authorize(client, db_session, other_player_id)
    wrong_token_response = client.get(f"/v1/learning/session?player_id={owner_id}")

    assert missing_token_response.status_code == 401
    assert wrong_token_response.status_code == 403
    assert (
        db_session.exec(select(StudySession).where(StudySession.player_id == owner_id)).all() == []
    )


def test_scheduleless_opportunities_are_not_served(client: TestClient, db_session: Session) -> None:
    player_id = "scheduleless-player"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    game = Game(pgn="", owner_player_id=player_id)
    db_session.add(game)
    db_session.flush()
    source_position = Position(
        game_id=game.id,
        fen="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        side_to_move="w",
        canonical_id="initial",
    )
    db_session.add(source_position)
    db_session.flush()
    db_session.add(
        PersistedLessonOpportunity(
            game_id=game.id,
            source_position_id=source_position.id,
            player_id=player_id,
            lesson_spec=lesson_spec(),
        )
    )
    db_session.commit()
    authorize(client, db_session, player_id)

    daily_response = client.get(f"/v1/learning/session?player_id={player_id}")
    game_response = client.get(f"/v1/games/{game.id}/learning-opportunities?player_id={player_id}")

    assert daily_response.status_code == 200
    assert daily_response.json()["lessons"] == []
    assert db_session.get(StudySession, daily_response.json()["session_id"]) is not None
    assert game_response.status_code == 200
    assert game_response.json()["lessons"] == []
    assert game_response.json()["session_id"] is None


def test_persisted_attempt_records_a_legal_format_illegal_move(
    client: TestClient, db_session: Session
) -> None:
    player_id = "illegal-move-player"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    opportunity = create_persisted_lesson(db_session, player_id)
    study_session = create_study_session(db_session, player_id)
    authorize(client, db_session, player_id)

    response = client.post(
        "/v1/learning/lesson-attempts",
        json={
            "session_id": study_session.id,
            "lesson_id": str(opportunity.id),
            "source_kind": "persisted_opportunity",
            "submitted_move": "a3a4",
            "elapsed_ms": 1,
            "hints_used": 0,
        },
    )

    assert response.status_code == 200
    assert response.json()["success"] is False
    attempts = db_session.exec(
        select(LessonAttempt).where(LessonAttempt.session_id == study_session.id)
    ).all()
    assert len(attempts) == 1
    assert attempts[0].success is False


def test_persisted_attempt_rejects_static_or_unowned_lesson_ids(
    client: TestClient, db_session: Session
) -> None:
    player_id = "attempt-owner"
    other_player_id = "other-attempt-owner"
    db_session.add(Player(id=player_id))
    db_session.add(Player(id=other_player_id))
    db_session.commit()
    authorize(client, db_session, player_id)
    study_session = create_study_session(db_session, player_id)
    other_opportunity = create_persisted_lesson(db_session, other_player_id)

    static_id_response = client.post(
        "/v1/learning/lesson-attempts",
        json={
            "session_id": study_session.id,
            "lesson_id": "morphy-opera-1858_opera-open-lines",
            "source_kind": "persisted_opportunity",
            "submitted_move": "e2e4",
            "elapsed_ms": 1,
            "hints_used": 0,
        },
    )
    unowned_id_response = client.post(
        "/v1/learning/lesson-attempts",
        json={
            "session_id": study_session.id,
            "lesson_id": str(other_opportunity.id),
            "source_kind": "persisted_opportunity",
            "submitted_move": "e2e4",
            "elapsed_ms": 1,
            "hints_used": 0,
        },
    )
    removed_source_response = client.post(
        "/v1/learning/lesson-attempts",
        json={
            "session_id": study_session.id,
            "lesson_id": str(other_opportunity.id),
            "source_kind": "critical_moment",
            "submitted_move": "e2e4",
            "elapsed_ms": 1,
            "hints_used": 0,
        },
    )

    assert static_id_response.status_code == 422
    assert unowned_id_response.status_code == 404
    assert removed_source_response.status_code == 422


def test_lesson_attempt_rejects_missing_and_wrong_player_tokens(
    client: TestClient, db_session: Session
) -> None:
    owner_id = "protected-attempt-owner"
    other_player_id = "wrong-attempt-player"
    db_session.add(Player(id=owner_id))
    db_session.add(Player(id=other_player_id))
    db_session.commit()
    study_session = create_study_session(db_session, owner_id)
    attempt_payload = {
        "session_id": study_session.id,
        "lesson_id": "not-reached-without-an-owner-token",
        "source_kind": "persisted_opportunity",
        "submitted_move": "e2e4",
        "elapsed_ms": 1,
        "hints_used": 0,
    }

    authorize(client, db_session, owner_id)
    client.headers.pop("Authorization")
    missing_token_response = client.post("/v1/learning/lesson-attempts", json=attempt_payload)
    unknown_session_response = client.post(
        "/v1/learning/lesson-attempts",
        json={**attempt_payload, "session_id": "unknown-study-session"},
        headers={"Authorization": "Bearer unregistered-token"},
    )

    authorize(client, db_session, other_player_id)
    wrong_token_response = client.post("/v1/learning/lesson-attempts", json=attempt_payload)

    assert missing_token_response.status_code == 401
    assert unknown_session_response.status_code == 401
    assert wrong_token_response.status_code == 404
    assert (
        db_session.exec(
            select(LessonAttempt).where(LessonAttempt.session_id == study_session.id)
        ).all()
        == []
    )


def test_wrong_attempt_is_recorded_and_reveals_failure_state(
    client: TestClient, db_session: Session
) -> None:
    player_id = "wrong-move-player"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    opportunity = create_persisted_lesson(db_session, player_id)
    study_session = create_study_session(db_session, player_id)
    authorize(client, db_session, player_id)

    attempt_payload = {
        "session_id": study_session.id,
        "lesson_id": str(opportunity.id),
        "source_kind": "persisted_opportunity",
        "submitted_move": "d2d4",
        "elapsed_ms": 900,
        "hints_used": 1,
    }
    for _ in range(3):
        response = client.post("/v1/learning/lesson-attempts", json=attempt_payload)
        assert response.status_code == 200
        assert response.json()["success"] is False

    exhausted_response = client.post("/v1/learning/lesson-attempts", json=attempt_payload)
    assert exhausted_response.status_code == 409
    reloaded_study_session = create_study_session(db_session, player_id)
    reloaded_payload = {**attempt_payload, "session_id": reloaded_study_session.id}
    assert client.post("/v1/learning/lesson-attempts", json=reloaded_payload).status_code == 409
    attempts = db_session.exec(
        select(LessonAttempt)
        .where(LessonAttempt.session_id == study_session.id)
        .where(LessonAttempt.opportunity_id == opportunity.id)
    ).all()
    assert len(attempts) == 3
    assert all(attempt.success is False for attempt in attempts)
    skill = db_session.get(SkillState, (player_id, "threat_processing.missed_capture"))
    assert skill is not None
    assert skill.beta == pytest.approx(skill.prior_beta + 3.0)


def test_retired_skill_attempt_is_retained_without_reactivation(
    client: TestClient, db_session: Session
) -> None:
    player_id = "retired-player"
    now = datetime.now(UTC)
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.add(
        SkillState(
            player_id=player_id,
            concept_code="threat_processing.missed_capture",
            retired_at=now,
            retirement_reason="taxonomy retired",
        )
    )
    db_session.commit()
    opportunity = create_persisted_lesson(db_session, player_id)
    schedule = db_session.get(ReviewSchedule, (player_id, str(opportunity.id)))
    assert schedule is not None
    schedule.retired_at = now
    schedule.retirement_reason = "taxonomy retired"
    db_session.add(schedule)
    db_session.commit()
    study_session = create_study_session(db_session, player_id)
    authorize(client, db_session, player_id)

    response = client.post(
        "/v1/learning/lesson-attempts",
        json={
            "session_id": study_session.id,
            "lesson_id": str(opportunity.id),
            "source_kind": "persisted_opportunity",
            "submitted_move": "e2e4",
            "elapsed_ms": 900,
            "hints_used": 0,
        },
    )
    assert response.status_code == 200
    assert response.json()["profile_update_result"] == "skipped_retired"
    retired_skill = db_session.get(SkillState, (player_id, "threat_processing.missed_capture"))
    assert retired_skill is not None
    assert retired_skill.retired_at is not None


def test_opening_mission_is_recorded_as_ungraded_attempt(
    client: TestClient, db_session: Session
) -> None:
    player_id = "opening-player"
    db_session.add(Player(id=player_id))
    db_session.commit()
    authorize(client, db_session, player_id)
    study_session = create_study_session(db_session, player_id)

    response = client.post(
        "/v1/learning/lesson-attempts",
        json={
            "session_id": study_session.id,
            "lesson_id": "opening-mission:italian:minor-pieces",
            "source_kind": "opening_mission",
            "submitted_move": "e2e4",
            "elapsed_ms": 500,
            "hints_used": 0,
        },
    )
    assert response.status_code == 200
    assert response.json()["success"] is None
    assert response.json()["grading_status"] == "ungraded"
    attempt = db_session.get(LessonAttempt, response.json()["id"])
    assert attempt is not None
    assert attempt.profile_update_result == "not_applicable"
    assert db_session.exec(select(SkillState).where(SkillState.player_id == player_id)).all() == []


def test_transfer_measurement_is_served_completed_and_reported(
    client: TestClient, db_session: Session
) -> None:
    player_id = "transfer-player"
    skill_id = "tactics.pin"
    now = datetime.now(UTC)
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1300))
    db_session.commit()
    seed_transfer_positions(db_session)
    assign_production_transfer_measurements(
        db_session,
        player_id=player_id,
        skill_id=skill_id,
        target_difficulty=1300,
        now=now,
    )
    measurement = due_transfer_measurements(db_session, player_id=player_id, now=now)[0]
    assert measurement.target_move_uci is not None
    authorize(client, db_session, player_id)

    served = client.get(f"/v1/learning/session?player_id={player_id}")

    assert served.status_code == 200
    assert str(measurement.id) in {lesson["lesson_id"] for lesson in served.json()["lessons"]}
    for lesson in served.json()["lessons"]:
        assert lesson["schema_version"] == "1.0.0"
        assert check_lesson(lesson) == []
    served_transfer = next(
        lesson for lesson in served.json()["lessons"] if lesson["lesson_id"] == str(measurement.id)
    )
    assert served_transfer["verification"]["status"] == "unverified"
    assert served_transfer["verification"]["engine"] == "transfer_catalog"
    completed = client.post(
        "/v1/learning/lesson-attempts",
        json={
            "session_id": served.json()["session_id"],
            "lesson_id": str(measurement.id),
            "source_kind": "transfer_measurement",
            "submitted_move": measurement.target_move_uci,
            "elapsed_ms": 1000,
            "hints_used": 0,
        },
    )

    assert completed.status_code == 200
    assert completed.json()["success"] is True
    post_tests = list(
        db_session.exec(
            select(TransferMeasurement)
            .where(TransferMeasurement.player_id == player_id)
            .where(TransferMeasurement.skill_id == skill_id)
            .where(TransferMeasurement.measurement_point != MeasurementPoint.PRE_TEST)
        )
    )
    assert len(post_tests) == 2
    assert all(post_test.scheduled_for is not None for post_test in post_tests)
    assert (
        len(due_transfer_measurements(db_session, player_id=player_id, now=datetime.now(UTC))) == 1
    )
    repeated = client.post(
        "/v1/learning/lesson-attempts",
        json={
            "session_id": served.json()["session_id"],
            "lesson_id": str(measurement.id),
            "source_kind": "transfer_measurement",
            "submitted_move": measurement.target_move_uci,
            "elapsed_ms": 1000,
            "hints_used": 0,
        },
    )
    assert repeated.status_code == 409
    report = client.get(f"/v1/learning/transfer-report?player_id={player_id}&skill_id={skill_id}")
    assert report.status_code == 200
    pre_test = next(
        item for item in report.json()["measurements"] if item["measurement_point"] == "pre_test"
    )
    assert pre_test == {
        "measurement_point": "pre_test",
        "assigned_count": 1,
        "completed_count": 1,
        "successful_count": 1,
        "success_rate": 1.0,
    }


def test_mastered_lesson_without_catalog_positions_still_records_attempt(
    client: TestClient, db_session: Session
) -> None:
    player_id = "mastery-player"
    skill_id = "tactics.overloaded_defender"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1300))
    db_session.commit()
    opportunity = create_persisted_lesson(db_session, player_id)
    schedule = db_session.get(ReviewSchedule, (player_id, str(opportunity.id)))
    assert schedule is not None
    schedule.skill_id = skill_id
    opportunity.verification_status = "verified"
    db_session.add(
        SkillState(
            player_id=player_id,
            concept_code=skill_id,
            alpha=8.0,
            beta=1.0,
        )
    )
    db_session.add_all((schedule, opportunity))
    db_session.commit()
    authorize(client, db_session, player_id)
    study_session = create_study_session(db_session, player_id)

    recorded = client.post(
        "/v1/learning/lesson-attempts",
        json={
            "session_id": study_session.id,
            "lesson_id": str(opportunity.id),
            "source_kind": "persisted_opportunity",
            "submitted_move": "e2e4",
            "elapsed_ms": 1000,
            "hints_used": 0,
        },
    )

    assert recorded.status_code == 200
    assert db_session.get(LessonAttempt, recorded.json()["id"]) is not None


def test_session_limits_due_transfer_measurements_to_session_capacity(
    client: TestClient, db_session: Session
) -> None:
    player_id = "transfer-capacity-player"
    now = datetime.now(UTC)
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1300))
    db_session.commit()
    seed_transfer_positions(db_session)
    assigned = (
        *assign_production_transfer_measurements(
            db_session,
            player_id=player_id,
            skill_id="tactics.fork.knight",
            target_difficulty=1300,
            now=now,
        ),
        *assign_production_transfer_measurements(
            db_session,
            player_id=player_id,
            skill_id="tactics.pin",
            target_difficulty=1300,
            now=now,
        ),
    )
    for measurement in assigned:
        measurement.scheduled_for = now
        if db_session.get(ReviewSchedule, (player_id, measurement.id)) is None:
            db_session.add(
                ReviewSchedule(
                    player_id=player_id,
                    item_id=measurement.id,
                    next_review_at=now,
                )
            )
    legacy_measurement = TransferMeasurement(
        id="legacy-transfer-slot",
        cohort_id="legacy-cohort",
        player_id=player_id,
        skill_id="tactics.pin",
        measurement_point=MeasurementPoint.PRE_TEST,
        source_position_id="legacy-source",
        source_fen="4k3/8/2n5/1B6/8/8/P6P/7K w - - 0 1",
        target_fen="4k3/8/2n5/1B6/8/8/P6P/7K w - - 0 1",
        transfer_kind=TransferKind.NEAR,
        scheduled_for=datetime(2020, 1, 1, tzinfo=UTC),
    )
    db_session.add(legacy_measurement)
    db_session.add(
        ReviewSchedule(
            player_id=player_id,
            item_id=legacy_measurement.id,
            next_review_at=legacy_measurement.scheduled_for,
        )
    )
    db_session.commit()
    authorize(client, db_session, player_id)

    served = client.get(f"/v1/learning/session?player_id={player_id}")

    assert served.status_code == 200
    assert len(served.json()["lessons"]) == 5


def test_session_skips_unplayable_legacy_transfer_measurements(
    client: TestClient, db_session: Session
) -> None:
    player_id = "legacy-transfer-player"
    measurement_id = "legacy-transfer-measurement"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1300))
    db_session.add(
        TransferMeasurement(
            id=measurement_id,
            cohort_id="legacy-cohort",
            player_id=player_id,
            skill_id="tactics.pin",
            measurement_point=MeasurementPoint.PRE_TEST,
            source_position_id="legacy-source",
            source_fen="4k3/8/2n5/1B6/8/8/P6P/7K w - - 0 1",
            target_fen="4k3/8/2n5/1B6/8/8/P6P/7K w - - 0 1",
            transfer_kind=TransferKind.NEAR,
            scheduled_for=datetime.now(UTC),
        )
    )
    db_session.add(
        ReviewSchedule(
            player_id=player_id,
            item_id=measurement_id,
            next_review_at=datetime.now(UTC),
        )
    )
    db_session.commit()
    authorize(client, db_session, player_id)

    served = client.get(f"/v1/learning/session?player_id={player_id}")
    missing_report = client.get(
        f"/v1/learning/transfer-report?player_id={player_id}&skill_id=tactics.fork"
    )

    assert served.status_code == 200
    assert served.json()["lessons"] == []
    assert db_session.get(TransferMeasurement, measurement_id) is not None
    assert missing_report.status_code == 404


@pytest.mark.parametrize("fallback", [False, True])
def test_non_best_sound_attempt_records_success_and_updates_profile(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch, fallback: bool
) -> None:
    player_id = "sound-alternative-player"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    opportunity = create_persisted_lesson(db_session, player_id)
    recorded = json.loads(
        (Path(__file__).parents[1] / "fixtures" / "source_multipv.json").read_text()
    )
    source = db_session.get(Position, opportunity.source_position_id)
    assert source is not None
    source.fen = recorded["fen"]
    source.side_to_move = "b"
    source.canonical_id = chess.Board(recorded["fen"]).epd()
    db_session.add(source)
    calls: list[int] = []

    async def source_analysis(_self: object, fen: str, **limits: int) -> EngineAnalysis:
        assert fen == recorded["fen"]
        assert limits["nodes"] == 100_000
        calls.append(limits["multipv"])
        return EngineAnalysis(
            position_id=source.id,
            raw_result=recorded["searches"][str(limits["multipv"])]["raw_result"],
        )

    monkeypatch.setattr(learning_api.StockfishAdapter, "analyze_position", source_analysis)
    if not fallback:
        analysis = EngineAnalysis(
            position_id=source.id, raw_result=recorded["searches"]["4"]["raw_result"]
        )
        db_session.add(analysis)
        opportunity.verification_analysis_id = analysis.id
    spec = dict(opportunity.lesson_spec)
    spec["source"] = {"kind": "player_game", "fen": recorded["fen"]}
    spec["interaction"] = {
        "input": "move",
        "maximum_attempts": 3,
        "accepted_moves": [{"san": "Na5"}, {"san": "O-O-O"}],
    }
    opportunity.lesson_spec = spec
    db_session.add(opportunity)
    db_session.commit()
    authorize(client, db_session, player_id)

    served = client.get(f"/v1/learning/session?player_id={player_id}")
    assert served.status_code == 200
    assert [
        move["san"] for move in served.json()["lessons"][0]["interaction"]["accepted_moves"]
    ] == ["Na5", "O-O-O"]
    assert calls == ([2, 4] if fallback else [])
    response = client.post(
        "/v1/learning/lesson-attempts",
        json={
            "session_id": served.json()["session_id"],
            "lesson_id": str(opportunity.id),
            "source_kind": "persisted_opportunity",
            "submitted_move": "e8c8",
            "elapsed_ms": 4200,
            "hints_used": 0,
        },
    )
    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["profile_update_result"] == "applied"
    attempt = db_session.get(LessonAttempt, response.json()["id"])
    assert attempt is not None and attempt.success is True
    skill = db_session.get(SkillState, (player_id, "threat_processing.missed_capture"))
    assert skill is not None and skill.alpha == skill.prior_alpha + 1


def _rook_endgame_lesson(
    db_session: Session, player_id: str, accepted_san: str, *, played_uci: str = "b6b8"
) -> tuple[PersistedLessonOpportunity, EngineAnalysis]:
    opportunity = create_persisted_lesson(db_session, player_id)
    game = db_session.get(Game, opportunity.game_id)
    source = db_session.get(Position, opportunity.source_position_id)
    assert game is not None and source is not None
    board = chess.Board("k7/8/1R6/8/8/8/8/7K w - - 0 1")
    source.fen = board.fen()
    source.canonical_id = board.epd()
    game.owner_color = "white"
    game.headers = {"SetUp": "1", "FEN": source.fen, "Result": "*"}
    game.moves = [played_uci]
    played_san = board.san(board.parse_uci(played_uci))
    game.pgn = f'[SetUp "1"]\n[FEN "{source.fen}"]\n\n1. {played_san} *'
    analysis = EngineAnalysis(
        position_id=source.id,
        raw_result=[
            {"pv": ["b6c6", "a8b7"], "score_cp": 250},
            {"pv": ["b6b8", "a8b8"], "score_cp": 249},
        ],
    )
    opportunity.verification_status = "verified"
    opportunity.verification_analysis_id = analysis.id
    opportunity.lesson_spec = {
        **opportunity.lesson_spec,
        "source": {"kind": "player_game", "fen": source.fen},
        "hints": [{"level": 1, "kind": "nudge", "text": "Consider the rook."}],
        "interaction": {
            "input": "move",
            "maximum_attempts": 3,
            "accepted_moves": [{"san": accepted_san}],
        },
    }
    positions = {source.fen: source}
    analyses = {}
    board.push_uci(played_uci)
    reply = EngineAnalysis(
        raw_result=[{"pv": [next(iter(board.legal_moves)).uci()], "score_cp": -250}]
    )
    review = stage_game_review(game, [analysis, reply], positions, analyses, set())
    evidence = db_session.get(Evidence, opportunity.lesson_spec["diagnosis"]["evidence_refs"][0])
    assert evidence is not None
    evidence.engine_analysis_id = str(analysis.id)
    db_session.add_all(
        [game, opportunity, evidence, *positions.values(), *analyses.values(), *review]
    )
    db_session.commit()
    return opportunity, analysis


def test_engine_accepted_draw_withdraws_a_winning_endgame_lesson(
    client: TestClient, db_session: Session
) -> None:
    player_id = "exact-invalid"
    db_session.add(Player(id=player_id))
    db_session.commit()
    opportunity, analysis = _rook_endgame_lesson(db_session, player_id, "Rb8+")
    authorize(client, db_session, player_id)

    served = client.get("/v1/learning/session", params={"player_id": player_id})
    assert served.status_code == 200
    assert served.json()["lessons"] == []
    db_session.refresh(opportunity)
    assert opportunity.verification_status == "invalid"
    with pytest.raises(LessonVerificationError, match="best exact endgame result"):
        verify_lesson(LessonSpec.model_validate(opportunity.lesson_spec), analysis)


@pytest.mark.parametrize("route", ["offer", "attempt"])
def test_saved_lesson_is_withdrawn_when_the_game_move_keeps_the_win(
    client: TestClient, db_session: Session, route: str
) -> None:
    player_id = "exact-no-mistake"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    opportunity, _ = _rook_endgame_lesson(db_session, player_id, "Rb5", played_uci="b6g6")
    authorize(client, db_session, player_id)

    if route == "offer":
        response = client.get("/v1/learning/session", params={"player_id": player_id})
        assert response.status_code == 200, response.text
        assert response.json()["lessons"] == []
    else:
        # A session from before withdrawal must not still award progress.
        study = create_study_session(db_session, player_id)
        response = client.post(
            "/v1/learning/lesson-attempts",
            json={
                "session_id": study.id,
                "lesson_id": str(opportunity.id),
                "source_kind": "persisted_opportunity",
                "submitted_move": "b6g6",
                "elapsed_ms": 1500,
                "hints_used": 0,
            },
        )
        assert response.status_code == 409, response.text
        assert db_session.exec(select(LessonAttempt)).first() is None
    db_session.refresh(opportunity)
    assert opportunity.verification_status == "invalid"


@pytest.mark.parametrize(("submitted_move", "accepted"), [("b6g6", True), ("b6b8", False)])
def test_exact_drill_attempts_do_not_use_stored_answers_or_engine_tolerance(
    client: TestClient, db_session: Session, submitted_move: str, accepted: bool
) -> None:
    player_id = "exact-attempt"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    opportunity, _ = _rook_endgame_lesson(db_session, player_id, "Rc6")
    authorize(client, db_session, player_id)

    served = client.get("/v1/learning/session", params={"player_id": player_id})
    assert served.status_code == 200
    assert [lesson["lesson_id"] for lesson in served.json()["lessons"]] == [str(opportunity.id)]
    response = client.post(
        "/v1/learning/lesson-attempts",
        json={
            "session_id": served.json()["session_id"],
            "lesson_id": str(opportunity.id),
            "source_kind": "persisted_opportunity",
            "submitted_move": submitted_move,
            "elapsed_ms": 1500,
            "hints_used": 0,
        },
    )
    assert response.status_code == 200
    assert response.json()["success"] is accepted
    assert response.json()["judged_by"] == "exact"
    attempt = db_session.get(LessonAttempt, response.json()["id"])
    assert attempt is not None and attempt.success is accepted


def test_exact_drill_offers_a_blunder_the_engine_tolerance_accepts(
    client: TestClient, db_session: Session
) -> None:
    player_id = "exact-blunder"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    opportunity, _ = _rook_endgame_lesson(db_session, player_id, "Rc6")
    authorize(client, db_session, player_id)

    served = client.get(
        "/v1/learning/session", params={"player_id": player_id, "mode": "safe_or_blunder"}
    )
    assert served.status_code == 200
    assert {choice["uci"] for choice in served.json()["move_choices"][str(opportunity.id)]} == {
        "b6b8",
        "b6c6",
    }
    # Rb8+ gives up the win despite being inside the saved search's tolerance.
    response = client.post(
        "/v1/learning/lesson-attempts",
        json={
            "session_id": served.json()["session_id"],
            "lesson_id": str(opportunity.id),
            "source_kind": "persisted_opportunity",
            "submitted_move": "b6b8",
            "elapsed_ms": 1500,
            "hints_used": 0,
        },
    )
    assert response.status_code == 200
    assert response.json()["success"] is False
    assert response.json()["judged_by"] == "exact"


def test_a_proved_answer_pauses_the_lesson_while_the_tables_are_missing(
    client: TestClient, db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    player_id = "exact-tables-removed"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    opportunity, _ = _rook_endgame_lesson(db_session, player_id, "Rc6")
    study = create_study_session(db_session, player_id)
    authorize(client, db_session, player_id)
    # Rg6 keeps the win, but the saved search does not rate it sound.
    saved = client.post(
        "/v1/learning/lesson-attempts",
        json={
            "session_id": study.id,
            "lesson_id": str(opportunity.id),
            "source_kind": "persisted_opportunity",
            "submitted_move": "b6g6",
            "elapsed_ms": 1500,
            "hints_used": 0,
        },
    )
    assert saved.status_code == 200 and saved.json()["success"], saved.text
    # Rb8+ gave the win away, so review rechecks the lesson as a key moment.
    review = db_session.exec(
        select(GameMoveReview).where(GameMoveReview.game_id == opportunity.game_id)
    ).one()
    # Each probability is for its position's side to move: Black is now drawing.
    review.before_probability, review.after_probability = 0.9, 0.5
    db_session.add(review)
    db_session.commit()
    installed = tablebase.installed_tables()

    # As after the tables are removed: the lesson pauses instead of failing.
    monkeypatch.setattr(tablebase, "_tables", tablebase.open_tables([tmp_path]))
    served = client.get("/v1/learning/session", params={"player_id": player_id})
    assert served.status_code == 200 and served.json()["lessons"] == []
    # Rh6 also keeps the win; without the tables it is refused, not judged by the engine.
    refused = client.post(
        "/v1/learning/lesson-attempts",
        json={
            "session_id": study.id,
            "lesson_id": str(opportunity.id),
            "source_kind": "persisted_opportunity",
            "submitted_move": "b6h6",
            "elapsed_ms": 1500,
            "hints_used": 0,
        },
    )
    assert refused.status_code == 409
    assert client.get(f"/v1/games/{opportunity.game_id}/review").status_code == 200
    db_session.refresh(opportunity)
    assert opportunity.verification_status == "unavailable"
    assert len(db_session.exec(select(LessonAttempt)).all()) == 1

    monkeypatch.setattr(tablebase, "_tables", installed)
    assert client.get(f"/v1/games/{opportunity.game_id}/review").status_code == 200
    db_session.refresh(opportunity)
    assert opportunity.verification_status == "verified"
    served = client.get("/v1/learning/session", params={"player_id": player_id})
    assert [lesson["lesson_id"] for lesson in served.json()["lessons"]] == [str(opportunity.id)]


def test_exact_attempt_with_a_stale_lesson_preserves_both_proved_answers(
    client: TestClient, db_session: Session
) -> None:
    player_id = "exact-overlapping-attempts"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    opportunity, _ = _rook_endgame_lesson(db_session, player_id, "Rc6")
    study = create_study_session(db_session, player_id)
    authorize(client, db_session, player_id)
    opportunity_id = opportunity.id
    attempt = {
        "session_id": study.id,
        "lesson_id": str(opportunity_id),
        "source_kind": "persisted_opportunity",
        "elapsed_ms": 1500,
        "hints_used": 0,
    }
    request = Request(
        {
            "type": "http",
            "headers": [(b"authorization", client.headers["Authorization"].encode())],
        }
    )

    with Session(db_session.get_bind(), expire_on_commit=False) as waiting:
        # Load before the other attempt commits, retaining the identity-map row
        # without holding a database transaction or using timing to order writes.
        stale = waiting.get(PersistedLessonOpportunity, opportunity_id)
        assert stale is not None
        waiting.commit()
        first = client.post(
            "/v1/learning/lesson-attempts", json={**attempt, "submitted_move": "b6g6"}
        )
        assert first.status_code == 200 and first.json()["success"], first.text
        second = learning_api.record_lesson_attempt(
            learning_api.LessonAttemptCreate.model_validate({**attempt, "submitted_move": "b6h6"}),
            request,
            waiting,
        )
        assert second.success is True and second.attempts_used == 2

    db_session.refresh(opportunity)
    saved = LessonSpec.model_validate(opportunity.lesson_spec)
    assert [move.san for move in saved.interaction.accepted_moves] == ["Rc6", "Rg6", "Rh6"]


def test_exact_alternative_stays_verified_and_its_credit_survives_archive_restore(
    client: TestClient, db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Use just the bundled files, as on a new install without data-directory tables.
    monkeypatch.setenv("SPOT64_DATA_DIR", str(tmp_path / "without-tables"))
    monkeypatch.setattr(tablebase, "_tables", None)
    headers = _register(client)
    opportunity, analysis = _rook_endgame_lesson(db_session, ARCHIVE_PLAYER, "Rc6")
    study = create_study_session(db_session, ARCHIVE_PLAYER)
    response = client.post(
        "/v1/learning/lesson-attempts",
        headers=headers,
        json={
            "session_id": study.id,
            "lesson_id": str(opportunity.id),
            "source_kind": "persisted_opportunity",
            "submitted_move": "b6g6",
            "elapsed_ms": 1500,
            "hints_used": 0,
        },
    )
    assert response.status_code == 200
    assert response.json()["success"] is True
    db_session.refresh(opportunity)
    saved = LessonSpec.model_validate(opportunity.lesson_spec)
    verify_lesson(saved, analysis)
    assert saved.verification.status == "verified"

    archive = _export(client, headers)
    (credit,) = archive["habit_credits"]
    assert credit["source_kind"] == "lesson"
    assert credit["source_id"] == response.json()["id"]
    _delete(client, headers)
    restored = client.post("/v1/imports", json=archive, headers=headers)
    assert restored.status_code == 200, restored.text
    exported = _export(client, headers)
    assert exported["habit_credits"] == archive["habit_credits"]
    assert exported["lesson_attempts"] == archive["lesson_attempts"]
    assert [move.san for move in saved.interaction.accepted_moves] == ["Rc6", "Rg6"]


@pytest.mark.parametrize(("accepted_move", "scored"), [("e4", False), ("e4", True), ("d4", True)])
def test_legacy_single_move_lesson_verifies_on_read(
    client: TestClient, db_session: Session, accepted_move: str, scored: bool
) -> None:
    player_id = "legacy-sound-player"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    opportunity = create_persisted_lesson(db_session, player_id)
    analysis = EngineAnalysis(
        position_id=opportunity.source_position_id,
        raw_result=[
            {"pv": ["e2e4"], "score_cp": 100},
            {"pv": ["d2d4"], "score_cp": 50},
            {"pv": ["a2a3"], "score_cp": -300},
        ],
    )
    if not scored:
        analysis.raw_result = [{"pv": ["e2e4"]}]
    db_session.add(analysis)
    opportunity.verification_analysis_id = analysis.id
    spec = dict(opportunity.lesson_spec)
    spec["interaction"] = {
        "input": "move",
        "maximum_attempts": 3,
        "accepted_moves": [{"san": accepted_move}],
    }
    opportunity.lesson_spec = spec
    db_session.add(opportunity)
    db_session.commit()
    authorize(client, db_session, player_id)

    served = client.get(f"/v1/learning/session?player_id={player_id}")
    assert served.status_code == 200
    lessons = served.json()["lessons"]
    assert len(lessons) == 1
    assert lessons[0]["verification"]["status"] == "verified"
    assert [move["san"] for move in lessons[0]["interaction"]["accepted_moves"]] == [accepted_move]
    db_session.refresh(opportunity)
    assert opportunity.verification_status == "verified"


@pytest.mark.parametrize("verified", [False, True])
@pytest.mark.parametrize("screen", ["training", "critical"])
@pytest.mark.parametrize("name", ["C", "D"])
def test_legacy_lesson_receives_and_persists_the_same_ladder_without_engine_search(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    verified: bool,
    screen: str,
    name: str,
) -> None:
    from chess_lesson_spec import LessonSpec

    from spot64.learning.exercises.hints import fill_lesson_hints

    player_id = "legacy-hint-player"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    opportunity = create_persisted_lesson(db_session, player_id)
    record = json.loads(
        (Path(__file__).parents[1] / "fixtures/hint_engine_recording.json").read_text()
    )["positions"][name]
    source = db_session.get(Position, opportunity.source_position_id)
    assert source is not None
    source.fen = record["fen"]
    spec = LessonSpec.model_validate(opportunity.lesson_spec)
    spec.source.fen = source.fen
    spec.interaction.accepted_moves[0].san = "Nxc7+" if name == "C" else "h3"
    opportunity.lesson_spec = spec.model_dump(mode="json")
    opportunity.verification_status = "verified" if verified else "unverified"
    analysis = EngineAnalysis(position_id=source.id, raw_result=record["raw_result"])
    db_session.add(analysis)
    opportunity.verification_analysis_id = analysis.id
    db_session.add_all((source, opportunity))
    db_session.commit()
    authorize(client, db_session, player_id)

    async def forbidden_search(*_args, **_kwargs):
        pytest.fail("Legacy ladder must reuse persisted source analysis")

    monkeypatch.setattr(learning_api.StockfishAdapter, "analyze_position", forbidden_search)
    path = (
        f"/v1/learning/session?player_id={player_id}"
        if screen == "training"
        else f"/v1/games/{opportunity.game_id}/learning-opportunities?player_id={player_id}"
    )
    served = client.get(path)
    assert served.status_code == 200, served.text
    lesson = served.json()["lessons"][0]
    fill_lesson_hints(spec, analysis)
    assert lesson["hints"] == spec.model_dump(mode="json")["hints"]
    assert lesson["explanation"] == spec.model_dump(mode="json")["explanation"]
    nudge = lesson["hints"][0]
    assert len(nudge["visualizations"]) == 1
    assert all(drawing["command"] == "highlight_square" for drawing in nudge["visualizations"])
    squares = {drawing["square"] for drawing in nudge["visualizations"]}
    board = chess.Board(source.fen)
    for accepted_move in spec.interaction.accepted_moves:
        move = board.parse_san(accepted_move.san).uci()
        assert squares.isdisjoint({move[:2], move[2:4]})
    assert squares.isdisjoint({lesson["hints"][1]["visualizations"][0]["square"]})
    db_session.refresh(opportunity)
    assert opportunity.lesson_spec["hints"] == lesson["hints"]
    assert client.get(path).json()["lessons"][0]["hints"] == lesson["hints"]


@pytest.mark.parametrize("screen", ["training", "critical"])
@pytest.mark.parametrize("invalid_analysis", [False, True])
def test_legacy_hint_read_limits_engine_fallback_to_one_lesson(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    screen: str,
    invalid_analysis: bool,
) -> None:
    player_id = "bounded-hint-player"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    first = create_persisted_lesson(db_session, player_id)
    second = create_persisted_lesson(db_session, player_id)
    second.game_id = first.game_id
    db_session.add(second)
    db_session.commit()
    calls = []

    async def recorded_search(_self, fen, **limits):
        calls.append(limits)
        assert fen == chess.STARTING_FEN
        return EngineAnalysis(
            raw_result=[] if invalid_analysis else [{"pv": ["e2e4"], "score_cp": 0}]
        )

    monkeypatch.setattr(learning_api.StockfishAdapter, "analyze_position", recorded_search)
    authorize(client, db_session, player_id)
    path = (
        f"/v1/learning/session?player_id={player_id}"
        if screen == "training"
        else f"/v1/games/{first.game_id}/learning-opportunities?player_id={player_id}"
    )
    served = client.get(path)
    assert served.status_code == 200, served.text
    lessons = served.json()["lessons"]
    assert len(lessons) == (0 if invalid_analysis else 1)
    if lessons:
        assert len(lessons[0]["hints"]) == 3
    assert calls == [{"nodes": 100_000, "multipv": 2}]


@pytest.mark.parametrize("screen", ["training", "critical"])
def test_invalid_source_analysis_consumes_budget_and_is_not_researched_on_read(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    screen: str,
) -> None:
    player_id = "invalid-source-hint-player"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    first = create_persisted_lesson(db_session, player_id)
    calls = []

    async def recorded_search(_self, fen, **limits):
        calls.append(limits)
        assert fen == chess.STARTING_FEN
        return EngineAnalysis(raw_result=[])

    monkeypatch.setattr(learning_api.StockfishAdapter, "analyze_position", recorded_search)
    authorize(client, db_session, player_id)
    path = (
        f"/v1/learning/session?player_id={player_id}"
        if screen == "training"
        else f"/v1/games/{first.game_id}/learning-opportunities?player_id={player_id}"
    )
    served = client.get(path)
    assert served.status_code == 200, served.text
    assert served.json()["lessons"] == []
    assert calls == [{"nodes": 100_000, "multipv": 2}]
    invalid = first
    db_session.refresh(invalid)
    assert invalid.verification_status == "invalid"
    assert invalid.verification_error == "Engine analysis has no principal variation"
    assert invalid.verification_analysis_id is None
    again = client.get(path)
    assert again.status_code == 200, again.text
    assert again.json()["lessons"] == []
    assert calls == [{"nodes": 100_000, "multipv": 2}]


def test_correct_final_attempt_with_hints_keeps_half_credit_and_server_limit(
    client: TestClient,
    db_session: Session,
) -> None:
    player_id = "hint-assisted-player"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    opportunity = create_persisted_lesson(db_session, player_id)
    analysis = EngineAnalysis(
        position_id=opportunity.source_position_id,
        raw_result=[{"pv": ["e2e4"], "score_cp": 0}],
    )
    db_session.add(analysis)
    opportunity.verification_analysis_id = analysis.id
    db_session.add(opportunity)
    db_session.commit()
    authorize(client, db_session, player_id)
    served = client.get(f"/v1/learning/session?player_id={player_id}").json()
    for index, move in enumerate(("a2a3", "h2h3", "e2e4")):
        result = client.post(
            "/v1/learning/lesson-attempts",
            json={
                "session_id": served["session_id"],
                "lesson_id": str(opportunity.id),
                "source_kind": "persisted_opportunity",
                "submitted_move": move,
                "elapsed_ms": 1000,
                "hints_used": (0, 1, 3)[index],
            },
        )
        assert result.status_code == 200, result.text
        assert result.json()["success"] is (index == 2)
    skill = db_session.get(SkillState, (player_id, "threat_processing.missed_capture"))
    assert skill is not None
    assert skill.alpha == pytest.approx(skill.prior_alpha + 0.5)
    assert skill.beta == pytest.approx(skill.prior_beta + 2)
    attempt = db_session.get(LessonAttempt, result.json()["id"])
    assert attempt is not None and attempt.hints_used == 3 and attempt.success
    assert (
        client.post(
            "/v1/learning/lesson-attempts",
            json={
                "session_id": served["session_id"],
                "lesson_id": str(opportunity.id),
                "source_kind": "persisted_opportunity",
                "submitted_move": "e2e4",
                "elapsed_ms": 1000,
                "hints_used": 3,
            },
        ).status_code
        == 409
    )


def _create_safe_or_blunder_lesson(
    db_session: Session,
    player_id: str,
    *,
    fen: str = "r3k3/8/8/8/8/8/q7/R3K3 w Qq - 0 1",
) -> PersistedLessonOpportunity:
    opportunity = create_persisted_lesson(db_session, player_id)
    game = db_session.get(Game, opportunity.game_id)
    position = db_session.get(Position, opportunity.source_position_id)
    assert game is not None and position is not None
    board = chess.Board(fen)
    position.fen = fen
    position.canonical_id = board.epd()
    game.owner_color = "white"
    game.moves = ["e1f1"]
    game.headers = {"SetUp": "1", "FEN": fen, "Result": "*"}
    game.pgn = f'[SetUp "1"]\n[FEN "{fen}"]\n\n1. Kf1 *'
    analysis = EngineAnalysis(
        position_id=position.id,
        config={"engine_name": "fixture", "engine_version": "1", "nodes": 100_000, "multipv": 2},
        raw_result=[
            {"pv": ["a1a2", "a8a2"], "score_cp": 400},
            {"pv": ["e1f1"], "score_cp": -900},
        ],
    )
    board.push_uci("e1f1")
    reached = Position(game_id=game.id, fen=board.fen(), canonical_id=board.epd(), side_to_move="b")
    after_analysis = EngineAnalysis(
        position_id=reached.id,
        config=analysis.config,
        raw_result=[{"pv": ["a2f2"], "score_cp": 900}],
    )
    review = GameMoveReview(
        game_id=game.id,
        ply=1,
        source_position_id=position.id,
        reached_position_id=reached.id,
        before_analysis_id=analysis.id,
        after_analysis_id=after_analysis.id,
        move_uci="e1f1",
        san="Kf1",
        mover="white",
        before_probability=0.8,
        after_probability=0.9,
    )
    opportunity.lesson_spec = {
        **opportunity.lesson_spec,
        "source": {"kind": "player_game", "fen": fen},
        "objective": {"type": "find_best_move", "instruction": "Find a sound move."},
        "interaction": {
            "input": "move",
            "maximum_attempts": 3,
            "accepted_moves": [{"san": "Rxa2"}],
        },
        "explanation": {"text": "Exchange the rook for the queen to win material."},
    }
    opportunity.verification_status = "verified"
    opportunity.verification_analysis_id = analysis.id
    evidence = db_session.get(Evidence, opportunity.lesson_spec["diagnosis"]["evidence_refs"][0])
    assert evidence is not None
    evidence.engine_analysis_id = str(analysis.id)
    evidence.payload = {**evidence.payload, "played_move": "Kf1", "best_move": "a1a2"}
    db_session.add_all(
        [game, position, reached, analysis, after_analysis, review, opportunity, evidence]
    )
    db_session.commit()
    return opportunity


@pytest.mark.parametrize(("submitted_move", "success"), [("e1f1", False), ("a1a2", True)])
@pytest.mark.parametrize("hints_used", [0, 1])
def test_safe_or_blunder_grades_owned_choices_and_updates_existing_review(
    client: TestClient,
    db_session: Session,
    submitted_move: str,
    success: bool,
    hints_used: int,
) -> None:
    player_id = "drill-owner"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    opportunity = _create_safe_or_blunder_lesson(db_session, player_id)
    authorize(client, db_session, player_id)
    response = client.get(
        "/v1/learning/session", params={"player_id": player_id, "mode": "safe_or_blunder"}
    )
    assert response.status_code == 200
    session = response.json()
    assert {choice["uci"] for choice in session["move_choices"][str(opportunity.id)]} == {
        "e1f1",
        "a1a2",
    }
    assert session["contexts"][str(opportunity.id)] == {
        "game_id": str(opportunity.game_id),
        "ply": 1,
        "played_san": "Kf1",
        "opponent": "Unknown",
    }
    outcome = client.post(
        "/v1/learning/lesson-attempts",
        json={
            "session_id": session["session_id"],
            "lesson_id": str(opportunity.id),
            "source_kind": "persisted_opportunity",
            "submitted_move": submitted_move,
            "elapsed_ms": 4200,
            "hints_used": hints_used,
        },
    )
    assert outcome.status_code == 200
    assert outcome.json()["success"] is success
    # An accepted move is answered with the reply from the verified search line.
    assert outcome.json()["reply_uci"] == ("a8a2" if success else None)
    db_session.expire_all()
    attempt = db_session.get(LessonAttempt, outcome.json()["id"])
    schedule = db_session.get(ReviewSchedule, (player_id, str(opportunity.id)))
    skill = db_session.get(SkillState, (player_id, "threat_processing.missed_capture"))
    assert attempt is not None and attempt.grading_status == "verified"
    assert schedule is not None and schedule.last_reviewed_at == attempt.completed_at
    assert schedule.next_review_at > schedule.last_reviewed_at
    observation = db_session.exec(select(ScheduleReviewObservation)).one()
    assert observation.source_id == str(attempt.id)
    assert observation.success is success
    assert observation.hints_used == hints_used
    assert observation.elapsed_ms == 4200
    assert observation.rating == (1 if not success else 2 if hints_used else 4)
    assert skill is not None
    if success:
        assert skill.alpha > skill.prior_alpha
    else:
        assert skill.beta > skill.prior_beta


@pytest.mark.parametrize("invalid", ["foreign_game", "wrong_analysis", "sound_played"])
def test_safe_or_blunder_omits_foreign_or_unproved_pairs(
    client: TestClient, db_session: Session, invalid: str
) -> None:
    player_id = "drill-owner"
    db_session.add(Player(id=player_id))
    db_session.commit()
    opportunity = _create_safe_or_blunder_lesson(db_session, player_id)
    if invalid == "foreign_game":
        game = db_session.get(Game, opportunity.game_id)
        assert game is not None
        game.owner_player_id = "another-player"
        db_session.add(game)
    elif invalid == "wrong_analysis":
        other = Position(
            game_id=opportunity.game_id,
            fen=chess.STARTING_FEN,
            canonical_id="other",
            side_to_move="w",
        )
        wrong = EngineAnalysis(position_id=other.id, raw_result=[{"pv": ["e2e4"], "score_cp": 400}])
        db_session.add_all([other, wrong])
        opportunity.verification_analysis_id = wrong.id
        db_session.add(opportunity)
    else:
        review = db_session.exec(
            select(GameMoveReview).where(GameMoveReview.game_id == opportunity.game_id)
        ).one()
        review.move_uci = "a1a2"
        review.san = "Rxa2"
        db_session.add(review)
    db_session.commit()
    authorize(client, db_session, player_id)
    response = client.get(
        "/v1/learning/session", params={"player_id": player_id, "mode": "safe_or_blunder"}
    )
    assert response.status_code == 200
    assert response.json()["lessons"] == []
    assert response.json()["move_choices"] == {}


def test_safe_or_blunder_rejects_other_moves_and_keeps_the_existing_attempt_limit(
    client: TestClient, db_session: Session
) -> None:
    player_id = "drill-owner"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    opportunity = _create_safe_or_blunder_lesson(db_session, player_id)
    authorize(client, db_session, player_id)
    params = {"player_id": player_id, "mode": "safe_or_blunder"}
    session = client.get("/v1/learning/session", params=params).json()
    payload = {
        "session_id": session["session_id"],
        "lesson_id": str(opportunity.id),
        "source_kind": "persisted_opportunity",
        "submitted_move": "e1d1",
        "elapsed_ms": 1000,
        "hints_used": 0,
    }
    assert client.post("/v1/learning/lesson-attempts", json=payload).status_code == 422
    assert db_session.exec(select(LessonAttempt)).all() == []
    payload["submitted_move"] = "e1f1"
    for _ in range(3):
        assert client.post("/v1/learning/lesson-attempts", json=payload).status_code == 200
    assert client.post("/v1/learning/lesson-attempts", json=payload).status_code == 409
    assert client.get("/v1/learning/session", params=params).json()["lessons"] == []


@pytest.mark.parametrize(
    ("evidence", "available"),
    [
        ("legacy_unscored", False),
        ("missing_played_score", False),
        ("incomplete_bracket", False),
        ("capped_unbracketed", False),
        ("played_score_disagrees", False),
        ("explicit_score", True),
        ("complete_bracket", True),
        ("duplicate_bracket", False),
        ("unordered_bracket", False),
        ("missing_middle_score", False),
    ],
)
def test_safe_or_blunder_requires_stored_probability_loss_proof(
    client: TestClient, db_session: Session, evidence: str, available: bool
) -> None:
    player_id = "proof-owner"
    db_session.add(Player(id=player_id))
    db_session.commit()
    if evidence == "capped_unbracketed":
        opportunity = _create_safe_or_blunder_lesson(
            db_session, player_id, fen="r3k3/8/8/8/8/8/q6P/R3K3 w Qq - 0 1"
        )
    else:
        opportunity = _create_safe_or_blunder_lesson(db_session, player_id)
    analysis = db_session.get(EngineAnalysis, opportunity.verification_analysis_id)
    assert analysis is not None
    best = {"pv": ["a1a2"], "score_cp": 400}
    bad = {"pv": ["a1b1"], "score_cp": -900}
    if evidence == "legacy_unscored":
        analysis.raw_result = [{"pv": ["a1a2"]}]
    elif evidence == "missing_played_score":
        analysis.raw_result = [best, {"pv": ["e1f1"]}]
    elif evidence == "incomplete_bracket":
        analysis.config = {**analysis.config, "multipv": 4}
        analysis.raw_result = [best, bad]
    elif evidence == "capped_unbracketed":
        board = chess.Board(opportunity.lesson_spec["source"]["fen"])
        roots = ["a1a2"] + [
            move.uci() for move in board.legal_moves if move.uci() not in {"a1a2", "e1f1"}
        ]
        assert len(roots) >= 8
        analysis.config = {**analysis.config, "multipv": 8}
        analysis.raw_result = [{"pv": [root], "score_cp": 400} for root in roots[:8]]
    elif evidence == "played_score_disagrees":
        analysis.raw_result = [best, {"pv": ["e1f1"], "score_cp": 390}]
    elif evidence == "complete_bracket":
        analysis.raw_result = [best, bad]
    elif evidence == "duplicate_bracket":
        analysis.raw_result = [best, {"pv": ["a1a2"], "score_cp": -900}]
    elif evidence == "unordered_bracket":
        analysis.config = {**analysis.config, "multipv": 4}
        analysis.raw_result = [
            best,
            bad,
            {"pv": ["a1c1"], "score_cp": 300},
            {"pv": ["a1d1"], "score_cp": -900},
        ]
    elif evidence == "missing_middle_score":
        analysis.config = {**analysis.config, "multipv": 4}
        analysis.raw_result = [
            best,
            {"pv": ["a1c1"]},
            bad,
            {"pv": ["a1d1"], "score_cp": -900},
        ]
    db_session.add(analysis)
    db_session.commit()
    authorize(client, db_session, player_id)
    response = client.get(
        "/v1/learning/session", params={"player_id": player_id, "mode": "safe_or_blunder"}
    )
    assert response.status_code == 200
    body = response.json()
    assert [lesson["lesson_id"] for lesson in body["lessons"]] == (
        [str(opportunity.id)] if available else []
    )
    assert body["attempts_used"] == ({str(opportunity.id): 0} if available else {})
    if not available:
        assert body["move_choices"] == {}
        rejected = client.post(
            "/v1/learning/lesson-attempts",
            json={
                "session_id": body["session_id"],
                "lesson_id": str(opportunity.id),
                "source_kind": "persisted_opportunity",
                "submitted_move": "e1f1",
                "elapsed_ms": 1000,
                "hints_used": 0,
            },
        )
        assert rejected.status_code == 409
        assert db_session.exec(select(LessonAttempt)).all() == []


def test_safe_or_blunder_reports_attempts_shared_with_review_and_prior_sessions(
    client: TestClient, db_session: Session
) -> None:
    player_id = "shared-attempt-owner"
    db_session.add(Player(id=player_id))
    db_session.add(PlayerProfile(player_id=player_id, rating=1500))
    db_session.commit()
    opportunity = _create_safe_or_blunder_lesson(db_session, player_id)
    authorize(client, db_session, player_id)
    lesson_id = str(opportunity.id)
    review = client.get("/v1/learning/session", params={"player_id": player_id}).json()
    assert review["attempts_used"] == {lesson_id: 0}
    payload = {
        "session_id": review["session_id"],
        "lesson_id": lesson_id,
        "source_kind": "persisted_opportunity",
        "submitted_move": "e1f1",
        "elapsed_ms": 1000,
        "hints_used": 0,
    }
    first = client.post("/v1/learning/lesson-attempts", json=payload)
    assert first.status_code == 200
    assert first.json()["attempts_used"] == 1
    drill = client.get(
        "/v1/learning/session", params={"player_id": player_id, "mode": "safe_or_blunder"}
    ).json()
    assert drill["attempts_used"] == {lesson_id: 1}
    payload["session_id"] = drill["session_id"]
    for total in (2, 3):
        outcome = client.post("/v1/learning/lesson-attempts", json=payload)
        assert outcome.status_code == 200
        assert outcome.json()["attempts_used"] == total
    exhausted = client.post("/v1/learning/lesson-attempts", json=payload)
    assert exhausted.status_code == 409
    assert exhausted.json()["detail"] == {
        "code": "lesson_attempt_limit_reached",
        "attempts_used": 3,
    }
    reloaded = client.get("/v1/learning/session", params={"player_id": player_id}).json()
    assert reloaded["attempts_used"] == {lesson_id: 3}
    exhausted_drill = client.get(
        "/v1/learning/session", params={"player_id": player_id, "mode": "safe_or_blunder"}
    ).json()
    assert exhausted_drill["lessons"] == []
    assert exhausted_drill["attempts_used"] == {}
