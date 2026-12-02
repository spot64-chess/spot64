from __future__ import annotations

import io
import sqlite3
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Any
from uuid import UUID, uuid4
from zipfile import ZipFile

import chess
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, func, insert
from sqlmodel import Session, select

from spot64.api.app import app
from spot64.api.game_deletion import delete_owned_games
from spot64.api.middleware import IdempotencyRecord
from spot64.api.models import PlayerProfile
from spot64.api.play import BOT_POLICY_VERSION
from spot64.chess.analysis import jobs
from spot64.chess.analysis.models import (
    AnalysisJob,
    EngineAnalysis,
    GameMoveReview,
    PersistedLessonOpportunity,
)
from spot64.chess.analysis.orchestration import FastPassResult
from spot64.chess.games.clock_models import PlayClock
from spot64.chess.games.models import Game, PlaySession
from spot64.chess.positions.models import Position
from spot64.content.models import ContentItem, LessonAttempt
from spot64.content.puzzle_practice import lock_puzzle_player
from spot64.learning.evidence.models import Evidence
from spot64.learning.habit_models import PatternAward, PatternAwardEvidence, PatternTarget
from spot64.learning.profiling.models import ProfileObservation, SkillState
from spot64.learning.profiling.profile_update import apply_analysis_observation
from spot64.learning.progress import progress_generation
from spot64.learning.scheduling.spaced_repetition import ReviewSchedule, ScheduleReviewObservation
from spot64.persistence.database import get_session
from tests.integration.test_data_lifecycle import create_game_records
from tests.integration.test_lesson_attempts import create_persisted_lesson
from tests.integration.test_pattern_recurrence import (
    TRAINING,
    complete_failed_puzzle,
    read_pattern,
    seed_online_game,
    seed_puzzle,
)
from tests.integration.test_puzzle_lifecycle import seed_puzzle_run

OWNER = "delete-owner"
OTHER = "delete-other"
SKILL = "threat_processing.missed_capture"
PGN = '[Event "Deletion test"]\n[White "White"]\n[Black "Black"]\n[Result "*"]\n\n1. e4 e5 *\n'


def register(client: TestClient, player: str) -> dict[str, str]:
    response = client.post("/v1/players", json={"id": player})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def import_game(
    client: TestClient, auth: dict[str, str], player: str = OWNER, pgn: str = PGN
) -> str:
    response = client.post(
        "/v1/games", headers=auth, json={"player_id": player, "owner_color": "white", "pgn": pgn}
    )
    assert response.status_code == 200, response.text
    return str(response.json()["id"])


def test_pasting_the_same_game_again_points_to_the_saved_copy(client: TestClient) -> None:
    owner = register(client, OWNER)
    other = register(client, OTHER)
    first = import_game(client, owner)

    again = client.post(
        "/v1/games", headers=owner, json={"player_id": OWNER, "owner_color": "white", "pgn": PGN}
    )
    assert again.status_code == 409
    assert again.json()["detail"] == {
        "code": "duplicate_game",
        "message": "This game is already in your games.",
        "game_id": first,
    }
    assert game_ids(client, owner) == {first}
    # Another player's copy is theirs. The same moves from the other side, at another event
    # or on another date are new games for the owner.
    import_game(client, other, OTHER)
    black_side = client.post(
        "/v1/games", headers=owner, json={"player_id": OWNER, "owner_color": "black", "pgn": PGN}
    )
    assert black_side.status_code == 200, black_side.text
    import_game(client, owner, pgn=PGN.replace("Deletion test", "Rematch"))
    import_game(client, owner, pgn=PGN.replace('[Result "*"]', '[Date "2026.01.02"]\n[Result "*"]'))
    assert len(game_ids(client, owner)) == 4


def test_simultaneous_pastes_of_the_same_game_save_one_copy(
    client: TestClient, db_session: Session
) -> None:
    owner = register(client, OWNER)
    engine = db_session.get_bind()
    assert isinstance(engine, Engine)
    previous = app.dependency_overrides[get_session]

    def independent_session() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    def slow_game_insert(*args: Any) -> None:
        # Hold every request between its duplicate check and its insert, so an unfenced
        # check lets all of them pass before any copy is saved.
        if args[2].startswith("INSERT INTO game "):
            time.sleep(0.2)

    app.dependency_overrides[get_session] = independent_session
    event.listen(engine, "before_cursor_execute", slow_game_insert)
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            statuses = list(
                pool.map(
                    lambda _: (
                        client.post(
                            "/v1/games",
                            headers=owner,
                            json={"player_id": OWNER, "owner_color": "white", "pgn": PGN},
                        ).status_code
                    ),
                    range(8),
                )
            )
    finally:
        event.remove(engine, "before_cursor_execute", slow_game_insert)
        app.dependency_overrides[get_session] = previous
    assert sorted(statuses) == [200] + [409] * 7
    assert len(game_ids(client, owner)) == 1


