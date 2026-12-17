from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

import chess
from chess_lesson_spec import Diagnosis, Explanation, LessonSpec
from sqlmodel import Session, select

from spot64.api.models import PlayerProfile
from spot64.chess.analysis.exact_lesson_moves import exact_lesson_moves
from spot64.chess.analysis.jobs import _resolve_pattern_detectors
from spot64.chess.analysis.models import (
    EngineAnalysis,
    PersistedLessonOpportunity,
    StoredSentenceProofs,
    explanation_digest,
)
from spot64.chess.analysis.orchestration import stockfish_cp
from spot64.chess.games.ingestion import resolve_position
from spot64.chess.games.models import Game
from spot64.chess.positions.models import Position
from spot64.chess.variants import variant_of
from spot64.content.models import StudySession
from spot64.content.puzzle_practice import lock_puzzle_player
from spot64.explanations.assembly import (
    ExplanationOutcome,
    record_narrator_outcome,
    resolve_explanation,
)
from spot64.explanations.settings import read_local_explanation_provider
from spot64.explanations.templates.provider import TemplateExplanationProvider
from spot64.learning.diagnosis.arbitration import arbitrate_diagnoses
from spot64.learning.diagnosis.models import LearningOpportunity, PlayerContext
from spot64.learning.evidence.composer import compose_candidate_evidence, needs_mate_source
from spot64.learning.evidence.models import Evidence
from spot64.learning.exercises.exact_replay import generate_exact_replay_exercise
from spot64.learning.exercises.hints import fill_lesson_hints
from spot64.learning.exercises.sound_moves import sound_moves
from spot64.learning.profiling.profile_update import apply_analysis_observation
from spot64.learning.progress import game_counts_for_progress
from spot64.learning.scheduling.spaced_repetition import ReviewSchedule
from spot64.learning.verification.verifier import LessonVerificationError, verify_lesson
from spot64.providers.stockfish.pool import EnginePoolManager

COACH_DIAGNOSTIC_NODES = 10_000
COACH_DIAGNOSTIC_SWING_CP = 200
COACH_DIAGNOSTIC_TIMEOUT_SECONDS = 2.0
COACH_EXPLANATION_TIMEOUT_SECONDS = 0.25
COACH_PREPARATION_TIMEOUT_SECONDS = (
    COACH_DIAGNOSTIC_TIMEOUT_SECONDS - COACH_EXPLANATION_TIMEOUT_SECONDS
)


@dataclass(frozen=True)
class CoachInterruption:
    lesson: LessonSpec
    opportunity_id: UUID
    study_session_id: str
    explanation_outcome: ExplanationOutcome | None = None


@dataclass(frozen=True)
class PreparedCoachInterruption:
    interruption: CoachInterruption
    player_id: str
    game_id: UUID
    skill_id: str
    observed_at: datetime
    source_position: Position
    result_position: Position
    before_analysis: EngineAnalysis
    after_analysis: EngineAnalysis
    evidence: tuple[Evidence, ...]
    opportunity: PersistedLessonOpportunity
    schedule: ReviewSchedule
    study_session: StudySession
    mate_source_analysis: EngineAnalysis | None = None

    def add_to(self, session: Session) -> CoachInterruption | None:
        """Stage historical evidence and return only a fenced, usable lesson."""
        lock_puzzle_player(self.player_id, session)
        game = session.get(Game, self.game_id)
        counts_for_progress = game is not None and game_counts_for_progress(
            game, self.player_id, session
        )
        if self.mate_source_analysis is not None:
            session.add(self.mate_source_analysis)
        for row in (
            self.source_position,
            self.result_position,
            self.before_analysis,
            self.after_analysis,
            *self.evidence,
            self.opportunity,
            *((self.schedule, self.study_session) if counts_for_progress else ()),
        ):
            session.add(row)
        if not counts_for_progress:
            return None
        profile = session.get(PlayerProfile, self.player_id)
        apply_analysis_observation(
            session=session,
            player_id=self.player_id,
            game_id=str(self.game_id),
            position_id=str(self.result_position.id),
            skill_id=self.skill_id,
            rating=profile.rating if profile is not None else 1500,
            observed_at=self.observed_at,
        )
        return self.interruption


def _white_score_cp(
    analysis: EngineAnalysis, side_to_move: chess.Color, *, stockfish_scale: bool = False
) -> float | None:
    """With ``stockfish_scale``, a centipawn score is in Stockfish's centipawns."""
    if not analysis.raw_result:
        return None
    result = analysis.raw_result[0]
    score_mate = result.get("score_mate")
    if isinstance(score_mate, int):
        score = 10_000 - abs(score_mate) * 10 if score_mate > 0 else -10_000 + abs(score_mate) * 10
        return score if side_to_move == chess.WHITE else -score
    score_cp = result.get("score_cp")
    if isinstance(score_cp, int):
        cp = stockfish_cp(score_cp, result) if stockfish_scale else score_cp
        return cp if side_to_move == chess.WHITE else -cp
    return None


