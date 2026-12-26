from collections.abc import AsyncIterator, Iterator
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

import httpx
from chess_lesson_spec import LessonSpec
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import String, case, cast, func
from sqlmodel import Session, col, select
from starlette.types import Receive, Scope, Send

from spot64.api.analysis_explanation import explanation_calls
from spot64.api.auth import require_authenticated_player, require_player_token
from spot64.api.game_deletion import (
    delete_owned_games,
    invalidate_deleted_game_cache,
    publish_game_deletion,
)
from spot64.api.game_review import (
    ExactLookupUnavailable,
    GameReviewRead,
    ReviewExactRead,
    build_game_review,
    exact_move_online,
)
from spot64.api.insights import free_analysis_manager
from spot64.api.learning import _reverify_persisted_lesson
from spot64.api.lesson_explanations import saved_explanation_outcome
from spot64.api.online_lookup_limit import LookupLimitReached, online_lookups
from spot64.api.pagination import PaginatedResponse, decode_timestamp_uuid_cursor, encode_cursor
from spot64.api.review_move import (
    ReviewComparisonRead,
    coach_review_comparison,
    explain_review_comparison,
    review_comparison,
)
from spot64.api.skill_names import skill_names
from spot64.api.variant_games import is_standard, require_standard
from spot64.chess.analysis.jobs import (
    GameReviewSourceNotFound,
    backfill_game_review,
    submit_analysis_job,
)
from spot64.chess.analysis.live_progress import AnalysisProgress
from spot64.chess.analysis.models import (
    AnalysisJob,
    EngineAnalysis,
    GameMoveReview,
    PersistedDiagnosis,
    PersistedLessonOpportunity,
)
from spot64.chess.analysis.notifications import (
    AnalysisJobSubscription,
    AnalysisSubscriptionLimit,
    read_analysis_progress,
)
from spot64.chess.boards import board_from
from spot64.chess.games.models import Game
from spot64.chess.games.online_import import (
    OnlineImportError,
    Source,
    fetch_online_games,
    source_identity,
)
from spot64.chess.positions.models import Position
from spot64.chess.variants import (
    UnsupportedVariantError,
    board_variant,
    stored_variant,
    variant_of,
)
from spot64.content.models import StudySession
from spot64.content.puzzle_practice import lock_puzzle_player
from spot64.explanations.assembly import ExplanationOutcome
from spot64.explanations.motifs.wording import Tone
from spot64.explanations.sentence_evidence import SentenceEvidence
from spot64.explanations.settings import (
    local_explanation_owner_generation,
    read_local_explanation_provider,
)
from spot64.learning.diagnosis.visibility import is_provisional_lesson, visible_game_lesson
from spot64.learning.scheduling.spaced_repetition import ReviewSchedule
from spot64.persistence.database import get_session
from spot64.providers.engine.tablebase_remote import online_tables_client

router = APIRouter(tags=["games"])


class GameCreate(BaseModel):
    owner_color: Literal["white", "black"]
    pgn: str
    player_id: str


class GameRead(BaseModel):
    id: UUID
    pgn: str
    white: str
    black: str
    result: str
    # ``chess`` for standard; else the variant's UCI name, or a legacy tag as written.
    variant: str

    @classmethod
    def from_game(cls, game: Game) -> "GameRead":
        return cls(
            id=game.id,
            pgn=game.pgn,
            white=game.white,
            black=game.black,
            result=game.result,
            variant=stored_variant(game.headers),
        )


class GameDeleteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    game_ids: list[UUID] = Field(min_length=1)


class GameDeleteRead(BaseModel):
    deleted_game_ids: list[UUID]
    deleted_session_ids: list[UUID]


def _delete_games(game_ids: set[UUID], request: Request, session: Session) -> GameDeleteRead:
    player_id = require_authenticated_player(request, session)
    try:
        lock_puzzle_player(player_id, session)
        session.expire_all()
        require_player_token(request, player_id, session)
        deleted = delete_owned_games(session, player_id, game_ids)
        invalidate_deleted_game_cache(session, request, player_id, deleted)
        session.commit()
    except Exception:
        session.rollback()
        raise
    publish_game_deletion(session, request, deleted)
    return GameDeleteRead(
        deleted_game_ids=deleted.game_ids, deleted_session_ids=deleted.session_ids
    )