def game_ids(client: TestClient, auth: dict[str, str], player: str = OWNER) -> set[str]:
    response = client.get(f"/v1/players/{player}/games", headers=auth)
    assert response.status_code == 200, response.text
    return {item["id"] for item in response.json()["items"]}


def delete_games(client: TestClient, auth: dict[str, str], ids: list[str]) -> list[str]:
    response = client.post("/v1/games/delete", json={"game_ids": ids}, headers=auth)
    assert response.status_code == 200, response.text
    deleted = response.json()["deleted_game_ids"]
    assert set(deleted) == set(ids)
    assert len(deleted) == len(set(ids))
    return response.json()["deleted_session_ids"]


@pytest.mark.parametrize("reset_all", [False, True], ids=["bulk-delete", "reset-all"])
def test_deletes_large_analysed_library(
    client: TestClient, db_session: Session, reset_all: bool
) -> None:
    auth = register(client, OWNER)
    other_auth = register(client, OTHER)
    other_game = import_game(client, other_auth, OTHER)
    game_ids_to_delete = [uuid4() for _ in range(520)]
    db_session.execute(
        insert(Game),
        [
            {"id": game_id, "owner_player_id": OWNER, "owner_color": "white", "pgn": PGN}
            for game_id in game_ids_to_delete
        ],
    )
    board = chess.Board()
    fen, canonical = board.fen(), board.epd()
    position_ids = []
    for game_id in game_ids_to_delete:
        ids = [uuid4() for _ in range(70)]
        position_ids.extend(ids)
        db_session.execute(
            insert(Position),
            [
                {
                    "id": position_id,
                    "game_id": game_id,
                    "fen": fen,
                    "side_to_move": "w",
                    "canonical_id": canonical,
                }
                for position_id in ids
            ],
        )
    db_session.execute(
        insert(EngineAnalysis), [{"position_id": position_id} for position_id in position_ids]
    )
    db_session.execute(
        insert(AnalysisJob),
        [{"game_id": game_id, "status": "completed"} for game_id in game_ids_to_delete],
    )
    db_session.commit()
    assert db_session.exec(select(func.count()).select_from(Position)).one() == 36_400

    # Test the game's and positions' bind budgets even on SQLite builds that
    # ship a much higher default limit than the production desktop version.
    connection = db_session.connection().connection.driver_connection
    assert isinstance(connection, sqlite3.Connection)
    previous = connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 510)
    try:
        if reset_all:
            response = client.post(
                f"/v1/players/{OWNER}/progress/reset",
                headers=auth,
                json={"confirmation": "RESET PROGRESS", "delete_all_games": True},
            )
            assert response.status_code == 200, response.text
            assert response.json()["cleared"]["games"] == len(game_ids_to_delete)
        else:
            delete_games(client, auth, [str(game_id) for game_id in game_ids_to_delete])
    finally:
        connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, previous)

    assert game_ids(client, auth) == set()
    assert game_ids(client, other_auth, OTHER) == {other_game}
    for model in (Position, EngineAnalysis, AnalysisJob):
        assert db_session.exec(select(func.count()).select_from(model)).one() == 0


def test_delete_game_is_owner_only_and_hides_missing_and_foreign_games(
    client: TestClient, db_session: Session
) -> None:
    owner = register(client, OWNER)
    other = register(client, OTHER)
    game_id = import_game(client, owner)
    missing = str(uuid4())
    ownerless = Game(pgn=PGN)
    db_session.add(ownerless)
    db_session.commit()
    ownerless_id = str(ownerless.id)

    assert client.delete(f"/v1/games/{game_id}").status_code == 401
    missing_response = client.delete(f"/v1/games/{missing}", headers=other)
    foreign_response = client.delete(f"/v1/games/{game_id}", headers=other)
    ownerless_response = client.delete(f"/v1/games/{ownerless_id}", headers=other)
    assert (
        missing_response.status_code
        == foreign_response.status_code
        == ownerless_response.status_code
        == 404
    )
    assert missing_response.json() == foreign_response.json() == ownerless_response.json()
    assert client.get(f"/v1/games/{missing}", headers=other).json() == missing_response.json()
    assert game_ids(client, owner) == {game_id}

    response = client.delete(f"/v1/games/{game_id}", headers=owner)
    assert response.status_code == 200, response.text
    assert response.json() == {"deleted_game_ids": [game_id], "deleted_session_ids": []}
    assert game_ids(client, owner) == set()
    assert client.get(f"/v1/games/{game_id}/review", headers=owner).status_code == 404
    assert client.delete(f"/v1/games/{game_id}", headers=owner).json() == missing_response.json()
    assert db_session.get(Game, UUID(ownerless_id)) is not None


