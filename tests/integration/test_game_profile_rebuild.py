from __future__ import annotations

from datetime import UTC, datetime, timedelta

import chess
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from spot64.api.game_profile_rebuild import rebuild_game_profile
from spot64.api.models import Player, PlayerProfile
from spot64.api.onboarding import utc
from spot64.chess.analysis.credit_models import PositiveMoveCredit
from spot64.chess.analysis.models import EngineAnalysis, PersistedLessonOpportunity
from spot64.chess.games.models import Game
from spot64.chess.positions.models import Position
from spot64.content.models import ContentAttempt, ContentItem, LessonAttempt, StudySession
from spot64.learning.profiling.models import ProfileObservation, SkillState
from spot64.learning.progress import RESET_AT_KEY
from spot64.learning.scheduling.spaced_repetition import ReviewSchedule

OWNER = "profile-replay-owner"
SKILL = "threat_processing.missed_capture"
START = datetime(2026, 7, 1, tzinfo=UTC)


def _day(offset: int) -> datetime:
    return START + timedelta(days=offset)


def _game_source(session: Session, created_at: datetime) -> tuple[Game, Position, EngineAnalysis]:
    game = Game(pgn="", owner_player_id=OWNER, created_at=created_at)
    session.add(game)
    session.flush()
    position = Position(
        game_id=game.id,
        fen=chess.STARTING_FEN,
        canonical_id=chess.Board().epd(),
        side_to_move="w",
    )
    session.add(position)
    session.flush()
    analysis = EngineAnalysis(position_id=position.id)
    session.add(analysis)
    session.flush()
    return game, position, analysis


def _diagnosis(
    game: Game, position: Position, skill: str, at: datetime, *, retired: bool = False
) -> ProfileObservation:
    return ProfileObservation(
        player_id=OWNER,
        game_id=str(game.id),
        position_id=str(position.id),
        skill_id=skill,
        observed_at=at,
        retired_at=_day(100) if retired else None,
        retirement_reason="taxonomy retired" if retired else None,
    )


def _credit(
    game: Game, position: Position, analysis: EngineAnalysis, at: datetime
) -> PositiveMoveCredit:
    return PositiveMoveCredit(
        player_id=OWNER,
        game_id=game.id,
        canonical_id=position.canonical_id,
        skill_id=SKILL,
        ply=1,
        source_analysis_id=analysis.id,
        reached_analysis_id=analysis.id,
        proof={},
        credited_at=at,
    )


def _lesson(
    session: Session,
    game: Game,
    position: Position,
    *,
    skill: str = SKILL,
    has_schedule: bool = True,
) -> tuple[StudySession, PersistedLessonOpportunity]:
    study = StudySession(player_id=OWNER, domain="game_lessons")
    opportunity = PersistedLessonOpportunity(
        game_id=game.id,
        source_position_id=position.id,
        player_id=OWNER,
        verification_status="verified",
        lesson_spec={"diagnosis": {"primary": skill}},
    )
    session.add(study)
    session.add(opportunity)
    session.flush()
    if has_schedule:
        session.add(
            ReviewSchedule(
                player_id=OWNER, item_id=str(opportunity.id), skill_id=skill, next_review_at=START
            )
        )
    return study, opportunity


def _attempt(
    study: StudySession,
    opportunity: PersistedLessonOpportunity,
    at: datetime,
    *,
    success: bool,
    result: str = "applied",
) -> LessonAttempt:
    return LessonAttempt(
        session_id=study.id,
        player_id=OWNER,
        lesson_id=str(opportunity.id),
        opportunity_id=opportunity.id,
        source_kind="persisted_opportunity",
        elapsed_ms=10,
        hints_used=1,
        success=success,
        grading_status="verified",
        profile_update_result=result,
        completed_at=at,
    )


def _content(session: Session, skill: str, at: datetime, *, domain: str = "famous_games") -> None:
    item = ContentItem(
        domain=domain,
        provenance="test",
        licence="CC0",
        skill_mapping={skill: 0.5, "ignored_zero_weight": 0},
    )
    session.add(item)
    session.flush()
    session.add(
        ContentAttempt(
            item_id=item.id,
            player_id=OWNER,
            success=True,
            hint_assisted=True,
            completed_at=at,
        )
    )