@router.delete("/v1/games/{game_id}", response_model=GameDeleteRead)
def delete_game(
    game_id: UUID, request: Request, session: Session = Depends(get_session)
) -> GameDeleteRead:
    return _delete_games({game_id}, request, session)


@router.post("/v1/games/delete", response_model=GameDeleteRead)
def delete_games(
    selection: GameDeleteCreate, request: Request, session: Session = Depends(get_session)
) -> GameDeleteRead:
    return _delete_games(set(selection.game_ids), request, session)


class AnalysisJobRead(BaseModel):
    id: UUID
    game_id: UUID
    status: str
    progress: AnalysisProgress | None = None


def _analysis_snapshot(job: AnalysisJob, session: Session, *, progress: bool) -> AnalysisJobRead:
    state = AnalysisJobRead.model_validate(job, from_attributes=True)
    if progress and job.status == "running":
        live = read_analysis_progress(session.get_bind().engine, job.id)
        if live is not None:
            state.progress = live
    return state


class OnlineImportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Source
    username: str = Field(min_length=2, max_length=30, pattern=r"^[A-Za-z0-9_-]+$")
    max_games: int = Field(default=10, ge=1, le=50, strict=True)


class OnlineImportGameRead(BaseModel):
    id: UUID
    white: str
    black: str
    result: str
    owner_color: Literal["white", "black"]
    analysis_job_id: UUID


class OnlineImportRead(BaseModel):
    imported_count: int
    duplicate_count: int
    skipped_count: int
    games: list[OnlineImportGameRead]
    message: str


class GameLearningSessionRead(BaseModel):
    session_id: str | None
    lessons: list[LessonSpec]
    explanation_outcomes: dict[str, ExplanationOutcome] = Field(default_factory=dict)
    explanation_sentences: dict[str, list[SentenceEvidence]] = Field(default_factory=dict)
    played_moves: dict[str, str] = Field(default_factory=dict)
    next_cursor: str | None
    # A name for every lesson diagnosis code in ``lessons``.
    skill_names: dict[str, str]
    # The lessons whose mistake was found by an engine without a passing result of its own
    # for that type.
    provisional_lesson_ids: list[str]


def _get_owned_game(game_id: UUID, request: Request, session: Session) -> Game:
    player_id = require_authenticated_player(request, session)
    game = session.get(Game, game_id)
    if game is None or game.owner_player_id != player_id:
        raise HTTPException(status_code=404, detail="Game not found")
    return game


def _decode_game_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        return decode_timestamp_uuid_cursor(cursor)
    except ValueError as error:
        raise HTTPException(status_code=400, detail="Invalid cursor") from error


@router.post("/v1/games", response_model=GameRead)
def create_game(
    game_in: GameCreate, request: Request, session: Session = Depends(get_session)
) -> GameRead:
    import io

    import chess.pgn

    require_player_token(request, game_in.player_id, session)

    pgn_io = io.StringIO(game_in.pgn)
    chess_game = chess.pgn.read_game(pgn_io)

    if not chess_game:
        raise HTTPException(status_code=400, detail="Invalid PGN")
    try:
        variant_of(chess_game.headers)
    except UnsupportedVariantError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    # The reader records a malformed starting FEN here; ``board()`` would raise it.
    if chess_game.errors:
        raise HTTPException(
            status_code=400, detail=f"Invalid PGN: {chess_game.errors[0]}"
        ) from None
    try:
        board_variant(chess_game.board())
    except UnsupportedVariantError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None

    moves = [move.uci() for move in chess_game.mainline_moves()]
    white = chess_game.headers.get("White", "Unknown")
    black = chess_game.headers.get("Black", "Unknown")
    headers = dict(chess_game.headers)
    # The same game pasted again for the same side would repeat its lessons: point to the
    # saved copy instead. Any differing tag (event, round, time) is a different game.
    # The owner write fence makes the check and the insert one step for simultaneous pastes.
    lock_puzzle_player(game_in.player_id, session)
    for existing in session.exec(
        select(Game).where(
            Game.owner_player_id == game_in.player_id,
            Game.owner_color == game_in.owner_color,
            Game.white == white,
            Game.black == black,
        )
    ):
        if existing.moves == moves and existing.headers == headers:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "duplicate_game",
                    "message": "This game is already in your games.",
                    "game_id": str(existing.id),
                },
            )

    game = Game(
        pgn=game_in.pgn,
        white=white,
        black=black,
        result=chess_game.headers.get("Result", "*"),
        date=chess_game.headers.get("Date"),
        headers=headers,
        moves=moves,
        owner_player_id=game_in.player_id,
        owner_color=game_in.owner_color,
    )

    session.add(game)
    session.commit()
    session.refresh(game)
    return GameRead.from_game(game)