def test_bulk_delete_is_all_or_nothing_for_missing_or_foreign_game(client: TestClient) -> None:
    owner = register(client, OWNER)
    other = register(client, OTHER)
    first = import_game(client, owner)
    second = import_game(client, owner, pgn=PGN.replace("1. e4 e5", "1. d4 d5"))
    foreign = import_game(client, other, OTHER)
    missing = str(uuid4())

    assert client.post("/v1/games/delete", json={"game_ids": [first]}).status_code == 401
    responses = [
        client.post("/v1/games/delete", headers=owner, json={"game_ids": [first, invalid, second]})
        for invalid in (missing, foreign)
    ]
    assert all(response.status_code == 404 for response in responses)
    assert responses[0].json() == responses[1].json()
    assert game_ids(client, owner) == {first, second}
    assert game_ids(client, other, OTHER) == {foreign}

    delete_games(client, owner, [first, second])
    assert game_ids(client, owner) == set()
    assert game_ids(client, other, OTHER) == {foreign}


def test_deletion_removes_stale_game_cache_but_preserves_independent_learning_cache(
    client: TestClient, db_session: Session
) -> None:
    auth = register(client, OWNER)
    game_id = import_game(client, auth)
    principal = sha256(auth["Authorization"].encode()).hexdigest()
    game_key = f"POST:/v1/games:{principal}:import"
    expired_lesson_key = f"POST:/v1/learning/lesson-attempts:{principal}:lesson"
    puzzle_key = f"POST:/v1/puzzles/runs:{principal}:start"
    for key, body in (
        (game_key, f'{{"id":"{game_id}"}}'),
        (expired_lesson_key, f'{{"game_id":"{game_id}"}}'),
        (puzzle_key, '{"state":"active"}'),
    ):
        db_session.add(
            IdempotencyRecord(
                idempotency_key=key, status_code=200, response_body=body, headers="{}"
            )
        )
    db_session.commit()

    delete_games(client, auth, [game_id])
    db_session.expire_all()
    assert db_session.get(IdempotencyRecord, game_key) is None
    assert db_session.get(IdempotencyRecord, expired_lesson_key) is None
    assert db_session.get(IdempotencyRecord, puzzle_key) is None
    generation = progress_generation(OWNER, db_session)
    assert generation
    preserved = db_session.get(IdempotencyRecord, f"{puzzle_key}:progress:{generation}")
    assert preserved is not None and preserved.response_body == '{"state":"active"}'


def test_delete_preserves_legacy_shared_game_for_other_players_session(
    client: TestClient, db_session: Session
) -> None:
    owner = register(client, OWNER)
    other = register(client, OTHER)
    game_id = import_game(client, owner)
    owner_play = PlaySession(player_id=OWNER, game_id=UUID(game_id))
    other_play = PlaySession(player_id=OTHER, game_id=UUID(game_id))
    db_session.add_all([owner_play, other_play])
    db_session.commit()
    owner_session_id, other_session_id = owner_play.id, other_play.id

    assert delete_games(client, owner, [game_id]) == [str(owner_session_id)]
    assert game_ids(client, owner) == set()
    assert client.get(f"/v1/games/{game_id}", headers=owner).status_code == 404
    assert client.get(f"/v1/play-sessions/{other_session_id}", headers=other).status_code == 200
    db_session.expire_all()
    assert db_session.get(PlaySession, owner_session_id) is None
    assert db_session.get(PlaySession, other_session_id) is not None
    shared = db_session.get(Game, UUID(game_id))
    assert shared is not None and shared.owner_player_id is None and shared.pgn == ""


