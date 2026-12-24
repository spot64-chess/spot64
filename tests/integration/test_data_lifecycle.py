from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, insert
from sqlmodel import Session, col, func, select

from spot64.api.models import DeletionAudit, Player, PlayerCredential, PlayerProfile
from spot64.api.player_archive import ARCHIVE_FORMAT, ARCHIVE_VERSION, EXPLANATION_FIELDS
from spot64.chess.analysis.models import AnalysisJob, EngineAnalysis, PersistedLessonOpportunity
from spot64.chess.games.models import Game, PlaySession
from spot64.chess.positions.models import Position
from spot64.coach.models import CoachStudentLink
from tests.integration.database_snapshot import snapshot
from tests.integration.sqlite_limit import SQLITE_VARIABLE_LIMIT, sqlite_variable_limit


def create_game_records(
    session: Session, player_id: str, **lesson_metadata: str
) -> dict[str, object]:
    game = Game(pgn="1. e4 e5", owner_player_id=player_id, owner_color="black")
    session.add(game)
    session.commit()
    session.refresh(game)

    play_session = PlaySession(player_id=player_id, game_id=game.id)
    position = Position(
        game_id=game.id,
        fen="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        side_to_move="w",
        canonical_id="initial-position",
    )
    session.add(play_session)
    session.add(position)
    session.commit()
    session.refresh(position)

    engine_analysis = EngineAnalysis(position_id=position.id)
    analysis_job = AnalysisJob(game_id=game.id)
    lesson_opportunity = PersistedLessonOpportunity(
        game_id=game.id,
        source_position_id=position.id,
        lesson_spec={
            "diagnosis": {
                "primary": "tactics.hanging_piece",
                "secondary": [],
                "confidence": 0.9,
            }
        },
        **lesson_metadata,
    )
    session.add(engine_analysis)
    session.add(analysis_job)
    session.add(lesson_opportunity)
    session.commit()

    return {
        "game": game.id,
        "play_session": play_session.id,
        "position": position.id,
        "engine_analysis": engine_analysis.id,
        "analysis_job": analysis_job.id,
        "lesson_opportunity": lesson_opportunity.id,
    }