@router.post("/v1/games/import-online", response_model=OnlineImportRead)
async def import_online_games(
    game_in: OnlineImportCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
) -> OnlineImportRead:
    player_id = require_authenticated_player(request, session)
    try:
        fetched = await fetch_online_games(game_in.source, game_in.username, game_in.max_games)
    except OnlineImportError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error

    identities = {
        identity
        for headers in session.exec(select(Game.headers).where(Game.owner_player_id == player_id))
        if (identity := source_identity(headers)) is not None
    }
    imported: list[OnlineImportGameRead] = []
    rows: list[Game | AnalysisJob] = []
    duplicates = 0
    for candidate in fetched.games:
        identity = source_identity(candidate.headers)
        if identity is not None and identity in identities:
            duplicates += 1
            continue
        if identity is None:
            raise HTTPException(
                status_code=400,
                detail="Online PGN is missing a supported game Site or Link identity.",
            )
        identities.add(identity)
        game = Game(
            pgn=candidate.pgn,
            headers=candidate.headers,
            moves=candidate.moves,
            white=candidate.headers["White"],
            black=candidate.headers["Black"],
            result=candidate.headers["Result"],
            date=candidate.headers.get("Date"),
            owner_player_id=player_id,
            owner_color=candidate.owner_color,
        )
        job = AnalysisJob(game_id=game.id)
        rows.extend((game, job))
        imported.append(
            OnlineImportGameRead(
                id=game.id,
                white=game.white,
                black=game.black,
                result=game.result,
                owner_color=candidate.owner_color,
                analysis_job_id=job.id,
            )
        )
    session.add_all(rows)
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise
    pool_manager = getattr(request.app.state, "engine_pool_manager", None)
    for game_read in imported:
        background_tasks.add_task(
            submit_analysis_job, player_id, game_read.analysis_job_id, pool_manager
        )
    message = f"Imported {len(imported)} new game{'s' if len(imported) != 1 else ''}."
    if duplicates:
        message += f" {duplicates} duplicate game(s) already in your library."
    if fetched.skipped_count:
        message += f" Skipped {fetched.skipped_count} non-standard game(s)."
    if not fetched.games:
        message += " No standard games were found."
    return OnlineImportRead(
        imported_count=len(imported),
        duplicate_count=duplicates,
        skipped_count=fetched.skipped_count,
        games=imported,
        message=message,
    )


@router.get("/v1/games", response_model=PaginatedResponse[GameRead])
def list_games(
    request: Request,
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=100),
    session: Session = Depends(get_session),
) -> PaginatedResponse[GameRead]:
    player_id = require_authenticated_player(request, session)
    query = (
        select(Game)
        .where(Game.owner_player_id == player_id)
        .order_by(col(Game.created_at).desc(), col(Game.id).desc())
    )

    if cursor:
        created_at, last_id = _decode_game_cursor(cursor)
        query = query.where(
            (Game.created_at < created_at) | ((Game.created_at == created_at) & (Game.id < last_id))
        )

    query = query.limit(limit + 1)
    games = session.exec(query).all()

    next_cursor = None
    if len(games) > limit:
        next_game = games[limit - 1]
        next_cursor = encode_cursor(
            {"created_at": next_game.created_at.isoformat(), "id": str(next_game.id)}
        )
        games = games[:limit]

    game_reads = [GameRead.from_game(g) for g in games]
    return PaginatedResponse(items=game_reads, next_cursor=next_cursor)


@router.get("/v1/games/{game_id}", response_model=GameRead)
def get_game(game_id: UUID, request: Request, session: Session = Depends(get_session)) -> GameRead:
    return GameRead.from_game(_get_owned_game(game_id, request, session))


