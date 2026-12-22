import asyncio
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any, Literal
from uuid import UUID

import chess
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, ValidationError
from sqlmodel import Session, col, select

from spot64.api.auth import require_player_token
from spot64.api.models import Player
from spot64.api.profile_insights import ProfileInsightsRead, read_profile_insights
from spot64.api.skill_names import skill_name
from spot64.api.variant_games import is_standard
from spot64.chess.analysis.models import (
    AnalysisJob,
    EngineAnalysis,
    GameMoveReview,
    PersistedLessonOpportunity,
)
from spot64.chess.boards import board_from
from spot64.chess.games.models import Game
from spot64.chess.positions.models import Position
from spot64.content.openings.curated import OPENING_FAMILIES
from spot64.content.openings.models import OpeningFamilyPayload
from spot64.content.puzzle_practice import THEME_SKILLS
from spot64.learning.coach_packet import build_coach_packet
from spot64.learning.concept_results import ConceptResultsReport, read_concept_results
from spot64.learning.curriculum import read_path, units_for_code
from spot64.learning.diagnosis.taxonomy.seeds import SEED_CODES
from spot64.learning.diagnosis.trust import TRUSTED_CODES
from spot64.learning.diagnosis.visibility import is_provisional_lesson, visible_game_lesson
from spot64.learning.evidence.models import Evidence
from spot64.learning.pattern_recurrence import (
    PlayerRecurrenceReport,
    read_pattern_recurrence_evidence,
    read_player_recurrence,
)
from spot64.learning.profiling.models import SkillState
from spot64.learning.scheduling.opening_rotation import classify_opening_family
from spot64.learning.scheduling.spaced_repetition import ReviewSchedule
from spot64.learning.tolerance import review_loss
from spot64.persistence.database import get_session

router = APIRouter(tags=["reports"])

RECENT_GAMES = 20


class SkillProgressRead(BaseModel):
    concept: str
    name: str
    mastery: float
    uncertainty: float


class ProgressReport(BaseModel):
    player_id: str
    skills: list[SkillProgressRead]


class EvidenceItemRead(BaseModel):
    evidence_id: str
    kind: str
    position_id: str
    claim: str
    payload: dict[str, Any]
    producer: dict[str, Any]


class EvidenceReport(BaseModel):
    player_id: str
    evidence_items: list[EvidenceItemRead]


class PatternMoveRead(BaseModel):
    game_id: str
    ply: int
    lesson_id: str
    loss: float | None


class DiagnosisPatternSummaryRead(BaseModel):
    """A recurring pattern as a coach sees it: no links to the student's own games or evidence."""

    diagnosis: str
    name: str
    template: str
    occurrence_count: int
    total_occurrences: int
    scored_occurrences: int
    observed_loss: float | None


class RecentMistakeRead(BaseModel):
    """How many of the latest analysed games hold a mistake type at least once."""

    concept: str
    name: str
    games: int


class StudyUnitRead(BaseModel):
    id: str
    title: str


class DiagnosisPatternRead(DiagnosisPatternSummaryRead):
    game_ids: list[str]
    evidence_references: list[str]
    supporting_moves: list[PatternMoveRead]
    practice_themes: list[str]


class PatternsSummaryReport(BaseModel):
    player_id: str
    minimum_occurrences: int
    eligible_game_count: int
    status: Literal["insufficient_data", "no_recurring_diagnosis", "recurring_diagnosis"]
    recurring_diagnoses: list[DiagnosisPatternSummaryRead]
    recent_game_count: int
    recent_mistakes: list[RecentMistakeRead]
    # The types with an occurrence that was found by an engine without a passing result of
    # its own for that type.
    provisional: list[str]


class SkillMoveRead(BaseModel):
    """One of the player's own moves where a skill's mistake was found."""

    game_id: str
    ply: int
    move_number: int
    colour: Literal["white", "black"]
    san: str
    opponent: str
    loss: float | None