def create_player_token(client: TestClient, player_id: str, display_name: str) -> str:
    response = client.post(
        "/v1/players",
        json={"id": player_id, "display_name": display_name, "preferences": {}},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def authorization_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def export_then_delete_player_data(
    client: TestClient, db_session: Session, player_id: str
) -> tuple[dict[str, object], str]:
    access_token = create_player_token(client, player_id, player_id)
    create_game_records(db_session, player_id)
    archive_response = client.post(
        "/v1/exports",
        json={"player_id": player_id},
        headers=authorization_header(access_token),
    )
    assert archive_response.status_code == 200
    archive = archive_response.json()
    deletion_response = client.request(
        "DELETE",
        f"/v1/players/{player_id}/data",
        json={"dry_run": False, "confirmation": f"delete-{player_id}"},
        headers=authorization_header(access_token),
    )
    assert deletion_response.status_code == 200
    return archive, access_token


@pytest.mark.parametrize("legacy_archive", [False, True])
def test_export_import_roundtrip(client: TestClient, db_session: Session, legacy_archive: bool):
    player_id = "test-export-user"
    access_token = create_player_token(client, player_id, "Test User")
    outcome = {
        "explanation_outcome": "rejected",
        "explanation_reason": "unrecognised_claim",
        "explanation_model": "ollama/archive-fixture",
    }
    record_ids = create_game_records(db_session, player_id, **outcome)

    response = client.post(
        "/v1/exports",
        json={"player_id": player_id},
        headers=authorization_header(access_token),
    )
    assert response.status_code == 200
    archive = response.json()

    assert archive["games"][0]["owner_color"] == "black"
    lesson_archive = archive["lesson_opportunities"][0]
    assert {column: lesson_archive[column] for column in outcome} == outcome
    if legacy_archive:
        # The shape of an archive written before 0.3.4: no format name, version,
        # checkpoint, unit or blind test sections, or recorded explanation outcome.
        for field in (
            "format",
            "archive_version",
            "checkpoint_attempts",
            "checkpoint_positions",
            "unit_openings",
            "blind_tests",
            "blind_test_positions",
        ):
            archive.pop(field)
        for column in EXPLANATION_FIELDS:
            lesson_archive.pop(column)
    assert archive["player"]["id"] == player_id
    assert archive["credential_hash"] != access_token
    assert archive["profile"]["display_name"] == "Test User"
    assert len(archive["play_sessions"]) == 1
    assert len(archive["games"]) == 1
    assert len(archive["positions"]) == 1
    assert len(archive["engine_analyses"]) == 1
    assert len(archive["analysis_jobs"]) == 1
    assert len(archive["lesson_opportunities"]) == 1

    response = client.request(
        "DELETE",
        f"/v1/players/{player_id}/data",
        json={"dry_run": False, "confirmation": f"delete-{player_id}"},
        headers=authorization_header(access_token),
    )
    assert response.status_code == 200
    assert db_session.get(Player, player_id) is None
    assert db_session.get(PlayerCredential, player_id) is None
    assert db_session.get(Game, record_ids["game"]) is None
    assert db_session.get(Position, record_ids["position"]) is None
    assert db_session.get(EngineAnalysis, record_ids["engine_analysis"]) is None
    assert db_session.get(AnalysisJob, record_ids["analysis_job"]) is None
    assert db_session.get(PersistedLessonOpportunity, record_ids["lesson_opportunity"]) is None

    response = client.post(
        "/v1/imports",
        json=archive,
        headers=authorization_header(access_token),
    )
    assert response.status_code == 200
    assert db_session.get(Player, player_id) is not None
    assert db_session.get(PlayerProfile, player_id).display_name == "Test User"
    restored = db_session.get(Game, record_ids["game"])
    assert restored is not None
    assert restored.owner_color == "black"
    assert db_session.get(PlaySession, record_ids["play_session"]) is not None
    assert db_session.get(Position, record_ids["position"]) is not None
    assert db_session.get(EngineAnalysis, record_ids["engine_analysis"]) is not None
    assert db_session.get(AnalysisJob, record_ids["analysis_job"]) is not None
    restored_lesson = db_session.get(PersistedLessonOpportunity, record_ids["lesson_opportunity"])
    assert restored_lesson is not None
    restored_fields = restored_lesson.model_dump()
    # An outcome the exporting version never recorded stays not recorded.
    assert {column: restored_fields[column] for column in outcome} == (
        dict.fromkeys(outcome) if legacy_archive else outcome
    )
    assert db_session.get(PlayerCredential, player_id) is not None


@pytest.mark.parametrize(
    ("kind", "model", "reason"),
    [
        ("invented", "ollama/archive-fixture", None),
        ("accepted", None, None),
        ("accepted", "ollama/archive-fixture", "unrecognised_claim"),
        ("not_attempted", "ollama/archive-fixture", None),
        ("rejected", "ollama/archive-fixture", None),
        ("rejected", "ollama/archive-fixture", "invented"),
        (None, "ollama/archive-fixture", None),
        (None, None, "unrecognised_claim"),
    ],
)
def test_import_rejects_malformed_explanation_outcomes(
    client: TestClient,
    db_session: Session,
    kind: str | None,
    model: str | None,
    reason: str | None,
) -> None:
    player_id = "malformed-explanation-outcome"
    archive, access_token = export_then_delete_player_data(client, db_session, player_id)
    archive["lesson_opportunities"][0].update(
        explanation_outcome=kind, explanation_model=model, explanation_reason=reason
    )

    response = client.post("/v1/imports", json=archive, headers=authorization_header(access_token))

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid archive: malformed records"
    assert db_session.get(Player, player_id) is None


def test_import_refuses_an_archive_from_a_newer_format(
    client: TestClient, db_session: Session
) -> None:
    player_id = "newer-archive-format"
    archive, access_token = export_then_delete_player_data(client, db_session, player_id)
    assert archive["archive_version"] == ARCHIVE_VERSION
    archive["archive_version"] = ARCHIVE_VERSION + 1

    response = client.post("/v1/imports", json=archive, headers=authorization_header(access_token))

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Invalid archive: made by a newer version of Spot64 "
        f"(archive format {ARCHIVE_VERSION + 1}); update Spot64 to import it"
    )
    assert db_session.get(Player, player_id) is None