@router.get("/v1/games/{game_id}/learning-opportunities", response_model=GameLearningSessionRead)
def list_learning_opportunities(
    game_id: UUID,
    player_id: str,
    request: Request,
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=100),
    session: Session = Depends(get_session),
) -> GameLearningSessionRead:
    lock_puzzle_player(player_id, session)
    session.expire_all()
    require_player_token(request, player_id, session)
    game = session.get(Game, game_id)
    if game is None or game.owner_player_id != player_id:
        raise HTTPException(status_code=404, detail="Owned game not found")

    query = (
        select(PersistedLessonOpportunity)
        .join(
            ReviewSchedule,
            (col(ReviewSchedule.player_id) == player_id)
            & (
                func.replace(col(ReviewSchedule.item_id), "-", "")
                == func.replace(cast(col(PersistedLessonOpportunity.id), String), "-", "")
            ),
        )
        .where(PersistedLessonOpportunity.game_id == game_id)
        .where(PersistedLessonOpportunity.player_id == player_id)
        .order_by(
            col(PersistedLessonOpportunity.created_at).desc(),
            col(PersistedLessonOpportunity.id).desc(),
        )
    )

    if cursor:
        created_at, last_id = _decode_game_cursor(cursor)
        query = query.where(
            (PersistedLessonOpportunity.created_at < created_at)
            | (
                (PersistedLessonOpportunity.created_at == created_at)
                & (PersistedLessonOpportunity.id < last_id)
            )
        )

    query = query.limit(limit + 1)
    opportunities = session.exec(query).all()

    next_cursor = None
    if len(opportunities) > limit:
        next_opp = opportunities[limit - 1]
        next_cursor = encode_cursor(
            {"created_at": next_opp.created_at.isoformat(), "id": str(next_opp.id)}
        )
        opportunities = opportunities[:limit]

    specs = []
    explanation_outcomes: dict[str, ExplanationOutcome] = {}
    explanation_sentences: dict[str, list[SentenceEvidence]] = {}
    played_moves: dict[str, str] = {}
    move_by_position = (
        dict(
            session.exec(
                select(GameMoveReview.source_position_id, GameMoveReview.move_uci)
                .where(GameMoveReview.game_id == game_id)
                .where(GameMoveReview.mover == game.owner_color)
                .where(
                    col(GameMoveReview.source_position_id).in_(
                        [opportunity.source_position_id for opportunity in opportunities]
                    )
                )
            ).all()
        )
        if opportunities and game.owner_color is not None
        else {}
    )
    fallbacks_remaining = 1
    for opportunity in opportunities:
        sentences: list[SentenceEvidence] = []
        spec = visible_game_lesson(opportunity, session, sentences=sentences)
        if spec is None:
            continue
        if not spec.hints:
            if opportunity.verification_status == "invalid":
                continue
            upgraded, used_fallback = _reverify_persisted_lesson(
                opportunity,
                session,
                allow_fallback=fallbacks_remaining > 0,
                for_display=True,
                sentences=sentences,
            )
            if used_fallback:
                fallbacks_remaining -= 1
            session.add(opportunity)
            if upgraded is None:
                continue
            spec = upgraded
            if spec.diagnosis is None:
                continue
            spec.diagnosis.secondary = []
        # The opportunity UUID is the client-submittable handle for its persisted lesson.
        spec.lesson_id = str(opportunity.id)
        specs.append(spec)
        explanation_sentences[spec.lesson_id] = sentences
        played_move = move_by_position.get(opportunity.source_position_id)
        if played_move is not None:
            played_moves[spec.lesson_id] = played_move
        outcome = saved_explanation_outcome(opportunity)
        if outcome is not None:
            explanation_outcomes[spec.lesson_id] = outcome
    session_domain = f"game_analysis:{game_id}"
    study_session = session.exec(
        select(StudySession)
        .where(StudySession.player_id == player_id)
        .where(StudySession.domain == session_domain)
        .order_by(col(StudySession.started_at).desc())
    ).first()
    if specs and study_session is None:
        study_session = StudySession(player_id=player_id, domain=session_domain)
        session.add(study_session)
    response = GameLearningSessionRead(
        session_id=study_session.id if study_session is not None else None,
        lessons=specs,
        explanation_outcomes=explanation_outcomes,
        explanation_sentences=explanation_sentences,
        played_moves=played_moves,
        next_cursor=next_cursor,
        skill_names=skill_names(spec.diagnosis.primary for spec in specs if spec.diagnosis),
        provisional_lesson_ids=[
            spec.lesson_id for spec in specs if is_provisional_lesson(spec, session)
        ],
    )
    session.commit()
    return response