class PlayerPatterns(BaseModel):
    player_id: str
    minimum_occurrences: int
    eligible_game_count: int
    status: Literal["insufficient_data", "no_recurring_diagnosis", "recurring_diagnosis"]
    recurring_diagnoses: list[DiagnosisPatternRead]
    # The latest analysed games, newest first as in Your games, and the types found in
    # them, most frequent first. A type that was not found is left out: a game keeps at
    # most five lessons, so its absence is not a zero.
    recent_game_count: int
    recent_mistakes: list[RecentMistakeRead]
    # The types with an occurrence that was found by an engine without a passing result of
    # its own for that type.
    provisional: list[str]
    # Every retained occurrence per skill, recurring or not, costliest first.
    skill_moves: dict[str, list[SkillMoveRead]]


class PatternsReport(PlayerPatterns):
    # Foundations units about each recurring trusted diagnosis, by code; empty when none.
    study_units: dict[str, list[StudyUnitRead]]


def read_player_progress(player_id: str, session: Session) -> ProgressReport:
    player = session.get(Player, player_id)
    if not player:
        raise HTTPException(status_code=404, detail="Player not found")

    skills = session.exec(select(SkillState).where(SkillState.player_id == player_id)).all()
    return ProgressReport(
        player_id=player_id,
        skills=[
            SkillProgressRead(
                concept=skill.concept_code,
                name=skill_name(skill.concept_code),
                mastery=skill.expected_mastery,
                uncertainty=skill.uncertainty,
            )
            for skill in skills
        ],
    )