def test_export_names_the_player_archive_format(client: TestClient, db_session: Session) -> None:
    archive, _ = export_then_delete_player_data(client, db_session, "named-archive-format")

    assert archive["format"] == ARCHIVE_FORMAT
    assert archive["archive_version"] == ARCHIVE_VERSION


def test_export_holds_every_position_past_sqlites_variable_limit(
    client: TestClient, db_session: Session
) -> None:
    player_id = "many-positions"
    token = create_player_token(client, player_id, "Many positions")
    game = Game(pgn="1. e4 e5", owner_player_id=player_id, owner_color="white")
    db_session.add(game)
    db_session.commit()
    fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
    position_ids = [uuid4() for _ in range(SQLITE_VARIABLE_LIMIT + 234)]
    db_session.execute(
        insert(Position),
        [
            {
                "id": position_id,
                "game_id": game.id,
                "fen": fen,
                "side_to_move": "w",
                "canonical_id": fen,
            }
            for position_id in position_ids
        ],
    )
    db_session.commit()

    with sqlite_variable_limit(db_session):
        response = client.post(
            "/v1/exports", json={"player_id": player_id}, headers=authorization_header(token)
        )

    assert response.status_code == 200, response.text
    positions = response.json()["positions"]
    assert len(positions) == len(position_ids)
    assert {row["id"] for row in positions} == {str(position_id) for position_id in position_ids}


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        ({"format": "spot64-lesson-pack"}, "this file is not a Spot64 player archive"),
        (
            {"format": None},
            f"archive format {ARCHIVE_VERSION} must name its format",
        ),
        ({"archive_version": 2}, "archive format 2 cannot name its format"),
    ],
)
def test_import_refuses_a_file_whose_format_name_does_not_fit(
    client: TestClient, db_session: Session, change: dict[str, object], detail: str
) -> None:
    player_id = "unfitting-archive-format"
    archive, access_token = export_then_delete_player_data(client, db_session, player_id)
    archive.update(change)
    before = snapshot(db_session)

    response = client.post("/v1/imports", json=archive, headers=authorization_header(access_token))

    assert response.status_code == 400
    assert response.json()["detail"] == f"Invalid archive: {detail}"
    assert snapshot(db_session) == before
    assert db_session.get(Player, player_id) is None


@pytest.mark.parametrize("version", [True, "2", 1.0, -1])
def test_import_rejects_an_archive_format_that_is_not_a_whole_number(
    client: TestClient, db_session: Session, version: object
) -> None:
    player_id = "archive-format-not-a-number"
    archive, access_token = export_then_delete_player_data(client, db_session, player_id)
    archive["archive_version"] = version

    response = client.post("/v1/imports", json=archive, headers=authorization_header(access_token))

    assert response.status_code == 400
    assert response.json()["detail"] == ("Invalid archive: archive_version must be a whole number")
    assert db_session.get(Player, player_id) is None


def test_import_checks_the_token_before_the_archive_format(
    client: TestClient, db_session: Session
) -> None:
    player_id = "newer-archive-format-unauthenticated"
    archive, _ = export_then_delete_player_data(client, db_session, player_id)
    archive["archive_version"] = ARCHIVE_VERSION + 1

    response = client.post("/v1/imports", json=archive)

    assert response.status_code == 401
    assert db_session.get(Player, player_id) is None


@pytest.mark.parametrize("version", [None, 0, ARCHIVE_VERSION])
def test_import_accepts_an_archive_up_to_its_own_format(
    client: TestClient, db_session: Session, version: int | None
) -> None:
    player_id = f"archive-format-{version}"
    archive, access_token = export_then_delete_player_data(client, db_session, player_id)
    # An archive from before versioning has no archive_version at all, and archives
    # from before format names have no format.
    if version is None:
        archive.pop("archive_version")
    else:
        archive["archive_version"] = version
    if version != ARCHIVE_VERSION:
        archive.pop("format")

    response = client.post("/v1/imports", json=archive, headers=authorization_header(access_token))

    assert response.status_code == 200, response.text
    assert db_session.get(Player, player_id) is not None