@router.post(
    "/v1/games/{game_id}/analysis-jobs",
    response_model=AnalysisJobRead,
    response_model_exclude_unset=True,
)
def create_analysis_job(
    game_id: UUID,
    background_tasks: BackgroundTasks,
    request: Request,
    session: Session = Depends(get_session),
) -> AnalysisJob:
    player_id = require_authenticated_player(request, session)
    lock_puzzle_player(player_id, session)
    session.expire_all()
    game = _get_owned_game(game_id, request, session)
    owner_player_id = game.owner_player_id
    if owner_player_id is None:
        raise HTTPException(status_code=404, detail="Game not found")

    if game.owner_color is None:
        raise HTTPException(
            status_code=409, detail="Cannot analyse a legacy game without owner_color"
        )
    require_standard(game, "game analysis")

    job = AnalysisJob(game_id=game_id)
    session.add(job)
    session.commit()
    session.refresh(job)

    pool_manager = getattr(request.app.state, "engine_pool_manager", None)
    background_tasks.add_task(submit_analysis_job, owner_player_id, job.id, pool_manager)
    return job


@router.get(
    "/v1/analysis-jobs/{job_id}", response_model=AnalysisJobRead, response_model_exclude_unset=True
)
def get_analysis_job(
    job_id: UUID, request: Request, session: Session = Depends(get_session)
) -> AnalysisJobRead:
    job = _get_owned_analysis_job(job_id, require_authenticated_player(request, session), session)
    return _analysis_snapshot(job, session, progress=True)


