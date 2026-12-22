"""Engine-free review projection; policy is computed from immutable fast inputs."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

import chess
import httpx
from chess_lesson_spec import LessonSpec
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlmodel import Session, col, select

from spot64.api.learning import _reverify_persisted_lesson
from spot64.api.lesson_explanations import saved_explanation_outcome
from spot64.api.skill_names import skill_names
from spot64.chess.analysis.credit import _credit_priority, positive_move_proof, project_move_credits
from spot64.chess.analysis.models import EngineAnalysis, GameMoveReview, PersistedLessonOpportunity
from spot64.chess.analysis.only_moves import second_line_searches
from spot64.chess.analysis.review import REVIEW_NODES
from spot64.chess.boards import board_from
from spot64.chess.games.models import Game
from spot64.chess.positions.models import Position
from spot64.content.models import LessonAttempt, StudySession
from spot64.explanations.assembly import ExplanationOutcome
from spot64.explanations.sentence_evidence import SentenceEvidence
from spot64.learning.diagnosis.visibility import is_provisional_lesson, visible_game_lesson
from spot64.learning.scheduling.spaced_repetition import ReviewSchedule
from spot64.learning.sparring import SparringAttemptRead, project_sparring, winning_position
from spot64.learning.tolerance import (
    REVIEW_MISTAKE_LOSS,
    ReviewBand,
    review_band,
    review_loss,
    win_probability,
)
from spot64.providers.engine.tablebase import (
    EndgameTables,
    ExactOutcome,
    ExactResult,
    NoExactResult,
    Probe,
    installed_tables,
    other_side,
)
from spot64.providers.engine.tablebase_remote import lookup_online, online_lookup_possible

# A move is an only-move when it is the best line's first move and the second
# line's win probability is lower by at least this much, both from the side to
# move: the second-best move is a blunder by the review's own bands. Chosen from
# 40 real games (Stockfish 18, 10,000 nodes, MultiPV 2): 64 found only-moves,
# 1.6 per game; a gap of 0.15 gave 3.1 per game and 0.50 gave 0.35.
ONLY_MOVE_GAP = REVIEW_MISTAKE_LOSS

ReviewExactVerdict = Literal["kept", "improved", "win_to_draw", "draw_to_loss", "win_to_loss"]
# With best play the player facing defeat exercises any draw claim.
_EXACT_RANK: dict[ExactOutcome, int] = {
    "win": 1,
    "win_but_claimable_draw": 0,
    "draw": 0,
    "loss_but_claimable_draw": 0,
    "loss": -1,
}


class ReviewExactRead(BaseModel):
    """Table results from the mover's side, before and after the move."""

    before: ExactResult
    after: ExactResult
    verdict: ReviewExactVerdict
    # "online" when a lookup the player asked for supplied either result.
    source: Literal["tables", "online"] = "tables"