@router.get("/v1/players/{player_id}/progress", response_model=ProgressReport)
def get_player_progress(
    player_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> ProgressReport:
    require_player_token(request, player_id, session)
    return read_player_progress(player_id, session)


@router.get(
    "/v1/players/{player_id}/progress/pattern-recurrence",
    response_model=PlayerRecurrenceReport,
)
def get_pattern_recurrence(
    player_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> PlayerRecurrenceReport:
    require_player_token(request, player_id, session)
    # FastAPI runs this entire synchronous endpoint in one worker. Keep auth,
    # session access and the detector coroutine off the ASGI request loop.
    return asyncio.run(read_player_recurrence(player_id, session))


@router.get("/v1/players/{player_id}/concepts", response_model=ConceptResultsReport)
def get_player_concepts(
    player_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> ConceptResultsReport:
    require_player_token(request, player_id, session)
    return read_concept_results(player_id, session)


@router.get("/v1/players/{player_id}/progress/coach-packet")
def get_coach_packet(
    player_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> Response:
    require_player_token(request, player_id, session)
    # Like the report, all saved-data access stays in this worker, never ASGI.
    report, evidence = asyncio.run(read_pattern_recurrence_evidence(player_id, session))
    return Response(
        content=build_coach_packet(report, evidence),
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="spot64-coach-packet.zip"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def read_player_evidence(player_id: str, session: Session) -> EvidenceReport:
    if session.get(Player, player_id) is None:
        raise HTTPException(status_code=404, detail="Player not found")

    game_ids = set(session.exec(select(Game.id).where(Game.owner_player_id == player_id)).all())
    if not game_ids:
        return EvidenceReport(player_id=player_id, evidence_items=[])

    position_ids = {
        str(position_id)
        for position_id in session.exec(
            select(Position.id).where(col(Position.game_id).in_(game_ids))
        ).all()
    }
    if not position_ids:
        return EvidenceReport(player_id=player_id, evidence_items=[])

    evidence = session.exec(
        select(Evidence)
        .where(col(Evidence.position_id).in_(position_ids))
        .order_by(Evidence.evidence_id)
    ).all()
    return EvidenceReport(
        player_id=player_id,
        evidence_items=[
            EvidenceItemRead(
                evidence_id=item.evidence_id,
                kind=item.kind,
                position_id=item.position_id,
                claim=item.claim,
                payload=item.payload,
                producer=item.producer,
            )
            for item in evidence
        ],
    )


@router.get("/v1/players/{player_id}/evidence", response_model=EvidenceReport)
def get_player_evidence(
    player_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> EvidenceReport:
    require_player_token(request, player_id, session)
    return read_player_evidence(player_id, session)


@dataclass(frozen=True)
class _GameMove:
    """A move of a game: the position it was made in, as a full FEN, and how it is written."""

    fen: str
    move_number: int
    colour: Literal["white", "black"]
    san: str


@lru_cache(maxsize=4096)
def _game_move(initial_fen: str | None, moves: str) -> _GameMove:
    """The last of the space-separated UCI ``moves``, played from ``initial_fen``.

    The result depends on nothing else, so it never goes stale: the reports read the
    same few moves of the same games again and again.
    """
    board = board_from(initial_fen)
    *before, last = moves.split()
    for move in before:
        board.push_uci(move)
    return _GameMove(
        fen=board.fen(),
        move_number=board.fullmove_number,
        colour="white" if board.turn else "black",
        san=board.san(board.parse_uci(last)),
    )


def _owner_move(game: Game, fen: str) -> tuple[int, _GameMove] | None:
    """The owner's move made in the position ``fen`` and its ply, if the game reached it.

    A full FEN counts its moves, so it can occur at one ply only.
    """
    initial_fen = game.headers.get("FEN")
    start, position = board_from(initial_fen), chess.Board(fen)
    ply = 2 * (position.fullmove_number - start.fullmove_number) + start.turn - position.turn + 1
    if not 1 <= ply <= len(game.moves):
        return None
    move = _game_move(initial_fen, " ".join(game.moves[:ply]))
    return (ply, move) if move.fen == fen and move.colour == game.owner_color else None


def read_player_patterns(player_id: str, session: Session) -> PlayerPatterns:
    """Project retained trusted owner evidence without engines or learning writes.

    Presence is descriptive, not a result/strength or statistical claim. Full
    source FEN replay supplies occurrence links even before review backfill;
    only stored, correctly joined review probabilities supply A8 costs.
    """
    if session.get(Player, player_id) is None:
        raise HTTPException(status_code=404, detail="Player not found")

    games = {
        game.id: game
        for game in session.exec(
            select(Game)
            .join(AnalysisJob, col(AnalysisJob.game_id) == Game.id)
            .where(
                Game.owner_player_id == player_id,
                col(Game.owner_color).is_not(None),
                AnalysisJob.status == "completed",
            )
            .order_by(col(Game.created_at).desc(), col(Game.id).desc())
        ).all()
    }
    retired_codes = set(
        session.exec(
            select(SkillState.concept_code).where(
                SkillState.player_id == player_id, col(SkillState.retired_at).is_not(None)
            )
        ).all()
    )
    occurrences: dict[str, dict[tuple[UUID, int], PatternMoveRead]] = defaultdict(dict)
    evidence: dict[str, set[str]] = defaultdict(set)
    provisional: set[str] = set()
    if games:
        rows = session.exec(
            select(PersistedLessonOpportunity)
            .where(
                col(PersistedLessonOpportunity.game_id).in_(games),
                PersistedLessonOpportunity.player_id == player_id,
            )
            .order_by(col(PersistedLessonOpportunity.id))
        ).all()
        reviews = {
            (row.game_id, row.source_position_id, row.ply): row
            for row in session.exec(
                select(GameMoveReview).where(col(GameMoveReview.game_id).in_(games))
            ).all()
        }
        # The owner moves behind the occurrences, for plain move labels.
        owner_moves: dict[tuple[UUID, int], _GameMove] = {}
        for row in rows:
            if row.verification_status == "invalid" or row.verification_analysis_id is None:
                continue
            schedule = session.get(ReviewSchedule, (player_id, str(row.id)))
            if schedule is None or schedule.retired_at is not None:
                continue
            try:
                spec = visible_game_lesson(row, session, counting_mistakes=True)
            except (TypeError, ValidationError, ValueError):
                continue
            if spec is None or spec.diagnosis is None:
                continue
            code = spec.diagnosis.primary
            if code in retired_codes:
                continue
            position = session.get(Position, row.source_position_id)
            analysis = session.get(EngineAnalysis, row.verification_analysis_id)
            if (
                position is None
                or position.game_id != row.game_id
                or position.fen != spec.source.fen
                or analysis is None
                or analysis.position_id != row.source_position_id
            ):
                continue
            game = games[row.game_id]
            # Unlike canonical EPD, full FEN preserves occurrence clocks. Never
            # match an opportunity to an arbitrary reached or other-game position.
            made = _owner_move(game, position.fen)
            if made is None:
                continue
            ply, move = made
            review = reviews.get((game.id, position.id, ply))
            loss = None
            if (
                review is not None
                and review.mover == game.owner_color
                and review.move_uci == game.moves[ply - 1]
            ):
                loss = review_loss(review.before_probability, review.after_probability)
            key = (game.id, ply)
            # Duplicate retained lessons cannot multiply observed cost.
            if key not in occurrences[code]:
                owner_moves[key] = move
                occurrences[code][key] = PatternMoveRead(
                    game_id=str(game.id), ply=ply, lesson_id=str(row.id), loss=loss
                )
                evidence[code].update(spec.diagnosis.evidence_refs)
                if is_provisional_lesson(spec, session):
                    provisional.add(code)

    skill_moves: dict[str, list[SkillMoveRead]] = {}
    for code, values in occurrences.items():
        labelled = []
        for (game_id, ply), occurrence in values.items():
            game = games[game_id]
            move = owner_moves[(game_id, ply)]
            labelled.append(
                SkillMoveRead(
                    game_id=occurrence.game_id,
                    ply=ply,
                    move_number=move.move_number,
                    colour=move.colour,
                    san=move.san,
                    opponent=game.black if game.owner_color == "white" else game.white,
                    loss=occurrence.loss,
                )
            )
        labelled.sort(
            key=lambda item: (item.loss is None, -(item.loss or 0.0), item.game_id, item.ply)
        )
        skill_moves[code] = labelled

    recurring_diagnoses = []
    for code, values in occurrences.items():
        game_ids = sorted({str(game_id) for game_id, _ in values})
        if len(game_ids) < 3:
            continue
        moves = sorted(values.values(), key=lambda move: (move.game_id, move.ply))
        scored_losses = [move.loss for move in moves if move.loss is not None]
        recurring_diagnoses.append(
            DiagnosisPatternRead(
                diagnosis=code,
                name=skill_name(code),
                template=SEED_CODES[code].detection_requirements,
                occurrence_count=len(game_ids),
                game_ids=game_ids,
                evidence_references=sorted(evidence[code]),
                total_occurrences=len(moves),
                scored_occurrences=len(scored_losses),
                observed_loss=sum(scored_losses) if scored_losses else None,
                supporting_moves=moves,
                practice_themes=sorted(
                    theme for theme, skills in THEME_SKILLS.items() if code in skills
                ),
            )
        )
    recurring_diagnoses.sort(
        key=lambda pattern: (
            pattern.observed_loss is None,
            -(pattern.observed_loss if pattern.observed_loss is not None else 0.0),
            -pattern.occurrence_count,
            pattern.diagnosis,
        )
    )
    recent = set(list(games)[:RECENT_GAMES])
    recent_mistakes = [
        RecentMistakeRead(concept=code, name=skill_name(code), games=count)
        for code, values in occurrences.items()
        if (count := len({game_id for game_id, _ in values} & recent))
    ]
    recent_mistakes.sort(key=lambda mistake: (-mistake.games, mistake.name))
    status: Literal["insufficient_data", "no_recurring_diagnosis", "recurring_diagnosis"]
    if len(games) < 3:
        status = "insufficient_data"
    elif recurring_diagnoses:
        status = "recurring_diagnosis"
    else:
        status = "no_recurring_diagnosis"
    return PlayerPatterns(
        player_id=player_id,
        minimum_occurrences=3,
        eligible_game_count=len(games),
        status=status,
        recurring_diagnoses=recurring_diagnoses,
        recent_game_count=len(recent),
        recent_mistakes=recent_mistakes,
        provisional=sorted(provisional),
        skill_moves=skill_moves,
    )


def _study_units(codes: Iterable[str]) -> dict[str, list[StudyUnitRead]]:
    """Units of the shipped foundations path that teach each code's concepts, trusted codes only."""
    path = read_path()[1]
    return {
        code: [StudyUnitRead(id=unit.id, title=unit.title) for unit in units_for_code(path, code)]
        for code in codes
        if code in TRUSTED_CODES
    }


@router.get("/v1/players/{player_id}/patterns", response_model=PatternsReport)
def get_player_patterns(
    player_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> PatternsReport:
    require_player_token(request, player_id, session)
    report = read_player_patterns(player_id, session)
    return PatternsReport(
        **dict(report),
        study_units=_study_units(pattern.diagnosis for pattern in report.recurring_diagnoses),
    )


class OpeningFamilyReport(BaseModel):
    family_id: str
    name: str
    game_count: int
    error_rate: float
    eligible_result_count: int
    excluded_result_count: int
    win_rate: float | None


class OpeningsReport(BaseModel):
    player_id: str
    openings: list[OpeningFamilyReport]


def read_openings_report(player_id: str, session: Session) -> OpeningsReport:
    if session.get(Player, player_id) is None:
        raise HTTPException(status_code=404, detail="Player not found")

    families = [OpeningFamilyPayload.model_validate(item.payload) for item in OPENING_FAMILIES]
    games = session.exec(select(Game).where(Game.owner_player_id == player_id)).all()
    opportunity_game_ids = {
        opportunity.game_id
        for opportunity in session.exec(
            select(PersistedLessonOpportunity)
            .join(Game, col(PersistedLessonOpportunity.game_id) == Game.id)
            .where(Game.owner_player_id == player_id)
        ).all()
        if visible_game_lesson(opportunity, session, counting_mistakes=True) is not None
    }
    grouped: dict[str, list[Game]] = defaultdict(list)
    for game in games:
        # Opening families are standard chess; a variant game's moves are not them.
        if not is_standard(game):
            continue
        family_id = classify_opening_family(game.moves, families)
        if family_id is not None:
            grouped[family_id].append(game)

    reports: list[OpeningFamilyReport] = []
    family_by_id = {family.family_id: family for family in families}
    for family_id, family_games in sorted(grouped.items()):
        eligible_games = [game for game in family_games if player_id in {game.white, game.black}]
        wins = sum(
            (game.result == "1-0" and game.white == player_id)
            or (game.result == "0-1" and game.black == player_id)
            for game in eligible_games
        )
        reports.append(
            OpeningFamilyReport(
                family_id=family_id,
                name=family_by_id[family_id].name,
                game_count=len(family_games),
                error_rate=sum(game.id in opportunity_game_ids for game in family_games)
                / len(family_games),
                eligible_result_count=len(eligible_games),
                excluded_result_count=len(family_games) - len(eligible_games),
                win_rate=wins / len(eligible_games) if eligible_games else None,
            )
        )
    return OpeningsReport(player_id=player_id, openings=reports)


class MasterySnapshot(BaseModel):
    concept_code: str
    name: str
    mastery: float


class WeeklyReport(BaseModel):
    player_id: str
    games_played: int
    active_concepts_observed: int
    active_mastery: list[MasterySnapshot]
    top_recurring_diagnosis: DiagnosisPatternRead | None


def read_weekly_report(player_id: str, session: Session) -> WeeklyReport:
    if session.get(Player, player_id) is None:
        raise HTTPException(status_code=404, detail="Player not found")

    week_start = datetime.now(UTC) - timedelta(days=7)
    games_played = len(
        session.exec(
            select(Game).where(
                Game.owner_player_id == player_id,
                col(Game.created_at) >= week_start,
            )
        ).all()
    )
    active_skills = session.exec(
        select(SkillState).where(
            SkillState.player_id == player_id, col(SkillState.retired_at).is_(None)
        )
    ).all()
    patterns = read_player_patterns(player_id, session)
    return WeeklyReport(
        player_id=player_id,
        games_played=games_played,
        active_concepts_observed=len(active_skills),
        active_mastery=[
            MasterySnapshot(
                concept_code=skill.concept_code,
                name=skill_name(skill.concept_code),
                mastery=skill.expected_mastery,
            )
            for skill in sorted(active_skills, key=lambda skill: skill.concept_code)
        ],
        top_recurring_diagnosis=(
            patterns.recurring_diagnoses[0] if patterns.recurring_diagnoses else None
        ),
    )


@router.get("/v1/reports/weekly", response_model=WeeklyReport)
def get_weekly_report(
    player_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> WeeklyReport:
    require_player_token(request, player_id, session)
    return read_weekly_report(player_id, session)


@router.get("/v1/reports/openings", response_model=OpeningsReport)
def get_openings_report(
    player_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> OpeningsReport:
    require_player_token(request, player_id, session)
    return read_openings_report(player_id, session)


@router.get("/v1/players/{player_id}/insights", response_model=ProfileInsightsRead)
def get_profile_insights(
    player_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> ProfileInsightsRead:
    require_player_token(request, player_id, session)
    return read_profile_insights(player_id, session)