def test_import_rejects_missing_diagnosis_source_position(
    client: TestClient, db_session: Session
) -> None:
    player_id = "missing-diagnosis-source"
    archive, access_token = export_then_delete_player_data(client, db_session, player_id)
    archive["lesson_opportunities"][0].pop("source_position_id")

    response = client.post("/v1/imports", json=archive, headers=authorization_header(access_token))

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Invalid archive: missing field source_position_id in lesson_opportunities"
    )


def test_import_rejects_malformed_diagnosis_payload(
    client: TestClient, db_session: Session
) -> None:
    player_id = "malformed-diagnosis"
    archive, access_token = export_then_delete_player_data(client, db_session, player_id)
    archive["lesson_opportunities"][0]["lesson_spec"]["diagnosis"].pop("confidence")

    response = client.post("/v1/imports", json=archive, headers=authorization_header(access_token))

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid archive: malformed records"


def test_import_rejects_foreign_diagnosis_source_position(
    client: TestClient, db_session: Session
) -> None:
    player_id = "foreign-diagnosis-source"
    archive, access_token = export_then_delete_player_data(client, db_session, player_id)
    archive["lesson_opportunities"][0]["source_position_id"] = str(uuid4())

    response = client.post("/v1/imports", json=archive, headers=authorization_header(access_token))

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Invalid archive: records do not belong to the authorized player"
    )


def test_import_rejects_archive_claiming_foreign_game(
    client: TestClient, db_session: Session
) -> None:
    victim_id = "foreign-game-owner"
    attacker_id = "foreign-game-attacker"
    _victim_token = create_player_token(client, victim_id, "Victim")
    attacker_token = create_player_token(client, attacker_id, "Attacker")
    victim_game = Game(pgn="1. e4 e5", owner_player_id=victim_id)
    db_session.add(victim_game)
    db_session.commit()
    db_session.refresh(victim_game)

    exported = client.post(
        "/v1/exports",
        json={"player_id": attacker_id},
        headers=authorization_header(attacker_token),
    )
    assert exported.status_code == 200
    archive = exported.json()
    deleted = client.request(
        "DELETE",
        f"/v1/players/{attacker_id}/data",
        json={"dry_run": False, "confirmation": f"delete-{attacker_id}"},
        headers=authorization_header(attacker_token),
    )
    assert deleted.status_code == 200
    forged_game = victim_game.model_dump(mode="json")
    forged_game["owner_player_id"] = None
    archive["games"] = [forged_game]
    archive["play_sessions"] = [
        PlaySession(player_id=attacker_id, game_id=victim_game.id).model_dump(mode="json")
    ]

    response = client.post(
        "/v1/imports", json=archive, headers=authorization_header(attacker_token)
    )

    assert response.status_code == 400
    assert db_session.get(Game, victim_game.id) is not None


def test_deletion_dry_run_reports_complete_owned_data(client: TestClient, db_session: Session):
    player_id = "test-delete-user"
    access_token = create_player_token(client, player_id, "Delete User")
    record_ids = create_game_records(db_session, player_id)

    response = client.request(
        "DELETE",
        f"/v1/players/{player_id}/data",
        json={"dry_run": True},
        headers=authorization_header(access_token),
    )
    assert response.status_code == 200
    data = response.json()
    assert data["dry_run"] is True
    assert data["affected_rows"] == {
        "player": 1,
        "player_credentials": 1,
        "profile": 1,
        "onboarding": 1,
        "owner_explanation_settings": 0,
        "lesson_packs": 0,
        "pack_lessons": 0,
        "habit_policy": 1,
        "habit_goals": 0,
        "habit_days": 0,
        "habit_credits": 0,
        "pattern_targets": 0,
        "pattern_awards": 0,
        "pattern_award_evidence": 0,
        "play_sessions": 1,
        "play_clocks": 0,
        "session_hint_reveals": 0,
        "positive_move_credits": 0,
        "sparring_attempts": 0,
        "checkpoint_attempts": 0,
        "checkpoint_positions": 0,
        "unit_openings": 0,
        "blind_tests": 0,
        "blind_test_positions": 0,
        "games": 1,
        "games_disowned": 0,
        "positions": 1,
        "engine_analyses": 1,
        "review_moves": 0,
        "analysis_jobs": 1,
        "lesson_opportunities": 1,
        "evidence": 0,
        "profile_observations": 0,
        "lesson_attempts": 0,
        "transfer_measurements": 0,
        "skill_states": 0,
        "review_schedules": 0,
        "schedule_review_observations": 0,
        "study_sessions": 0,
        "content_attempts": 0,
        "uncounted_content_attempts": 0,
        "puzzle_runs": 0,
        "puzzle_mode_bindings": 0,
        "repertoires": 0,
        "repertoire_attempts": 0,
        "puzzle_rating": 0,
        "puzzle_daily_sets": 0,
        "puzzle_daily_slots": 0,
        "puzzle_rating_events": 0,
        "coach_student_links": 0,
    }
    assert data["audit_id"] is None
    assert db_session.get(Player, player_id) is not None
    assert db_session.get(Game, record_ids["game"]) is not None