def _principal_variation_move(analysis: EngineAnalysis, board: chess.Board) -> chess.Move | None:
    if not analysis.raw_result:
        return None
    line = analysis.raw_result[0].get("pv")
    if not isinstance(line, list) or not line or not isinstance(line[0], str):
        return None
    try:
        move = chess.Move.from_uci(line[0])
    except ValueError:
        return None
    return move if move in board.legal_moves else None


async def _resolve_coach_explanation(
    diagnosis: Diagnosis,
    evidence: list[Evidence],
    fen: str,
    session: Session,
    player_id: str,
    owner_generation: int | None,
    accepted_moves: list[chess.Move],
    sentence_proofs: StoredSentenceProofs,
) -> tuple[Explanation, ExplanationOutcome]:
    deadline = asyncio.get_running_loop().time() + COACH_EXPLANATION_TIMEOUT_SECONDS
    try:
        async with asyncio.timeout_at(deadline):
            provider = await read_local_explanation_provider(session, player_id, owner_generation)
    except TimeoutError:
        # No grant was read, so no model could be selected or tried.
        outcome = ExplanationOutcome("not_attempted")
        explanation = await TemplateExplanationProvider().explain(
            diagnosis, evidence, accepted_moves=accepted_moves
        )
        record_narrator_outcome(outcome, "lesson")
        return explanation, outcome
    return await resolve_explanation(
        diagnosis,
        evidence,
        fen,
        local_provider=provider,
        accepted_moves=accepted_moves,
        deadline=deadline,
        sentence_proofs=sentence_proofs,
    )


async def prepare_coach_interruption(
    *,
    session: Session,
    game: Game,
    player_id: str,
    owner_generation: int | None,
    before_board: chess.Board,
    after_board: chess.Board,
    played_move: str,
    history_san: list[str],
    pool_manager: EnginePoolManager | None,
) -> PreparedCoachInterruption | None:
    """Prepare an interruption within the diagnostic and explanation budgets."""
    if pool_manager is None:
        return None
    try:
        async with asyncio.timeout(COACH_PREPARATION_TIMEOUT_SECONDS):
            prepared = await _prepare_coach_interruption(
                session=session,
                game=game,
                player_id=player_id,
                before_board=before_board,
                after_board=after_board,
                played_move=played_move,
                history_san=history_san,
                pool_manager=pool_manager,
            )
    except TimeoutError:
        return None
    if prepared is None:
        return None

    lesson = prepared.interruption.lesson
    if lesson.diagnosis is None:
        raise ValueError("Coach interruptions require a player-game diagnosis")
    source_board = chess.Board(prepared.source_position.fen)
    sentence_proofs: StoredSentenceProofs = []
    lesson.explanation, outcome = await _resolve_coach_explanation(
        lesson.diagnosis,
        list(prepared.evidence),
        prepared.source_position.fen,
        session,
        player_id,
        owner_generation,
        [source_board.parse_san(move.san) for move in lesson.interaction.accepted_moves],
        sentence_proofs,
    )
    prepared.opportunity.lesson_spec = lesson.model_dump(mode="json")
    prepared.opportunity.explanation_digest = explanation_digest(lesson.explanation)
    prepared.opportunity.explanation_sentence_proofs = sentence_proofs or None
    prepared.opportunity.explanation_outcome = outcome.kind
    prepared.opportunity.explanation_reason = outcome.reason
    prepared.opportunity.explanation_model = outcome.model
    return replace(
        prepared, interruption=replace(prepared.interruption, explanation_outcome=outcome)
    )