def _assert_skill(session: Session, expected: SkillState) -> None:
    actual = session.get(SkillState, (OWNER, expected.concept_code))
    assert actual is not None
    assert (actual.alpha, actual.beta) == pytest.approx((expected.alpha, expected.beta))
    assert (actual.prior_alpha, actual.prior_beta) == (expected.prior_alpha, expected.prior_beta)
    assert actual.last_updated is not None and expected.last_updated is not None
    assert utc(actual.last_updated) == utc(expected.last_updated)


def test_rebuild_replays_surviving_sources_instead_of_retaining_deleted_evidence(
    db_session: Session,
) -> None:
    session = db_session
    session.add(Player(id=OWNER))
    session.flush()
    session.add(PlayerProfile(player_id=OWNER))
    game, position, analysis = _game_source(session, START)
    removed, removed_position, _ = _game_source(session, START)
    removed_diagnosis = _diagnosis(removed, removed_position, SKILL, _day(3))
    removed_only = _diagnosis(removed, removed_position, "removed-only", _day(3))
    session.add_all([removed_diagnosis, removed_only])
    session.add(_diagnosis(game, position, SKILL, _day(1)))
    session.add(_credit(game, position, analysis, _day(30)))
    study, opportunity = _lesson(session, game, position)
    session.add(_attempt(study, opportunity, _day(10), success=True))
    session.add(_attempt(study, opportunity, _day(40), success=False, result="skipped_retired"))
    _content(session, SKILL, _day(20))
    _content(session, "puzzle-only", _day(50), domain="puzzles")
    session.add_all(
        [
            SkillState(
                player_id=OWNER,
                concept_code=SKILL,
                alpha=20,
                beta=12,
                prior_alpha=2,
                prior_beta=3,
            ),
            SkillState(player_id=OWNER, concept_code="removed-only", beta=2),
            SkillState(player_id="other-player", concept_code=SKILL, alpha=10),
        ]
    )
    session.commit()
    session.delete(removed_diagnosis)
    session.delete(removed_only)

    rebuild_game_profile(session, OWNER)

    expected = SkillState(
        player_id=OWNER, concept_code=SKILL, alpha=2, beta=3, prior_alpha=2, prior_beta=3
    )
    expected.apply_observation(success=False, timestamp=_day(1))
    expected.apply_observation(success=True, hint_assisted=True, timestamp=_day(10))
    expected.apply_observation(success=True, hint_assisted=True, timestamp=_day(20))
    expected.apply_observation(success=True, timestamp=_day(30))
    _assert_skill(session, expected)
    assert session.exec(
        select(SkillState.concept_code).where(SkillState.player_id == OWNER)
    ).all() == [SKILL]
    other = session.get(SkillState, ("other-player", SKILL))
    assert other is not None and other.alpha == 10
    # Neither the ledger deletion nor rebuild commits the caller's transaction.
    session.rollback()
    assert (
        session.get(ProfileObservation, (OWNER, str(removed.id), str(removed_position.id), SKILL))
        is not None
    )
    original = session.get(SkillState, (OWNER, SKILL))
    assert original is not None and original.alpha == 20


def test_rebuild_preserves_reset_boundary_but_keeps_new_attempts_on_old_games(
    db_session: Session,
) -> None:
    session = db_session
    session.add(Player(id=OWNER, preferences={RESET_AT_KEY: _day(5).isoformat()}))
    session.flush()
    session.add(PlayerProfile(player_id=OWNER))
    old_game, old_position, old_analysis = _game_source(session, START)
    new_game, new_position, new_analysis = _game_source(session, _day(6))
    session.add_all(
        [
            _diagnosis(old_game, old_position, SKILL, _day(10)),
            _credit(old_game, old_position, old_analysis, _day(11)),
            _diagnosis(new_game, new_position, SKILL, _day(12)),
            _credit(new_game, new_position, new_analysis, _day(13)),
        ]
    )
    study, opportunity = _lesson(session, old_game, old_position)
    session.add(_attempt(study, opportunity, _day(2), success=False))
    session.add(_attempt(study, opportunity, _day(14), success=True))
    _content(session, "old-content", _day(2))
    session.flush()

    rebuild_game_profile(session, OWNER)

    expected = SkillState(
        player_id=OWNER, concept_code=SKILL, alpha=3, beta=2, prior_alpha=3, prior_beta=2
    )
    expected.apply_observation(success=False, timestamp=_day(12))
    expected.apply_observation(success=True, timestamp=_day(13))
    expected.apply_observation(success=True, hint_assisted=True, timestamp=_day(14))
    _assert_skill(session, expected)
    assert session.get(SkillState, (OWNER, "old-content")) is None