def test_deletion_confirmed_removes_complete_owned_data(client: TestClient, db_session: Session):
    player_id = "test-delete-confirmed"
    access_token = create_player_token(client, player_id, "Delete User")
    record_ids = create_game_records(db_session, player_id)

    response = client.request(
        "DELETE",
        f"/v1/players/{player_id}/data",
        json={"dry_run": False},
        headers=authorization_header(access_token),
    )
    assert response.status_code == 400

    response = client.request(
        "DELETE",
        f"/v1/players/{player_id}/data",
        json={"dry_run": False, "confirmation": f"delete-{player_id}"},
        headers=authorization_header(access_token),
    )
    assert response.status_code == 200
    data = response.json()
    assert data["dry_run"] is False
    assert data["affected_rows"]["player"] == 1
    assert data["audit_id"] is not None
    assert db_session.get(Player, player_id) is None
    assert db_session.get(PlayerProfile, player_id) is None
    assert db_session.get(Game, record_ids["game"]) is None
    assert db_session.get(PlaySession, record_ids["play_session"]) is None
    assert db_session.get(Position, record_ids["position"]) is None
    assert db_session.get(EngineAnalysis, record_ids["engine_analysis"]) is None
    assert db_session.get(AnalysisJob, record_ids["analysis_job"]) is None
    assert db_session.get(PersistedLessonOpportunity, record_ids["lesson_opportunity"]) is None

    audit = db_session.get(DeletionAudit, data["audit_id"])
    assert audit is not None
    assert audit.player_id == player_id
    assert audit.affected_rows == data["affected_rows"]


def test_deletion_removes_coach_student_links(client: TestClient, db_session: Session):
    coach_id = "test-delete-coach"
    student_id = "test-delete-student"
    create_player_token(client, coach_id, "Coach")
    student_token = create_player_token(client, student_id, "Student")
    link_response = client.post(
        f"/v1/coaches/{coach_id}/students/{student_id}",
        headers=authorization_header(student_token),
    )
    assert link_response.status_code == 201

    dry_run = client.request(
        "DELETE",
        f"/v1/players/{student_id}/data",
        json={"dry_run": True},
        headers=authorization_header(student_token),
    )
    assert dry_run.status_code == 200
    assert dry_run.json()["affected_rows"]["coach_student_links"] == 1
    assert db_session.get(CoachStudentLink, (coach_id, student_id)) is not None

    response = client.request(
        "DELETE",
        f"/v1/players/{student_id}/data",
        json={"dry_run": False, "confirmation": f"delete-{student_id}"},
        headers=authorization_header(student_token),
    )
    assert response.status_code == 200
    assert response.json()["affected_rows"]["coach_student_links"] == 1
    assert db_session.get(CoachStudentLink, (coach_id, student_id)) is None