class ExactLookupUnavailable(Exception):
    """No exact result for the move, even online; ``reason`` says why."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ReviewMoveRead(BaseModel):
    ply: int
    source_fen: str
    fen: str
    move_uci: str
    san: str
    mover: str
    before_probability: float | None
    after_probability: float | None
    white_probability: float | None
    loss: float | None
    band: ReviewBand | None
    exact: ReviewExactRead | None
    # Win probability of the best move minus the second-best, at the position
    # before this move; ``None`` when no second-line search exists.
    best_gap: float | None = None
    # ``None``: unavailable (the game was analysed before only-moves existed).
    only_move: bool | None = None
    is_owner_move: bool
    credit: dict[str, Any] | None = None
    credit_exclusion: str | None = None
    sparring_eligible: bool = False
    sparring: SparringAttemptRead | None = None


class ReviewKeyMomentRead(BaseModel):
    ply: int
    lesson_id: str
    lesson: LessonSpec
    attempts_used: int
    attempts_remaining: int
    # The engine that found the mistake has no passing result of its own for this type.
    provisional: bool
    explanation_outcome: ExplanationOutcome | None = None
    explanation_sentences: list[SentenceEvidence] = Field(default_factory=list)


class ReviewGoodMomentRead(BaseModel):
    ply: int
    san: str
    skill_id: str
    explanation: str
    line: list[str]


class GameReviewRead(BaseModel):
    game_id: UUID
    owner_color: Literal["white", "black"] | None
    initial_fen: str
    initial_white_probability: float | None
    moves: list[ReviewMoveRead]
    accuracy: float | None
    scored_moves: int
    total_owner_moves: int
    band_counts: dict[str, int]
    key_moments: list[ReviewKeyMomentRead]
    good_moments: list[ReviewGoodMomentRead]
    session_id: str | None
    backfill_required: bool
    nodes: int = REVIEW_NODES
    initial_sparring_eligible: bool = False
    initial_sparring: SparringAttemptRead | None = None
    # A name for every skill code the review mentions: lesson diagnoses and credited skills.
    skill_names: dict[str, str]


def best_line_gap(analysis: EngineAnalysis | None) -> tuple[float, str] | None:
    """The best line's win probability minus the second line's, and the best move."""
    if analysis is None or len(analysis.raw_result) < 2:
        return None
    best, second = analysis.raw_result[0], analysis.raw_result[1]
    pv = best.get("pv")
    first = win_probability(best)
    other = win_probability(second)
    if first is None or other is None or not isinstance(pv, list) or not pv:
        return None
    return max(0.0, first - other), str(pv[0])


def only_move(
    board: chess.Board, move_uci: str, analysis: EngineAnalysis | None
) -> tuple[float | None, bool | None]:
    """The gap at ``board`` and whether ``move_uci`` is an only-move there.

    ``board`` is the position before the move. A position with one legal move
    is never an only-move. ``None`` means unavailable: the position has no
    usable second-line search.
    """
    if board.legal_moves.count() <= 1:
        return None, False
    gap = best_line_gap(analysis)
    if gap is None:
        return None, None
    value, best_move = gap
    return round(value, 4), best_move == move_uci and value >= ONLY_MOVE_GAP


def _key_moments(
    game: Game, moves: list[ReviewMoveRead], rows: dict[int, GameMoveReview], session: Session
) -> list[ReviewKeyMomentRead]:
    moments = []
    used_lessons: set[UUID] = set()
    # Read the floor dynamically, just like the bands; no threshold is persisted.
    from spot64.learning.tolerance import SOUND_MOVE_WIN_PROBABILITY_LOSS

    ranked = sorted(
        (
            move
            for move in moves
            if move.is_owner_move
            and move.loss is not None
            and move.loss > SOUND_MOVE_WIN_PROBABILITY_LOSS
        ),
        key=lambda move: (-(move.loss if move.loss is not None else 0.0), move.ply),
    )
    lessons = session.exec(
        select(PersistedLessonOpportunity)
        .where(
            PersistedLessonOpportunity.game_id == game.id,
            PersistedLessonOpportunity.player_id == game.owner_player_id,
        )
        .order_by(col(PersistedLessonOpportunity.id))
    ).all()
    for move in ranked:
        row = rows[move.ply]
        for opportunity in lessons:
            if (
                opportunity.id in used_lessons
                or opportunity.source_position_id != row.source_position_id
                or opportunity.verification_status == "invalid"
                or opportunity.verification_analysis_id is None
            ):
                continue
            # A kept, trusted lesson must reverify against its actual stored
            # source analysis, never whichever newer/deeper analysis is handy.
            analysis_id = opportunity.verification_analysis_id
            analysis = session.get(EngineAnalysis, analysis_id)
            if (
                analysis is None
                or analysis.position_id != opportunity.source_position_id
                or not analysis.raw_result
            ):
                continue
            schedule = session.get(ReviewSchedule, (game.owner_player_id, str(opportunity.id)))
            if schedule is None or visible_game_lesson(opportunity, session) is None:
                continue
            sentences: list[SentenceEvidence] = []
            spec, _ = _reverify_persisted_lesson(
                opportunity, session, allow_fallback=False, for_display=True, sentences=sentences
            )
            session.add(opportunity)
            if (
                spec is None
                or spec.diagnosis is None
                or opportunity.verification_analysis_id != analysis_id
            ):
                continue
            spec.diagnosis.secondary = []
            spec.lesson_id = str(opportunity.id)
            attempts = session.exec(
                select(func.count())
                .select_from(LessonAttempt)
                .where(
                    LessonAttempt.player_id == game.owner_player_id,
                    LessonAttempt.opportunity_id == opportunity.id,
                )
            ).one()
            moments.append(
                ReviewKeyMomentRead(
                    ply=move.ply,
                    lesson_id=str(opportunity.id),
                    lesson=spec,
                    provisional=is_provisional_lesson(spec, session),
                    explanation_outcome=saved_explanation_outcome(opportunity),
                    explanation_sentences=sentences,
                    attempts_used=attempts,
                    attempts_remaining=max(0, spec.interaction.maximum_attempts - attempts),
                )
            )
            used_lessons.add(opportunity.id)
            break
        if len(moments) == 3:
            break
    return moments


def _good_moments(
    game: Game, moves: list[ReviewMoveRead], rows: dict[int, GameMoveReview], session: Session
) -> list[ReviewGoodMomentRead]:
    """Display proof, independent of session eligibility and prospective credit caps."""
    positions = {
        position.id: position
        for position in session.exec(select(Position).where(Position.game_id == game.id)).all()
    }
    analyses = {
        analysis.id: analysis
        for analysis in session.exec(
            select(EngineAnalysis).join(Position).where(Position.game_id == game.id)
        ).all()
    }
    candidates = []
    for move in moves:
        row = rows.get(move.ply)
        if not move.is_owner_move or row is None or row.move_uci != move.move_uci:
            continue
        source = positions.get(row.source_position_id)
        analysis = analyses.get(row.before_analysis_id)
        if source is None or analysis is None or source.fen != move.source_fen:
            continue
        previous = rows.get(move.ply - 1)
        proof, _ = positive_move_proof(
            row,
            source,
            analysis,
            predecessor=positions.get(previous.source_position_id) if previous else None,
            preceding_move_uci=previous.move_uci if previous else None,
        )
        if proof is None:
            continue
        # The award helper's assistance assertion is not a display-only claim.
        explanation = str(proof["explanation"]).replace(
            " No in-app hint was revealed at this position.", ""
        )
        candidates.append(
            (
                _credit_priority(proof, analysis),
                ReviewGoodMomentRead(
                    ply=move.ply,
                    san=move.san,
                    skill_id=proof["skill_id"],
                    explanation=explanation,
                    line=proof["line"],
                ),
            )
        )
    return [moment for _, moment in sorted(candidates, key=lambda item: item[0])[:3]]


def _exact_move(before: Probe | None, reached: Probe | None) -> ReviewExactRead | None:
    if not isinstance(before, ExactResult) or not isinstance(reached, ExactResult):
        return None
    after = other_side(reached)
    assert isinstance(after, ExactResult)

    start, end = _EXACT_RANK[before.outcome], _EXACT_RANK[after.outcome]
    verdict: ReviewExactVerdict
    if end == start:
        verdict = "kept"
    elif end > start:
        verdict = "improved"
    elif end == 0:
        verdict = "win_to_draw"
    elif start == 0:
        verdict = "draw_to_loss"
    else:
        verdict = "win_to_loss"
    return ReviewExactRead(before=before, after=after, verdict=verdict)


def exact_move_online(game: Game, ply: int, client: httpx.Client) -> ReviewExactRead:
    """The move's exact result, looking up online what the local tables lack.

    Only for a request the player made: each position the local tables cannot
    answer is sent to the public table service once, and nothing is stored.
    """
    if not 1 <= ply <= len(game.moves):
        raise ExactLookupUnavailable("not_found")
    # Review gives no exact result from a null move on, so neither does this.
    if not all(chess.Move.from_uci(uci) for uci in game.moves[:ply]):
        raise ExactLookupUnavailable("not_covered")
    board = board_from(game.headers.get("FEN"))
    for uci in game.moves[: ply - 1]:
        board.push_uci(uci)
    before_board = board.copy(stack=False)
    board.push_uci(game.moves[ply - 1])
    tables = installed_tables()
    probes: list[Probe] = []
    online = False
    for position in (before_board, board):
        probe = tables.probe(position)
        if isinstance(probe, NoExactResult):
            if not online_lookup_possible(position):
                raise ExactLookupUnavailable("not_covered")
            probe = lookup_online(position, client)
            online = True
        if isinstance(probe, NoExactResult):
            raise ExactLookupUnavailable(probe.reason)
        probes.append(probe)
    exact = _exact_move(probes[0], probes[1])
    assert exact is not None
    return exact.model_copy(update={"source": "online" if online else "tables"})


def build_game_review(
    game: Game, session: Session, *, include_key_moments: bool = True
) -> GameReviewRead:
    rows = {
        row.ply: row
        for row in session.exec(
            select(GameMoveReview).where(GameMoveReview.game_id == game.id)
        ).all()
    }
    positions = {
        position.id: position
        for position in session.exec(select(Position).where(Position.game_id == game.id)).all()
    }
    analyses = {
        analysis.id: analysis
        for analysis in session.exec(
            select(EngineAnalysis).join(Position).where(Position.game_id == game.id)
        ).all()
    }
    # The second-line search of each position, by FEN: a review row's own
    # source position is not needed, so games without rows still get gaps.
    second_lines = {
        positions[position_id].fen: analysis
        for position_id, analysis in second_line_searches(analyses.values()).items()
        if position_id in positions
    }
    sparring = project_sparring(session, game, rows, positions)
    initial_sparring_eligible = False
    credit_projection = project_move_credits(game, session)
    board = board_from(game.headers.get("FEN"))
    tables: EndgameTables | None = None

    def probe_position() -> Probe | None:
        nonlocal tables
        if board.occupied.bit_count() > 5 or board.castling_rights:
            return None
        if tables is None:
            tables = installed_tables()
        return tables.probe(board)

    # The reached position of one ply is the source of the next.
    before_probe = probe_position() if game.moves else None
    initial_fen = board.fen()
    initial_probability = rows[1].before_probability if 1 in rows else None
    initial_white_probability = (
        (initial_probability if board.turn else 1.0 - initial_probability)
        if initial_probability is not None
        else None
    )
    moves = []
    counts = {"sound": 0, "inaccuracy": 0, "mistake": 0, "blunder": 0, "unscored": 0}
    owner_losses = []
    total_owner_moves = 0
    legal_history = True
    for ply, uci in enumerate(game.moves, 1):
        source_fen = board.fen()
        mover = "white" if board.turn else "black"
        move = board.parse_uci(uci)
        best_gap, is_only_move = only_move(board, uci, second_lines.get(source_fen))
        legal_history = legal_history and bool(move)
        san = board.san(move)
        board.push(move)
        reached_probe = probe_position() if legal_history else None
        exact = _exact_move(before_probe, reached_probe)
        before_probe = reached_probe
        row = rows.get(ply)
        source = positions.get(row.source_position_id) if row else None
        reached = positions.get(row.reached_position_id) if row else None
        row_matches = (
            row is not None
            and legal_history
            and source is not None
            and reached is not None
            and source.fen == source_fen
            and reached.fen == board.fen()
            and row.move_uci == uci
            and row.san == san
            and row.mover == mover
        )
        if ply == 1 and row is not None and row_matches:
            initial_sparring_eligible = winning_position(
                game,
                board_from(initial_fen),
                source,
                analyses.get(row.before_analysis_id),
            )
        before = row.before_probability if row is not None else None
        after = row.after_probability if row is not None else None
        loss = review_loss(before, after)
        is_owner = game.owner_color == mover
        # Every move gets a band, so replay can stop at the opponent's mistakes too;
        # only the owner's count toward accuracy and band_counts.
        band = review_band(loss)
        credit, credit_exclusion = (
            credit_projection.get(ply, (None, "missing source analysis"))
            if is_owner
            else (None, None)
        )
        if is_owner:
            total_owner_moves += 1
            counts[band] += 1
            if loss is not None:
                owner_losses.append(loss)
        moves.append(
            ReviewMoveRead(
                ply=ply,
                source_fen=source_fen,
                fen=board.fen(),
                move_uci=uci,
                san=san,
                mover=mover,
                before_probability=before,
                after_probability=after,
                white_probability=(after if board.turn else 1.0 - after)
                if after is not None
                else None,
                loss=loss,
                band=band,
                exact=exact,
                best_gap=best_gap,
                only_move=is_only_move,
                is_owner_move=is_owner,
                credit=credit,
                credit_exclusion=credit_exclusion,
                sparring_eligible=bool(
                    row is not None
                    and row_matches
                    and winning_position(game, board, reached, analyses.get(row.after_analysis_id))
                ),
                sparring=sparring.get(ply),
            )
        )
    moments = _key_moments(game, moves, rows, session) if include_key_moments else []
    study_session = None
    if moments:
        domain = f"game_analysis:{game.id}"
        study_session = session.exec(
            select(StudySession)
            .where(StudySession.player_id == game.owner_player_id, StudySession.domain == domain)
            .order_by(col(StudySession.started_at).desc())
        ).first()
        if study_session is None:
            assert game.owner_player_id is not None
            study_session = StudySession(player_id=game.owner_player_id, domain=domain)
            session.add(study_session)
    if include_key_moments:
        session.commit()
    good_moments = _good_moments(game, moves, rows, session)
    return GameReviewRead(
        game_id=game.id,
        owner_color=game.owner_color,
        initial_fen=initial_fen,
        initial_white_probability=initial_white_probability,
        initial_sparring_eligible=initial_sparring_eligible,
        initial_sparring=sparring.get(0),
        moves=moves,
        accuracy=100.0 * (1.0 - sum(owner_losses) / len(owner_losses)) if owner_losses else None,
        scored_moves=len(owner_losses),
        total_owner_moves=total_owner_moves,
        band_counts=counts,
        key_moments=moments,
        good_moments=good_moments,
        session_id=study_session.id if study_session is not None else None,
        backfill_required=any(ply not in rows for ply in range(1, len(game.moves) + 1)),
        skill_names=skill_names(
            [m.lesson.diagnosis.primary for m in moments if m.lesson.diagnosis is not None]
            + [m.skill_id for m in good_moments]
            + [
                move.credit["skill_id"]
                for move in moves
                if move.credit is not None and isinstance(move.credit.get("skill_id"), str)
            ]
        ),
    )
