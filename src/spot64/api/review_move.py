"""Explain one owned game move using only its saved review analyses.

The experimental coach is the exception: it searches again (`review_coach.py`).
"""

from dataclasses import dataclass
from uuid import UUID

import chess
from pydantic import BaseModel
from sqlmodel import Session, select

from spot64.api.insights import PositionAnalysisMove
from spot64.api.review_coach import LessonThreatRead, read_coach_lesson
from spot64.chess.analysis.models import EngineAnalysis, GameMoveReview
from spot64.chess.boards import board_from
from spot64.chess.games.models import Game
from spot64.chess.positions.models import Position
from spot64.explanations.assembly import (
    ExplanationOutcome,
    outcome_for_failure,
    record_narrator_attempt,
    record_narrator_outcome,
    run_with_explanation_provider,
)
from spot64.explanations.board_lines import ScoredLine, stored_legal_lines
from spot64.explanations.group_lines import MoveIdea
from spot64.explanations.motifs.wording import Tone
from spot64.explanations.reviewed_theme import assess_reviewed_position, idea_for_assessed_line
from spot64.explanations.reviewed_voice import generate_reviewed_claim, reviewed_claim
from spot64.explanations.sentence_evidence import (
    SentenceClaim,
    SentenceEvidence,
    joined_sentence_text,
)
from spot64.explanations.validator import GroundedExplanationValidationError
from spot64.explanations.voice import NarratorVoice
from spot64.explanations.weak_squares import WeakSquare
from spot64.providers.llm import LLMConfigurationError, LLMExplanationProvider, LLMProviderError
from spot64.providers.stockfish.pool import EnginePoolManager


@dataclass(frozen=True)
class Branch:
    analysis_id: UUID
    moves: tuple[str, ...]
    score_cp: int | None  # Always from the mover's side on the pre-move board.


@dataclass(frozen=True)
class ReviewComparison:
    fen: str
    review_id: UUID
    played: Branch
    preferred: Branch | None  # The played move may already be the engine's choice.


class ReviewBranchRead(BaseModel):
    analysis_id: UUID
    moves: list[PositionAnalysisMove]
    explanation: str
    outcome: ExplanationOutcome
    sentences: list[SentenceEvidence]


class ReviewComparisonRead(BaseModel):
    source_fen: str
    review_id: UUID
    played: ReviewBranchRead
    preferred: ReviewBranchRead | None
    # The experimental coach's lesson; only a request that names that coach gets one. The first
    # sentence says what happened, the others why, what else was good and which move was best.
    lesson: list[SentenceEvidence] | None = None
    # What the opponent can do after the played move, if the lesson is about that.
    lesson_threat: LessonThreatRead | None = None


def _review_line(board: chess.Board, line: ScoredLine) -> Branch:
    """Limit a validated engine line to what players can reach from this occurrence."""
    replay = board.copy()
    assert line.citation is not None  # Both callers supply the linked position.
    analysis_id = UUID(line.citation.analysis_id)
    for length, move in enumerate(line.moves[:-1], 1):
        replay.push(move)
        if replay.is_game_over():
            # The engine's score can rely on play past an automatic draw.
            return Branch(analysis_id, line.uci[:length], None)
    return Branch(analysis_id, line.uci, line.score_cp)