def test_deletion_removes_coach_student_links_when_coach_is_deleted(
    client: TestClient, db_session: Session
):
    coach_id = "test-delete-coach"
    student_id = "test-keep-student"
    coach_token = create_player_token(client, coach_id, "Coach")
    student_token = create_player_token(client, student_id, "Student")
    link_response = client.post(
        f"/v1/coaches/{coach_id}/students/{student_id}",
        headers=authorization_header(student_token),
    )
    assert link_response.status_code == 201

    response = client.request(
        "DELETE",
        f"/v1/players/{coach_id}/data",
        json={"dry_run": False, "confirmation": f"delete-{coach_id}"},
        headers=authorization_header(coach_token),
    )
    assert response.status_code == 200
    assert response.json()["affected_rows"]["coach_student_links"] == 1
    assert db_session.get(CoachStudentLink, (coach_id, student_id)) is None


def test_import_restores_a_coach_link_only_for_its_student(
    client: TestClient, db_session: Session
) -> None:
    coach_id = "test-import-coach"
    student_id = "test-import-student"
    coach = authorization_header(create_player_token(client, coach_id, "Coach"))
    student = authorization_header(create_player_token(client, student_id, "Student"))
    shared = client.post(f"/v1/coaches/{coach_id}/students/{student_id}", headers=student)
    assert shared.status_code == 201
    coach_archive = client.post("/v1/exports", json={"player_id": coach_id}, headers=coach).json()
    student_archive = client.post(
        "/v1/exports", json={"player_id": student_id}, headers=student
    ).json()
    assert coach_archive["coach_student_links"]
    assert student_archive["coach_student_links"]

    # The student stops sharing; the coach's older export must not undo it.
    stopped = client.delete(f"/v1/coaches/{coach_id}/students/{student_id}", headers=student)
    assert stopped.status_code == 204
    deleted = client.request(
        "DELETE",
        f"/v1/players/{coach_id}/data",
        json={"dry_run": False, "confirmation": f"delete-{coach_id}"},
        headers=coach,
    )
    assert deleted.status_code == 200
    assert client.post("/v1/imports", json=coach_archive, headers=coach).status_code == 200
    db_session.expire_all()
    assert db_session.get(CoachStudentLink, (coach_id, student_id)) is None
    assert (
        client.get(f"/v1/coaches/{coach_id}/students/{student_id}", headers=coach).status_code
        == 404
    )

    # The student's own archive restores their choice to share.
    deleted = client.request(
        "DELETE",
        f"/v1/players/{student_id}/data",
        json={"dry_run": False, "confirmation": f"delete-{student_id}"},
        headers=student,
    )
    assert deleted.status_code == 200
    assert client.post("/v1/imports", json=student_archive, headers=student).status_code == 200
    db_session.expire_all()
    assert db_session.get(CoachStudentLink, (coach_id, student_id)) is not None


def test_deletion_preserves_shared_game_for_other_player(client: TestClient, db_session: Session):
    deleting_player_id = "test-delete-shared"
    remaining_player_id = "test-keep-shared"
    access_tokens = {
        player_id: create_player_token(client, player_id, player_id)
        for player_id in (deleting_player_id, remaining_player_id)
    }

    game = Game(pgn="1. e4 e5")
    db_session.add(game)
    db_session.commit()
    db_session.refresh(game)
    deleting_session = PlaySession(player_id=deleting_player_id, game_id=game.id)
    remaining_session = PlaySession(player_id=remaining_player_id, game_id=game.id)
    db_session.add(deleting_session)
    db_session.add(remaining_session)
    db_session.commit()

    response = client.request(
        "DELETE",
        f"/v1/players/{deleting_player_id}/data",
        json={
            "dry_run": False,
            "confirmation": f"delete-{deleting_player_id}",
        },
        headers=authorization_header(access_tokens[deleting_player_id]),
    )
    assert response.status_code == 200
    assert response.json()["affected_rows"]["games"] == 0
    assert db_session.get(Game, game.id) is not None
    assert db_session.get(PlaySession, deleting_session.id) is None
    assert db_session.get(PlaySession, remaining_session.id) is not None


def test_lifecycle_rejects_requests_without_player_token(client: TestClient, db_session: Session):
    player_id = "test-token-required"
    response = client.post(
        "/v1/players",
        json={"id": player_id, "display_name": "Protected User", "preferences": {}},
    )
    assert response.status_code == 200
    create_game_records(db_session, player_id)

    response = client.request(
        "DELETE",
        f"/v1/players/{player_id}/data",
        json={"dry_run": True},
    )

    assert response.status_code == 401