def test_inflight_review_backfill_cannot_restore_deleted_sources(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    auth = register(client, OWNER)
    game_id = UUID(import_game(client, auth))
    game = db_session.get(Game, game_id)
    assert game is not None
    move_count = len(game.moves)
    db_session.add(AnalysisJob(game_id=game_id, status="completed"))
    db_session.commit()

    async def delete_during_search(*args: object, **kwargs: object) -> FastPassResult:
        with Session(db_session.get_bind()) as competing:
            lock_puzzle_player(OWNER, competing)
            delete_owned_games(competing, OWNER, {game_id})
            competing.commit()
        return FastPassResult(
            candidates=[],
            evaluations=[
                EngineAnalysis(position_id=uuid4(), raw_result=[{"score_cp": 0, "pv": []}])
                for _ in range(move_count + 1)
            ],
        )

    monkeypatch.setattr(jobs.FastPassOrchestrator, "run_fast_pass", delete_during_search)
    response = client.post(f"/v1/games/{game_id}/review/backfill", headers=auth)
    assert response.status_code == 404, response.text
    db_session.expire_all()
    assert db_session.get(Game, game_id) is None
    assert db_session.exec(select(Position).where(Position.game_id == game_id)).all() == []
    assert (
        db_session.exec(select(GameMoveReview).where(GameMoveReview.game_id == game_id)).all() == []
    )


def test_bulk_delete_rolls_back_all_game_rows_on_failure(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    auth = register(client, OWNER)
    records = [create_game_records(db_session, OWNER) for _ in range(2)]
    ids = [str(record["game"]) for record in records]
    engine = db_session.get_bind()
    monkeypatch.setattr("spot64.api.game_deletion._DELETE_BATCH_SIZE", 1)
    game_deletes = 0

    def fail_after_game_delete(
        _conn: Any,
        _cursor: Any,
        statement: str,
        _parameters: Any,
        _context: Any,
        _many: bool,
    ) -> None:
        nonlocal game_deletes
        if statement.lstrip().lower().startswith("delete from game "):
            game_deletes += 1
            if game_deletes == 2:
                raise RuntimeError("injected game deletion failure")

    event.listen(engine, "after_cursor_execute", fail_after_game_delete)
    try:
        with pytest.raises(RuntimeError, match="injected game deletion failure"):
            client.post("/v1/games/delete", headers=auth, json={"game_ids": ids})
    finally:
        event.remove(engine, "after_cursor_execute", fail_after_game_delete)

    assert game_deletes == 2

    db_session.expire_all()
    assert game_ids(client, auth) == set(ids)
    for record in records:
        assert db_session.get(PlaySession, record["play_session"]) is not None
        assert db_session.get(Position, record["position"]) is not None
        assert db_session.get(EngineAnalysis, record["engine_analysis"]) is not None
        assert db_session.get(AnalysisJob, record["analysis_job"]) is not None
        assert db_session.get(PersistedLessonOpportunity, record["lesson_opportunity"]) is not None


def test_deleting_active_game_ends_play_and_removes_its_clock(
    client: TestClient, db_session: Session
) -> None:
    auth = register(client, OWNER)
    created = client.post(
        "/v1/play-sessions",
        headers=auth,
        json={
            "player_id": OWNER,
            "opponent_config": {"bot_level": "1"},
            "clock_config": {"initial_seconds": 3600, "increment_seconds": 2},
        },
    )
    assert created.status_code == 200, created.text
    play = created.json()
    assert play["status"] == "active"
    session_id, game_id = UUID(play["id"]), play["game_id"]
    clock = db_session.get(PlayClock, session_id)
    assert clock is not None and clock.deadline_at is not None

    assert delete_games(client, auth, [game_id]) == [str(session_id)]

    db_session.expire_all()
    assert db_session.get(Game, UUID(game_id)) is None
    assert db_session.get(PlaySession, session_id) is None
    assert db_session.get(PlayClock, session_id) is None
    assert client.get(f"/v1/play-sessions/{session_id}", headers=auth).status_code == 404
    assert client.post(f"/v1/play-sessions/{session_id}/resume", headers=auth).status_code == 404
    assert game_ids(client, auth) == set()


def test_deleting_game_removes_derived_learning_but_keeps_other_game_and_shared_puzzle(
    client: TestClient, db_session: Session
) -> None:
    auth = register(client, OWNER)
    removed = create_persisted_lesson(db_session, OWNER)
    kept = create_persisted_lesson(db_session, OWNER)
    removed_id, kept_id = removed.id, kept.id
    game_id, kept_game_id = removed.game_id, kept.game_id
    position_id, kept_position_id = removed.source_position_id, kept.source_position_id
    analysis = EngineAnalysis(position_id=position_id)
    job = AnalysisJob(game_id=game_id, status="completed", completed_at=datetime.now(UTC))
    db_session.add_all([analysis, job])
    db_session.commit()
    analysis_id, job_id = analysis.id, job.id
    board = chess.Board()
    board.push_uci("e2e4")
    reached = Position(game_id=game_id, fen=board.fen(), side_to_move="b", canonical_id="after-e4")
    db_session.add(reached)
    db_session.flush()
    reply = EngineAnalysis(position_id=reached.id)
    db_session.add(reply)
    db_session.flush()
    review = GameMoveReview(
        game_id=game_id,
        ply=1,
        source_position_id=position_id,
        reached_position_id=reached.id,
        before_analysis_id=analysis_id,
        after_analysis_id=reply.id,
        move_uci="e2e4",
        san="e4",
        mover="white",
    )
    db_session.add(review)
    db_session.commit()
    reached_id, reply_id, review_id = reached.id, reply.id, review.id
    evidence_id = f"lesson-proof-{position_id}"
    evidence = db_session.get(Evidence, evidence_id)
    assert evidence is not None
    evidence.engine_analysis_id = str(analysis_id)
    db_session.add(evidence)
    db_session.commit()
    target = PatternTarget(player_id=OWNER, code=SKILL, window_game_ids=[str(game_id)])
    db_session.add(target)
    db_session.flush()
    award = PatternAward(
        player_id=OWNER,
        target_id=target.id,
        code=SKILL,
        window_start="2026-11-01",
        game_ids=[str(game_id)],
        awarded_at=datetime.now(UTC),
    )
    db_session.add(award)
    db_session.flush()
    award_evidence = PatternAwardEvidence(
        player_id=OWNER,
        award_id=award.id,
        ordinal=1,
        game_id=game_id,
        analysis_job_id=job_id,
        game_created_at=datetime.now(UTC),
        job_completed_at=datetime.now(UTC),
    )
    db_session.add(award_evidence)
    db_session.commit()
    award_id, award_evidence_id = award.id, award_evidence.id

    puzzle = seed_puzzle_run(db_session, OWNER, solved=True)
    puzzle_item_id = puzzle.item_id
    puzzle_schedule = ReviewSchedule(
        player_id=OWNER, item_id=puzzle_item_id, next_review_at=datetime.now(UTC)
    )
    db_session.add(puzzle_schedule)
    db_session.commit()

    route = f"/v1/games/{game_id}/learning-opportunities?player_id={OWNER}"
    served = client.get(route, headers=auth)
    assert served.status_code == 200, served.text
    assert [lesson["lesson_id"] for lesson in served.json()["lessons"]] == [str(removed_id)]
    recorded = client.post(
        "/v1/learning/lesson-attempts",
        headers=auth,
        json={
            "session_id": served.json()["session_id"],
            "lesson_id": str(removed_id),
            "source_kind": "persisted_opportunity",
            "submitted_move": "e2e4",
            "elapsed_ms": 4200,
            "hints_used": 0,
        },
    )
    assert recorded.status_code == 200, recorded.text
    attempt_id = recorded.json()["id"]
    assert db_session.get(LessonAttempt, attempt_id) is not None
    observations = db_session.exec(
        select(ScheduleReviewObservation).where(ScheduleReviewObservation.source_id == attempt_id)
    ).all()
    assert len(observations) == 1

    assert apply_analysis_observation(
        db_session, OWNER, str(game_id), str(position_id), SKILL, 1500, datetime.now(UTC)
    )
    db_session.commit()

    delete_games(client, auth, [str(game_id)])

    db_session.expire_all()
    for model, key in (
        (Game, game_id),
        (Position, position_id),
        (Position, reached_id),
        (EngineAnalysis, analysis_id),
        (EngineAnalysis, reply_id),
        (GameMoveReview, review_id),
        (AnalysisJob, job_id),
        (PersistedLessonOpportunity, removed_id),
        (Evidence, evidence_id),
        (LessonAttempt, attempt_id),
        (ReviewSchedule, (OWNER, str(removed_id))),
        (ProfileObservation, (OWNER, str(game_id), str(position_id), SKILL)),
        (PatternAward, award_id),
        (PatternAwardEvidence, award_evidence_id),
    ):
        assert db_session.get(model, key) is None, model.__name__
    assert not db_session.exec(
        select(ScheduleReviewObservation).where(ScheduleReviewObservation.source_id == attempt_id)
    ).all()
    assert db_session.get(Game, kept_game_id) is not None
    assert db_session.get(Position, kept_position_id) is not None
    assert db_session.get(Evidence, f"lesson-proof-{kept_position_id}") is not None
    assert db_session.get(ContentItem, puzzle_item_id) is not None
    assert db_session.get(ReviewSchedule, (OWNER, puzzle_item_id)) is not None
    assert db_session.get(ReviewSchedule, (OWNER, str(kept_id))) is not None
    assert game_ids(client, auth) == {str(kept_game_id)}
    assert client.get(route, headers=auth).status_code == 404
    assert client.get(f"/v1/analysis-jobs/{job_id}", headers=auth).status_code == 404
    training = client.get(f"/v1/learning/session?player_id={OWNER}", headers=auth)
    assert training.status_code == 200, training.text
    lesson_ids = {lesson["lesson_id"] for lesson in training.json()["lessons"]}
    assert str(removed_id) not in lesson_ids
    assert str(kept_id) in lesson_ids


def _completed_bot_game(session: Session, player: str, timestamp: datetime, result: str) -> Game:
    game = Game(
        pgn="", owner_player_id=player, owner_color="white", result=result, created_at=timestamp
    )
    session.add(game)
    session.flush()
    session.add(
        PlaySession(
            player_id=player,
            game_id=game.id,
            status="completed",
            assistance_tracking_version=1,
            opponent_config={
                "provider": "stockfish",
                "bot_level": "3",
                "bot_policy_version": BOT_POLICY_VERSION,
                "player_color": "white",
                "initial_ply": "0",
                "custom_start": "false",
            },
        )
    )
    session.commit()
    return game


def _report(client: TestClient, auth: dict[str, str], player: str, route: str) -> dict[str, Any]:
    response = client.get(f"/v1/players/{player}/{route}", headers=auth)
    assert response.status_code == 200, response.text
    return response.json()


def test_skill_profile_and_strength_equal_an_account_that_never_had_deleted_game(
    client: TestClient, db_session: Session
) -> None:
    owner = register(client, OWNER)
    baseline = register(client, OTHER)
    start = datetime(2026, 11, 1, tzinfo=UTC)
    removed_game_id = None
    for player in (OWNER, OTHER):
        profile = db_session.get(PlayerProfile, player)
        assert profile is not None
        for index in range(3):
            if player == OTHER and index == 1:
                continue
            timestamp = start + timedelta(days=index)
            game = _completed_bot_game(
                db_session, player, timestamp, "0-1" if index == 1 else "1-0"
            )
            position = Position(
                game_id=game.id,
                fen=chess.STARTING_FEN,
                canonical_id=f"position-{index}",
                side_to_move="w",
            )
            db_session.add(position)
            db_session.flush()
            assert apply_analysis_observation(
                db_session, player, str(game.id), str(position.id), SKILL, profile.rating, timestamp
            )
            db_session.commit()
            if player == OWNER and index == 1:
                removed_game_id = str(game.id)
    assert removed_game_id is not None
    initial = _report(client, owner, OWNER, "progress")["skills"]
    expected = _report(client, baseline, OTHER, "progress")["skills"]
    assert initial and expected and initial != expected
    assert _report(client, owner, OWNER, "strength")["bot_cohorts"][0]["sample_size"] == 3

    delete_games(client, owner, [removed_game_id])

    assert _report(client, owner, OWNER, "progress")["skills"] == expected
    assert _report(client, owner, OWNER, "strength") == _report(client, baseline, OTHER, "strength")
    db_session.expire_all()
    actual_skill = db_session.get(SkillState, (OWNER, SKILL))
    baseline_skill = db_session.get(SkillState, (OTHER, SKILL))
    assert actual_skill is not None and baseline_skill is not None
    assert (actual_skill.alpha, actual_skill.beta, actual_skill.last_updated) == (
        baseline_skill.alpha,
        baseline_skill.beta,
        baseline_skill.last_updated,
    )


def _coach_evidence_count(client: TestClient, auth: dict[str, str], player: str) -> int:
    response = client.get(f"/v1/players/{player}/progress/coach-packet", headers=auth)
    assert response.status_code == 200, response.text
    with ZipFile(io.BytesIO(response.content)) as packet:
        evidence = packet.read("evidence.pgn").decode()
    return evidence.count('[Event "')


def test_pattern_recurrence_and_coach_packet_exclude_deleted_games(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = register(client, OWNER)
    baseline = register(client, OTHER)
    seed_puzzle(db_session)
    monkeypatch.setattr("spot64.content.puzzle_practice.utc_now", lambda: TRAINING)
    complete_failed_puzzle(client, owner)
    complete_failed_puzzle(client, baseline)
    for player in (OWNER, OTHER):
        for day in (-3, -2, -1, 1, 2, 3):
            seed_online_game(db_session, player, TRAINING + timedelta(days=day), candidates=1)
    extra = seed_online_game(db_session, OWNER, TRAINING - timedelta(days=4), candidates=3)
    initial = read_pattern(client, owner, OWNER)
    expected = read_pattern(client, baseline, OTHER)
    assert initial["before"]["games"] == 4
    assert expected["before"]["games"] == 3
    assert initial["before"]["occurrences"] == expected["before"]["occurrences"] + 3
    initial_evidence = _coach_evidence_count(client, owner, OWNER)
    assert initial_evidence > _coach_evidence_count(client, baseline, OTHER)

    delete_games(client, owner, [str(extra.id)])

    assert read_pattern(client, owner, OWNER) == expected
    assert _coach_evidence_count(client, owner, OWNER) == _coach_evidence_count(
        client, baseline, OTHER
    )


@pytest.mark.parametrize("delete_all_games", [None, False, True])
def test_reset_progress_keeps_games_by_default_and_can_remove_all_games(
    client: TestClient, db_session: Session, delete_all_games: bool | None
) -> None:
    owner = register(client, OWNER)
    other = register(client, OTHER)
    first = import_game(client, owner)
    second = create_game_records(db_session, OWNER)
    second_id = str(second["game"])
    foreign = import_game(client, other, OTHER)
    body: dict[str, str | bool] = {"confirmation": "RESET PROGRESS"}
    if delete_all_games is not None:
        body["delete_all_games"] = delete_all_games
    response = client.post(f"/v1/players/{OWNER}/progress/reset", headers=owner, json=body)
    assert response.status_code == 200, response.text
    assert game_ids(client, owner) == (set() if delete_all_games else {first, second_id})
    assert game_ids(client, other, OTHER) == {foreign}
    db_session.expire_all()
    assert (db_session.get(EngineAnalysis, second["engine_analysis"]) is None) == bool(
        delete_all_games
    )
    assert (
        db_session.get(PersistedLessonOpportunity, second["lesson_opportunity"]) is None
    ) == bool(delete_all_games)


def test_export_import_roundtrip_after_deleting_games(
    client: TestClient, db_session: Session
) -> None:
    auth = register(client, OWNER)
    removed = create_game_records(db_session, OWNER)
    kept = create_game_records(db_session, OWNER)
    delete_games(client, auth, [str(removed["game"])])

    exported = client.post("/v1/exports", json={"player_id": OWNER}, headers=auth)
    assert exported.status_code == 200, exported.text
    archive = exported.json()
    for field, key in (
        ("games", "game"),
        ("positions", "position"),
        ("engine_analyses", "engine_analysis"),
        ("analysis_jobs", "analysis_job"),
        ("lesson_opportunities", "lesson_opportunity"),
        ("play_sessions", "play_session"),
    ):
        assert {row["id"] for row in archive[field]} == {str(kept[key])}

    deleted = client.request(
        "DELETE",
        f"/v1/players/{OWNER}/data",
        headers=auth,
        json={"dry_run": False, "confirmation": f"delete-{OWNER}"},
    )
    assert deleted.status_code == 200, deleted.text
    restored = client.post("/v1/imports", headers=auth, json=archive)
    assert restored.status_code == 200, restored.text
    assert game_ids(client, auth) == {str(kept["game"])}
    db_session.expire_all()
    for model, key in (
        (Game, "game"),
        (Position, "position"),
        (EngineAnalysis, "engine_analysis"),
        (AnalysisJob, "analysis_job"),
        (PersistedLessonOpportunity, "lesson_opportunity"),
        (PlaySession, "play_session"),
    ):
        assert db_session.get(model, kept[key]) is not None
        assert db_session.get(model, removed[key]) is None