def review_comparison(session: Session, game: Game, ply: int) -> ReviewComparison | None:
    if not 1 <= ply <= len(game.moves):
        return None
    row = session.exec(
        select(GameMoveReview).where(GameMoveReview.game_id == game.id, GameMoveReview.ply == ply)
    ).one_or_none()
    if row is None or row.move_uci != game.moves[ply - 1]:
        return None
    board = board_from(game.headers.get("FEN"))
    for uci in game.moves[: ply - 1]:
        if board.is_game_over() or not board.push_uci(uci):
            return None
    if (
        board.is_game_over()
        or game.owner_color != chess.COLOR_NAMES[board.turn]
        or row.mover != game.owner_color
    ):
        return None
    fen = board.fen()
    move = board.parse_uci(row.move_uci)
    if move not in board.legal_moves or board.san(move) != row.san:
        return None
    source = session.get(Position, row.source_position_id)
    before = session.get(EngineAnalysis, row.before_analysis_id)
    if (
        source is None
        or source.game_id != game.id
        or source.fen != fen
        or before is None
        or before.position_id != source.id
    ):
        return None
    lines = stored_legal_lines(session, board, before.id)
    if not lines or lines[0].citation is None:
        return None
    best = lines[0]
    preferred = _review_line(board, best)
    if best.moves[0] == move:
        return ReviewComparison(fen, row.id, preferred, None)
    # Prefer a scored alternative from the very same search, when available.
    for line in lines[1:]:
        if line.moves[0] == move:
            return ReviewComparison(fen, row.id, _review_line(board, line), preferred)
    board.push(move)
    reached = session.get(Position, row.reached_position_id)
    after = session.get(EngineAnalysis, row.after_analysis_id)
    if (
        reached is None
        or reached.game_id != game.id
        or reached.fen != board.fen()
        or after is None
        or after.position_id != reached.id
    ):
        return None
    played = Branch(after.id, (row.move_uci,), None)
    if not board.is_game_over():
        replies = stored_legal_lines(session, board, after.id)
        if not replies or replies[0].citation is None:
            return None
        reply = _review_line(board, replies[0])
        played = Branch(
            reply.analysis_id,
            (row.move_uci, *reply.moves),
            -reply.score_cp if reply.score_cp is not None else None,
        )
    return ReviewComparison(fen, row.id, played, preferred)


def _move_description(board: chess.Board, move: chess.Move) -> str:
    piece = board.piece_at(move.from_square)
    assert piece is not None
    side = chess.COLOR_NAMES[board.turn].capitalize()
    target = chess.square_name(move.to_square)
    victim = board.piece_at(move.to_square)
    if board.is_castling(move):
        action = "castles kingside" if board.is_kingside_castling(move) else "castles queenside"
    elif victim or board.is_en_passant(move):
        captured = victim.piece_type if victim else chess.PAWN
        action = f"takes the {chess.piece_name(captured)} on {target}"
        if board.is_en_passant(move):
            action = f"captures en passant on {target}"
    else:
        action = f"moves from {chess.square_name(move.from_square)} to {target}"
    if move.promotion:
        action += f" and promotes to a {chess.piece_name(move.promotion)}"
    if board.gives_check(move):
        action += " with check"
    return f"{side}’s {chess.piece_name(piece.piece_type)} {action}."


def _branch_read(
    fen: str,
    branch: Branch,
    result: tuple[SentenceClaim, ExplanationOutcome | None] | None,
) -> ReviewBranchRead:
    wording, outcome = result if result is not None else (None, None)
    if outcome is None:
        outcome = ExplanationOutcome("not_attempted")
        record_narrator_outcome(outcome, "review")
    board = chess.Board(fen)
    length = min(2, len(branch.moves))
    if wording is not None:
        claim = wording.claim
        if (
            claim.evidence_ref == str(branch.analysis_id)
            and claim.line
            and branch.moves[: len(claim.line)] == claim.line
        ):
            length = len(claim.line)
        else:
            wording = None
    first = chess.Move.from_uci(branch.moves[0])
    capture_square = first.to_square if board.is_capture(first) else None
    sentences = []
    moves = []
    for index, uci in enumerate(branch.moves[:length]):
        move = board.parse_uci(uci)
        # Name the initial choice and reply when they set up a later entry.
        # The reviewed claim describes its own move.
        if index < 2 and (wording is None or index < length - 1):
            if index == 1 and move.to_square == capture_square and board.is_capture(move):
                piece = board.piece_at(move.from_square)
                assert piece is not None
                side = chess.COLOR_NAMES[board.turn].capitalize()
                text = f"{side}’s {chess.piece_name(piece.piece_type)} takes back."
            else:
                text = _move_description(board, move)
            sentences.append(SentenceEvidence.line(text, fen, branch.moves[: index + 1]))
        moves.append(PositionAnalysisMove(uci=uci, san=board.san(move)))
        board.push(move)
    if wording is not None:
        sentences.extend(wording.evidence(fen))
    return ReviewBranchRead(
        analysis_id=branch.analysis_id,
        moves=moves,
        explanation=joined_sentence_text(sentences),
        outcome=outcome,
        sentences=sentences,
    )