def test_deletion_past_sqlites_variable_limit_removes_every_owned_row(
    client: TestClient, db_session: Session
) -> None:
    player_id, other_id = "many-positions-delete", "many-positions-keep"
    token = create_player_token(client, player_id, "Many positions")
    create_player_token(client, other_id, "Keeps playing")
    records = create_game_records(db_session, player_id)
    fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
    extra = [uuid4() for _ in range(SQLITE_VARIABLE_LIMIT + 233)]
    db_session.execute(
        insert(Position),
        [
            {
                "id": position_id,
                "game_id": records["game"],
                "fen": fen,
                "side_to_move": "w",
                "canonical_id": fen,
            }
            for position_id in extra
        ],
    )
    db_session.execute(insert(EngineAnalysis), [{"position_id": key} for key in extra])
    shared = Game(pgn="1. d4 d5", owner_player_id=player_id, owner_color="white")
    db_session.add(shared)
    db_session.commit()
    shared_session = PlaySession(player_id=other_id, game_id=shared.id)
    shared_position = Position(game_id=shared.id, fen=fen, side_to_move="w", canonical_id=fen)
    db_session.add_all([shared_session, shared_position])
    db_session.commit()
    other = create_game_records(db_session, other_id)
    owned_positions = len(extra) + 1

    with sqlite_variable_limit(db_session):
        dry_run = client.request(
            "DELETE",
            f"/v1/players/{player_id}/data",
            json={"dry_run": True},
            headers=authorization_header(token),
        )
        assert dry_run.status_code == 200, dry_run.text
        counts = dry_run.json()["affected_rows"]
        assert counts["positions"] == counts["engine_analyses"] == owned_positions
        assert (counts["games"], counts["games_disowned"]) == (1, 1)
        assert (counts["analysis_jobs"], counts["lesson_opportunities"]) == (1, 1)

        deletion = client.request(
            "DELETE",
            f"/v1/players/{player_id}/data",
            json={"dry_run": False, "confirmation": f"delete-{player_id}"},
            headers=authorization_header(token),
        )
        assert deletion.status_code == 200, deletion.text
        assert deletion.json()["affected_rows"] == counts

    db_session.expire_all()
    assert db_session.get(Player, player_id) is None
    assert db_session.get(Game, records["game"]) is None
    count = select(func.count()).select_from(Position)
    assert db_session.exec(count.where(col(Position.game_id) == records["game"])).one() == 0
    # What remains is the other player's game graph and the shared game's position.
    assert db_session.exec(count).one() == 2
    assert db_session.exec(select(func.count()).select_from(EngineAnalysis)).one() == 1
    for model, key in (
        (Game, "game"),
        (PlaySession, "play_session"),
        (Position, "position"),
        (EngineAnalysis, "engine_analysis"),
        (AnalysisJob, "analysis_job"),
        (PersistedLessonOpportunity, "lesson_opportunity"),
    ):
        assert db_session.get(model, other[key]) is not None, model
    disowned = db_session.get(Game, shared.id)
    assert disowned is not None
    assert (disowned.owner_player_id, disowned.pgn, disowned.white) == (None, "", "Anonymous")
    assert db_session.get(PlaySession, shared_session.id) is not None
    assert db_session.get(Position, shared_position.id) is not None