def _get_owned_analysis_job(job_id: UUID, player_id: str, session: Session) -> AnalysisJob:
    job = session.get(AnalysisJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Analysis job not found")
    game = session.get(Game, job.game_id)
    if game is None or game.owner_player_id != player_id:
        raise HTTPException(status_code=404, detail="Analysis job not found")
    return job


@router.get("/v1/analysis-jobs/{job_id}/events")
async def analysis_job_events(
    job_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
    include_progress: bool = False,
) -> StreamingResponse:
    # Reject unauthenticated/foreign/missing access before starting the response.
    # Do not retain the dependency's read transaction during the subscription.
    try:
        player_id = require_authenticated_player(request, session)
        _get_owned_analysis_job(job_id, player_id, session)
        engine = session.get_bind().engine
    finally:
        session.close()

    try:
        listener = AnalysisJobSubscription(
            engine, job_id, player_id, receive_progress=include_progress
        )
    except AnalysisSubscriptionLimit as error:
        raise HTTPException(status_code=429, detail="Too many analysis streams") from error

    def snapshot() -> AnalysisJobRead:
        with Session(engine) as current:
            job = _get_owned_analysis_job(
                job_id, require_authenticated_player(request, current), current
            )
            return _analysis_snapshot(job, current, progress=include_progress)

    try:
        # Register BEFORE this fresh transaction so a racing commit cannot be
        # lost between the current-state read and the first notification wait.
        initial = snapshot()
    except BaseException:
        listener.close()
        raise

    async def events() -> AsyncIterator[str]:
        try:
            state = initial
            while True:
                yield state.model_dump_json(exclude_unset=True) + "\n"
                if state.status in {"completed", "failed"}:
                    return
                while await listener.wait():
                    if listener.status_changed:
                        try:
                            current = snapshot()
                        except HTTPException as error:
                            # Deletion may commit just before its close notification.
                            if error.status_code in {401, 404}:
                                return
                            raise
                    elif state.status == "running":
                        live = read_analysis_progress(engine, job_id)
                        if live is None or live is state.progress:
                            continue
                        current = state.model_copy(update={"progress": live})
                    else:
                        continue
                    if current != state:
                        state = current
                        break
                else:
                    return
        finally:
            listener.close()

    class JobEventStream(StreamingResponse):
        async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
            try:
                await super().__call__(scope, receive, send)
            finally:
                # Also covers disconnect while sending headers, before the
                # body generator has entered its own finally-protected block.
                listener.close()

    return JobEventStream(
        events(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"}
    )


class EngineAnalysisRead(BaseModel):
    id: UUID
    config: dict[str, Any]
    raw_result: list[dict[str, Any]]

    model_config = ConfigDict(from_attributes=True)


class GameAnalysisStatusRead(BaseModel):
    status: str
    job_id: UUID | None = None


class PositionRead(BaseModel):
    id: UUID
    fen: str
    half_move_clock: int
    full_move_number: int
    side_to_move: str
    canonical_id: str
    analysis: EngineAnalysisRead | None = None
    diagnoses: list[PersistedDiagnosis] = []

    model_config = ConfigDict(from_attributes=True)


@router.get(
    "/v1/games/{game_id}/analysis-status",
    response_model=GameAnalysisStatusRead,
    response_model_exclude_unset=True,
)
def get_game_analysis_status(
    game_id: UUID, request: Request, session: Session = Depends(get_session)
) -> GameAnalysisStatusRead:
    _get_owned_game(game_id, request, session)
    analysis_job = session.exec(
        select(AnalysisJob)
        .where(AnalysisJob.game_id == game_id)
        .order_by(col(AnalysisJob.created_at).desc())
    ).first()
    if analysis_job is None:
        return GameAnalysisStatusRead(status="not_analysed")
    return GameAnalysisStatusRead(status=analysis_job.status, job_id=analysis_job.id)


@router.get("/v1/games/{game_id}/positions", response_model=list[PositionRead])
def get_game_positions(
    game_id: UUID, request: Request, session: Session = Depends(get_session)
) -> list[PositionRead]:
    game = _get_owned_game(game_id, request, session)
    if not is_standard(game):
        # A variant game is never analysed (``require_standard``), so it has no
        # positions; its moves need not replay on a standard board.
        return []
    # Only the positions the game passed through. Searches along a lesson's
    # verified lines are stored as positions of the game too, so the
    # evidence can name them, but they are not moves of this game.
    board = board_from(game.headers.get("FEN"))
    game_fens = [board.fen()]
    for move in game.moves:
        board.push_uci(move)
        game_fens.append(board.fen())
    positions = session.exec(
        select(Position)
        .where(Position.game_id == game_id, col(Position.fen).in_(game_fens))
        .order_by(
            col(Position.full_move_number),
            case((col(Position.side_to_move) == "w", 0), else_=1),
        )
    ).all()
    diagnoses_by_position: dict[UUID, list[PersistedDiagnosis]] = {
        position.id: [] for position in positions
    }
    opportunities = session.exec(
        select(PersistedLessonOpportunity).where(PersistedLessonOpportunity.game_id == game.id)
    ).all()
    for opportunity in opportunities:
        spec = visible_game_lesson(opportunity, session)
        if spec is None or spec.diagnosis is None:
            continue
        if opportunity.source_position_id is None:
            raise RuntimeError("Persisted lesson opportunity has no source position")
        try:
            diagnoses_by_position[opportunity.source_position_id].append(
                PersistedDiagnosis.model_validate(spec.diagnosis.model_dump())
            )
        except KeyError as error:
            raise RuntimeError(
                "Persisted lesson opportunity source position does not belong to its game"
            ) from error
    result: list[PositionRead] = []
    for position in positions:
        analysis = session.exec(
            select(EngineAnalysis)
            .where(EngineAnalysis.position_id == position.id)
            .order_by(col(EngineAnalysis.created_at).desc())
        ).first()
        position_data = position.model_dump()
        position_data["analysis"] = analysis
        position_data["diagnoses"] = diagnoses_by_position[position.id]
        result.append(PositionRead.model_validate(position_data))
    return result


@router.get("/v1/games/{game_id}/review", response_model=GameReviewRead)
def get_game_review(
    game_id: UUID, request: Request, session: Session = Depends(get_session)
) -> GameReviewRead:
    game = _get_owned_game(game_id, request, session)
    require_standard(game, "game review")
    return build_game_review(game, session)


class ReviewExplanationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    coach: Literal["standard", "experimental"] = Field(
        default="standard",
        description="`experimental` adds a lesson from a new search, which takes a few seconds.",
    )
    tone: Tone = Field(
        default="serious",
        description="How the experimental coach speaks. It changes the words and never a fact.",
    )


@router.post("/v1/games/{game_id}/review/{ply:int}/explanation")
async def explain_review_move(
    game_id: UUID,
    ply: int,
    request: Request,
    body: ReviewExplanationRequest | None = None,
    session: Session = Depends(get_session),
) -> ReviewComparisonRead | None:
    game = _get_owned_game(game_id, request, session)
    require_standard(game, "game review")
    comparison = review_comparison(session, game, ply)
    if comparison is None:
        return None
    player_id = game.owner_player_id
    assert player_id is not None
    if body is not None and body.coach == "experimental":
        manager = free_analysis_manager(request)
        session.close()
        calls = explanation_calls(request, "coach_lesson_calls")
        with calls.claim(player_id) as ticket:
            return await calls.run(
                player_id, ticket, coach_review_comparison(comparison, manager, body.tone)
            )
    calls = explanation_calls(request)
    with calls.claim(player_id) as ticket:
        generation = session.exec(select(local_explanation_owner_generation(player_id))).one()
        provider = await read_local_explanation_provider(session, player_id, generation)
        session.close()
        return await calls.run(player_id, ticket, explain_review_comparison(comparison, provider))


def online_tables() -> Iterator[httpx.Client]:
    """The HTTP client for online table lookups; tests replace this dependency."""
    with online_tables_client() as client:
        yield client


# Status, client error code and message for each reason a lookup gives no result.
_ONLINE_ERRORS = {
    "not_found": (404, "exact_online_no_move", "Move not found"),
    "not_covered": (
        422,
        "exact_online_not_covered",
        "The online tables have no exact result for this move.",
    ),
    "near_fifty_move_limit": (
        422,
        "exact_online_near_fifty_move_limit",
        "The exact result depends on the fifty-move rule by one move, so it is not shown.",
    ),
    "near_seventy_five_move_limit": (
        422,
        "exact_online_near_seventy_five_move_limit",
        "The exact result depends on the seventy-five-move rule by one move, so it is not shown.",
    ),
    "lookup_failed": (
        502,
        "exact_online_failed",
        "The online endgame tables did not answer. Try again later.",
    ),
}


@router.post(
    "/v1/games/{game_id}/review/{ply:int}/exact-online",
    response_model=ReviewExactRead,
    responses={
        404: {"description": "No such game or move"},
        422: {"description": "No exact result online for this move"},
        429: {"description": "Another lookup is running, or too many were started"},
        502: {"description": "The online table service did not answer usably"},
    },
)
def look_up_exact_move_online(
    game_id: UUID,
    ply: int,
    request: Request,
    session: Session = Depends(get_session),
    client: httpx.Client = Depends(online_tables),
) -> ReviewExactRead:
    """Only this route sends a position off the machine, and only when the player asks."""
    game = _get_owned_game(game_id, request, session)
    require_standard(game, "game review")
    # No database connection waits on the network.
    session.expunge(game)
    session.close()
    # _get_owned_game matched the owner to the signed-in player.
    assert game.owner_player_id is not None
    try:
        with online_lookups.slot(game.owner_player_id):
            return exact_move_online(game, ply, client)
    except LookupLimitReached as error:
        raise HTTPException(
            status_code=429,
            detail={
                "code": "exact_online_busy",
                "message": "Another online lookup is running, or too many were made. "
                "Wait a moment and try again.",
            },
        ) from error
    except ExactLookupUnavailable as error:
        status, code, message = _ONLINE_ERRORS.get(error.reason, _ONLINE_ERRORS["not_covered"])
        raise HTTPException(
            status_code=status, detail={"code": code, "message": message}
        ) from error


@router.post("/v1/games/{game_id}/review/backfill", response_model=GameReviewRead)
async def backfill_review(
    game_id: UUID, request: Request, session: Session = Depends(get_session)
) -> GameReviewRead:
    game = _get_owned_game(game_id, request, session)
    require_standard(game, "game review")
    completed = session.exec(
        select(AnalysisJob.id).where(
            AnalysisJob.game_id == game.id, AnalysisJob.status == "completed"
        )
    ).first()
    if completed is None:
        raise HTTPException(status_code=409, detail="Complete game analysis before review backfill")
    try:
        await backfill_game_review(
            game, session, pool_manager=getattr(request.app.state, "engine_pool_manager", None)
        )
    except GameReviewSourceNotFound as error:
        raise HTTPException(status_code=404, detail="Game not found") from error
    # Backfill releases its write transaction; reauthorize before building
    # the review in case deletion committed while its engine was running.
    session.expire_all()
    game = _get_owned_game(game_id, request, session)
    # A backfill is strictly review/provenance-only. GET separately verifies
    # eligible lessons and creates a retry session.
    return build_game_review(game, session, include_key_moments=False)