type _ReviewClaims = dict[Branch, tuple[SentenceClaim, ExplanationOutcome | None]]


async def _review_claims(
    comparison: ReviewComparison, local_provider: LLMExplanationProvider | None
) -> _ReviewClaims:
    # Both branches start on the same board. Classify it once, then check
    # each branch using only its own score and moves.
    scored = [
        (branch, branch.score_cp)
        for branch in (comparison.played, comparison.preferred)
        if branch is not None and branch.score_cp is not None and abs(branch.score_cp) >= 50
    ]
    if not scored:
        return {}
    board = chess.Board(comparison.fen)
    assessment = await assess_reviewed_position(board)
    ideas: dict[Branch, WeakSquare | MoveIdea] = {}
    for branch, score in scored:
        idea = idea_for_assessed_line(board, branch.moves, score, assessment)
        if idea is not None:
            ideas[branch] = idea
    if not ideas:
        return {}
    claims: _ReviewClaims = {
        branch: (reviewed_claim(idea, str(branch.analysis_id)), None)
        for branch, idea in ideas.items()
    }

    async def attempt(provider: LLMExplanationProvider, voice: NarratorVoice) -> _ReviewClaims:
        model = provider.model_identity
        for branch, idea in ideas.items():
            claim, _ = claims[branch]
            record_narrator_attempt("review")
            try:
                claim = await generate_reviewed_claim(
                    idea, str(branch.analysis_id), provider, voice
                )
            except (GroundedExplanationValidationError, LLMProviderError) as error:
                outcome = outcome_for_failure(error, model)
            except (LLMConfigurationError, OSError):
                outcome = ExplanationOutcome("provider_error", model)
            else:
                outcome = ExplanationOutcome("accepted", model)
            record_narrator_outcome(outcome, "review", started=True)
            claims[branch] = (claim, outcome)
        return claims

    try:
        return await run_with_explanation_provider(
            claims, attempt, local_provider=local_provider, environment=None, client=None
        )
    except (LLMConfigurationError, OSError):
        return claims


async def explain_review_comparison(
    comparison: ReviewComparison, local_provider: LLMExplanationProvider | None
) -> ReviewComparisonRead:
    return _comparison_read(comparison, await _review_claims(comparison, local_provider))


async def coach_review_comparison(
    comparison: ReviewComparison, manager: EnginePoolManager, tone: Tone
) -> ReviewComparisonRead:
    """The plain description of both lines, and the experimental coach's lesson."""
    lesson, threat = await read_coach_lesson(
        manager, comparison.fen, comparison.played.moves[0], tone
    )
    return _comparison_read(comparison, {}).model_copy(
        update={"lesson": lesson, "lesson_threat": threat}
    )


def _comparison_read(comparison: ReviewComparison, claims: _ReviewClaims) -> ReviewComparisonRead:
    return ReviewComparisonRead(
        source_fen=comparison.fen,
        review_id=comparison.review_id,
        played=_branch_read(comparison.fen, comparison.played, claims.get(comparison.played)),
        preferred=(
            _branch_read(comparison.fen, comparison.preferred, claims.get(comparison.preferred))
            if comparison.preferred
            else None
        ),
    )