async def _prepare_coach_interruption(
    *,
    session: Session,
    game: Game,
    player_id: str,
    before_board: chess.Board,
    after_board: chess.Board,
    played_move: str,
    history_san: list[str],
    pool_manager: EnginePoolManager,
) -> PreparedCoachInterruption | None:
    """Prepare database rows for a coach interruption without mutating state."""
    before_analysis = await pool_manager.analyze_interactive(
        before_board.fen(), nodes=COACH_DIAGNOSTIC_NODES
    )
    after_analysis = await pool_manager.analyze_interactive(
        after_board.fen(), nodes=COACH_DIAGNOSTIC_NODES
    )
    before_score = _white_score_cp(before_analysis, before_board.turn)
    after_score = _white_score_cp(after_analysis, after_board.turn)
    before_stockfish = _white_score_cp(before_analysis, before_board.turn, stockfish_scale=True)
    after_stockfish = _white_score_cp(after_analysis, after_board.turn, stockfish_scale=True)
    if (
        before_score is None
        or after_score is None
        or before_stockfish is None
        or after_stockfish is None
    ):
        return None

    sign = 1 if before_board.turn == chess.WHITE else -1
    # The swing is recorded in the engine's own centipawns, like its stored
    # scores; the threshold and the detectors use Stockfish's (#430).
    swing_cp = int(sign * (before_score - after_score))
    player_before = sign * before_stockfish
    player_after = sign * after_stockfish
    stockfish_swing = player_before - player_after
    if stockfish_swing < COACH_DIAGNOSTIC_SWING_CP:
        return None

    source_position = resolve_position(session, before_board.fen(), game.id)
    existing_opportunity = session.exec(
        select(PersistedLessonOpportunity.id).where(
            PersistedLessonOpportunity.game_id == game.id,
            PersistedLessonOpportunity.player_id == player_id,
            PersistedLessonOpportunity.source_position_id == source_position.id,
        )
    ).first()
    if existing_opportunity is not None:
        return None
    result_position = resolve_position(session, after_board.fen(), game.id)
    variant = variant_of(game.headers)
    before_analysis.link_position(source_position, variant)
    after_analysis.link_position(result_position, variant)
    mate_source_analysis = None
    if needs_mate_source(after_analysis):
        mate_source_analysis = await pool_manager.analyze_interactive(
            before_board.fen(), nodes=1_000_000, multipv=4
        )
        mate_source_analysis.link_position(source_position, variant)
    evidence = compose_candidate_evidence(
        before_board=before_board,
        after_board=after_board,
        history_san=history_san,
        initial_fen=game.headers.get("FEN"),
        position_id=str(result_position.id),
        fast_analysis=before_analysis,
        reply_analysis=after_analysis,
        focused_analysis=after_analysis,
        mate_source_analysis=mate_source_analysis,
        analysis_depth="interactive",
        played_move=played_move,
        swing_cp=swing_cp,
        stockfish_swing_cp=int(stockfish_swing),
    )
    learning_opportunity = LearningOpportunity(
        opportunity_id=f"opp_{uuid4()}",
        position_id=str(result_position.id),
        player_id=player_id,
        game_id=str(game.id),
        played_move=played_move,
        engine_eval_before=player_before / 100.0,
        engine_eval_after=player_after / 100.0,
    )
    diagnosis_candidates = []
    player_context = PlayerContext(player_id=player_id)
    for detector in _resolve_pattern_detectors():
        diagnosis_candidates.extend(
            await detector.detect(learning_opportunity, evidence, player_context)
        )
    selection = arbitrate_diagnoses(diagnosis_candidates, evidence)
    if selection is None:
        return None
    primary, secondary = selection
    objective_analysis = mate_source_analysis or before_analysis
    exact_moves = exact_lesson_moves(before_board)
    if exact_moves is not None:
        accepted = exact_moves
    elif primary.skill_id == "threat_processing.allowed_mate":
        try:
            accepted = sound_moves(before_board, objective_analysis, avoid_mate=True)
        except ValueError:
            return None
    else:
        objective_move = _principal_variation_move(objective_analysis, before_board)
        if objective_move is None:
            return None
        accepted = [objective_move]
    if before_board.parse_san(played_move) in accepted:
        return None

    opportunity_id = uuid4()
    diagnosis = Diagnosis(
        primary=primary.skill_id,
        secondary=[candidate.skill_id for candidate in secondary],
        confidence=primary.confidence,
        evidence_refs=primary.evidence_ids,
    )
    lesson = await generate_exact_replay_exercise(
        diagnosis=diagnosis,
        fen=before_board.fen(),
        lesson_id=str(opportunity_id),
        accepted_moves_san=[before_board.san(move) for move in accepted],
        exact=exact_moves is not None,
        # The pool's engine searched this position; a running pool keeps the
        # processes it started with when the profile file changes.
        engine=pool_manager.config.name,
    )
    lesson.explanation = await TemplateExplanationProvider().explain(
        diagnosis, evidence, accepted_moves=accepted
    )
    try:
        fill_lesson_hints(lesson, objective_analysis)
        verify_lesson(lesson, objective_analysis)
    except (LessonVerificationError, ValueError):
        return None

    now = datetime.now(UTC)
    opportunity = PersistedLessonOpportunity(
        id=opportunity_id,
        game_id=game.id,
        source_position_id=source_position.id,
        player_id=player_id,
        lesson_spec=lesson.model_dump(mode="json"),
        explanation_digest=explanation_digest(lesson.explanation),
        verification_status=lesson.verification.status,
        verification_analysis_id=objective_analysis.id,
    )
    schedule = ReviewSchedule(
        player_id=player_id,
        item_id=str(opportunity.id),
        skill_id=primary.skill_id,
        next_review_at=now,
    )
    study_session = StudySession(
        player_id=player_id,
        domain=f"coach_interruption:{game.id}",
    )
    interruption = CoachInterruption(
        lesson=lesson,
        opportunity_id=opportunity.id,
        study_session_id=study_session.id,
    )
    return PreparedCoachInterruption(
        interruption=interruption,
        player_id=player_id,
        game_id=game.id,
        skill_id=primary.skill_id,
        observed_at=now,
        source_position=source_position,
        result_position=result_position,
        before_analysis=before_analysis,
        after_analysis=after_analysis,
        mate_source_analysis=mate_source_analysis,
        evidence=tuple(evidence),
        opportunity=opportunity,
        schedule=schedule,
        study_session=study_session,
    )