def test_rebuild_keeps_retirement_and_historical_applied_skill_semantics(
    db_session: Session,
) -> None:
    session = db_session
    session.add(Player(id=OWNER))
    session.flush()
    session.add(PlayerProfile(player_id=OWNER))
    game, position, _ = _game_source(session, START)
    session.add_all(
        [
            SkillState(
                player_id=OWNER,
                concept_code=skill,
                alpha=7,
                beta=9,
                retired_at=_day(100),
                retirement_reason="taxonomy retired",
            )
            for skill in ("retired", "retired-removed")
        ]
    )
    session.add(_diagnosis(game, position, "retired", _day(1), retired=True))
    session.add(_diagnosis(game, position, "retired-observation-only", _day(1), retired=True))
    # A recorded historical grade is not rescored through today's trust table;
    # old archives can identify it through the original diagnosis, without FSRS.
    study, opportunity = _lesson(
        session, game, position, skill="historical.skill", has_schedule=False
    )
    session.add(_attempt(study, opportunity, _day(2), success=True))
    session.flush()

    rebuild_game_profile(session, OWNER)

    retired = session.get(SkillState, (OWNER, "retired"))
    assert retired is not None and retired.retired_at is not None
    assert retired.retirement_reason == "taxonomy retired"
    assert (retired.alpha, retired.beta) == (1, 2)
    tombstone = session.get(SkillState, (OWNER, "retired-removed"))
    assert tombstone is not None and tombstone.retired_at is not None
    assert (tombstone.alpha, tombstone.beta, tombstone.last_updated) == (1, 1, None)
    assert session.get(SkillState, (OWNER, "retired-observation-only")) is None
    historical = session.get(SkillState, (OWNER, "historical.skill"))
    assert historical is not None and historical.retired_at is None
    assert (historical.alpha, historical.beta) == (3.5, 2)


def test_deletion_rebuild_does_not_score_a_famous_game_retry(
    client: TestClient, db_session: Session
) -> None:
    owner = client.post("/v1/players", json={"id": OWNER})
    assert owner.status_code == 200, owner.text
    headers = {"Authorization": f"Bearer {owner.json()['access_token']}"}
    game, _, _ = _game_source(db_session, START)
    removed_game_id = str(game.id)
    db_session.commit()

    url = "/v1/content/famous-games/morphy-opera-1858/attempts"
    attempt = {"player_id": OWNER, "decision_id": "opera-open-lines", "hint_assisted": False}
    first = client.post(
        url, headers=headers, json={**attempt, "response_payload": {"revealed": True}}
    )
    assert first.status_code == 200, first.text
    assert first.json()["scored"] is True
    repeated = client.post(
        url, headers=headers, json={**attempt, "response_payload": {"move": "Nxb5"}}
    )
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["scored"] is False

    def skills() -> dict[str, tuple[float, float, datetime | None]]:
        db_session.expire_all()
        return {
            skill.concept_code: (skill.alpha, skill.beta, skill.last_updated)
            for skill in db_session.exec(
                select(SkillState).where(SkillState.player_id == OWNER)
            ).all()
        }

    before = skills()
    assert before
    deleted = client.post("/v1/games/delete", headers=headers, json={"game_ids": [removed_game_id]})
    assert deleted.status_code == 200, deleted.text
    assert skills() == before