def test_deletion_failing_partway_through_its_batches_leaves_every_row(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    player_id = "batched-delete-failure"
    token = create_player_token(client, player_id, "Failure")
    for _ in range(2):
        create_game_records(db_session, player_id)
    before = snapshot(db_session)
    monkeypatch.setattr("spot64.core.batches.IN_BATCH_SIZE", 1)
    position_deletes = 0

    def fail_on_second_position_delete(
        _conn: Any, _cursor: Any, statement: str, _parameters: Any, _context: Any, _many: bool
    ) -> None:
        nonlocal position_deletes
        if statement.lstrip().lower().startswith("delete from position "):
            position_deletes += 1
            if position_deletes == 2:
                raise RuntimeError("injected position deletion failure")

    engine = db_session.get_bind()
    event.listen(engine, "after_cursor_execute", fail_on_second_position_delete)
    try:
        with pytest.raises(RuntimeError, match="injected position deletion failure"):
            client.request(
                "DELETE",
                f"/v1/players/{player_id}/data",
                json={"dry_run": False, "confirmation": f"delete-{player_id}"},
                headers=authorization_header(token),
            )
    finally:
        event.remove(engine, "after_cursor_execute", fail_on_second_position_delete)
    # The request's session closes without committing, as get_session's does.
    db_session.rollback()

    assert position_deletes == 2
    assert snapshot(db_session) == before


def test_lifecycle_rejects_other_player_token(client: TestClient, db_session: Session):
    victim_id = "test-token-victim"
    victim_token = create_player_token(client, victim_id, "Victim")
    other_token = create_player_token(client, "test-token-other", "Other")
    record_ids = create_game_records(db_session, victim_id)

    response = client.post(
        "/v1/exports",
        json={"player_id": victim_id},
        headers=authorization_header(other_token),
    )
    assert response.status_code == 403

    response = client.request(
        "DELETE",
        f"/v1/players/{victim_id}/data",
        json={"dry_run": False, "confirmation": f"delete-{victim_id}"},
        headers=authorization_header(other_token),
    )
    assert response.status_code == 403
    assert db_session.get(Player, victim_id) is not None
    assert db_session.get(Game, record_ids["game"]) is not None

    response = client.request(
        "DELETE",
        f"/v1/players/{victim_id}/data",
        json={"dry_run": True},
        headers=authorization_header(victim_token),
    )
    assert response.status_code == 200


def test_import_rejects_cross_player_records(client: TestClient, db_session: Session):
    player_id = "test-import-owner"
    access_token = create_player_token(client, player_id, "Import Owner")
    victim_id = "test-import-victim"
    create_player_token(client, victim_id, "Victim")

    response = client.post(
        "/v1/exports",
        json={"player_id": player_id},
        headers=authorization_header(access_token),
    )
    assert response.status_code == 200
    archive = response.json()
    archive["skill_states"] = [{"player_id": victim_id, "concept_code": "tactics.fork"}]

    response = client.request(
        "DELETE",
        f"/v1/players/{player_id}/data",
        json={"dry_run": False, "confirmation": f"delete-{player_id}"},
        headers=authorization_header(access_token),
    )
    assert response.status_code == 200

    response = client.post(
        "/v1/imports",
        json=archive,
        headers=authorization_header(access_token),
    )

    assert response.status_code == 400


def test_lifecycle_does_not_reveal_player_existence_without_token(client: TestClient):
    response = client.post("/v1/exports", json={"player_id": "missing-player"})
    assert response.status_code == 401

    response = client.request(
        "DELETE",
        "/v1/players/missing-player/data",
        json={"dry_run": True},
    )
    assert response.status_code == 401


def test_reports_endpoints(client: TestClient, db_session: Session):
    player_id = "test-reports-user"
    player_response = client.post(
        "/v1/players",
        json={"id": player_id, "display_name": "Reports User", "preferences": {}},
    )
    assert player_response.status_code == 200
    headers = authorization_header(player_response.json()["access_token"])

    for endpoint in ("progress", "evidence", "patterns"):
        response = client.get(f"/v1/players/{player_id}/{endpoint}", headers=headers)
        assert response.status_code == 200

    response = client.get(f"/v1/players/{player_id}/evidence")
    assert response.status_code == 401

    for endpoint in ("weekly", "openings"):
        response = client.get(
            f"/v1/reports/{endpoint}?player_id={player_id}",
            headers=headers,
        )
        assert response.status_code == 200

        response = client.get(f"/v1/reports/{endpoint}?player_id={player_id}")
        assert response.status_code == 401


def test_import_rejects_invalid_game_owner_color(client: TestClient, db_session: Session) -> None:
    archive, access_token = export_then_delete_player_data(
        client, db_session, "invalid-owner-color"
    )
    archive["games"][0]["owner_color"] = "purple"
    response = client.post("/v1/imports", json=archive, headers=authorization_header(access_token))
    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid archive: malformed field owner_color in games"
