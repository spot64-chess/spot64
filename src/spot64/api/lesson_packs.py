"""Untrusted community lessons: owner-scoped, locally verified, never learning evidence."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime
from hashlib import sha256
from typing import Annotated, Literal, cast
from uuid import UUID

import chess
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import func
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import QueryableAttribute, defer
from sqlmodel import Session, col, delete, select
from sqlmodel.sql.expression import SelectOfScalar

from spot64.api.auth import require_authenticated_player
from spot64.content.puzzle_practice import lock_puzzle_player
from spot64.learning.concept_graph import load_concept_graph
from spot64.learning.curriculum import PATH_PACK_ID
from spot64.lesson_packs.course import (
    alternatives,
    cached_course,
    concept_view,
    find_page,
    follow,
    is_checkpoint,
    licence_for,
    read_course,
    teaching_pages,
)
from spot64.lesson_packs.models import LessonPack, PackLesson
from spot64.lesson_packs.schema import (
    Chapter,
    CoursePackDocument,
    DiagramBlock,
    LessonPackDocument,
    LessonPage,
    PackLessonDocument,
    ProsePage,
    UnitChapter,
    course_lesson,
    parse_pack,
)
from spot64.lesson_packs.service import verify_pack
from spot64.persistence.database import get_session
from spot64.providers.stockfish.pool import EnginePoolManager

router = APIRouter(prefix="/v1/lesson-packs", tags=["lesson-packs"])
MAX_INSTALLED_PACKS = 20
FILE_NOT_KEPT = (
    "Spot64 did not keep a copy of this file when it was added. To be able to save it, "
    "uninstall the pack and add it again from your file."
)


class PageStateRead(BaseModel):
    kind: Literal["prose", "lesson"]
    id: str
    title: str
    # A lesson's check state; a prose page opens once its pack is verified.
    state: str | None
    failing_ply: int | None
    reason: str | None
    # The first rejected accepted answer of a format 2 lesson.
    failing_answer: str | None


class RejectedPositionRead(BaseModel):
    id: str
    # Its place among the unit's checkpoint positions, from 1, for players to read.
    number: int
    reason: str | None


class CheckpointCheckRead(BaseModel):
    """A unit's checkpoint check: counts and reasons, never boards, so positions stay unseen."""

    positions: int
    confirmed: int
    rejected: list[RejectedPositionRead]


class ChapterRead(BaseModel):
    # A format 1 pack is one chapter without an id or title.
    id: str | None
    title: str | None
    pages: list[PageStateRead]
    # A format 3 unit's checkpoint positions, which are not among its pages.
    checkpoint: CheckpointCheckRead | None


class ConceptNameRead(BaseModel):
    id: str
    name: str


class ConceptRead(BaseModel):
    """A concept as the shipped graph has it now; a pointer is never followed on its own."""

    id: str
    name: str
    status: Literal["active", "deprecated", "retired"]
    replaced_by: list[ConceptNameRead]
    prefer: list[ConceptNameRead]


class PageLinkRead(BaseModel):
    id: str
    title: str


class PrerequisiteRead(ConceptRead):
    # Pages of the same pack that teach it. Prerequisites advise and never lock.
    taught_in: list[PageLinkRead]


class LicenceRead(BaseModel):
    """The author's declaration that applies, worked out for display, never written back."""

    licence: str
    licence_from: Literal["page", "chapter", "pack"]
    attribution: str | None
    source: str | None


class PackRead(BaseModel):
    id: str
    title: str
    author: str
    licence: str
    version: str
    description: str | None
    source: str | None
    sha256: str
    format_version: int
    # False for packs added before Spot64 kept files: they cannot be saved again.
    file_kept: bool
    attribution: str | None
    installed_at: datetime
    state: str
    reason: str | None
    # Shipped with Spot64, such as the foundations path, rather than added by the player.
    builtin: bool
    # Chapters and their pages in file order; empty while verification is unavailable.
    chapters: list[ChapterRead]


class LessonRead(BaseModel):
    id: str
    title: str
    pack_id: str
    pack_title: str
    author: str
    builtin: bool
    chapter_title: str | None
    fen: str
    objective: str
    # Format 1 free-text themes; format 2 names concepts instead.
    themes: list[str]
    concepts: list[ConceptRead]
    prerequisites: list[PrerequisiteRead]
    licence: LicenceRead


class BlockRead(BaseModel):
    # A text block has text; a diagram block has a position and maybe a caption.
    text: str | None
    fen: str | None
    caption: str | None


class ProsePageRead(BaseModel):
    id: str
    title: str
    pack_id: str
    pack_title: str
    author: str
    builtin: bool
    chapter_title: str
    blocks: list[BlockRead]
    concepts: list[ConceptRead]
    prerequisites: list[PrerequisiteRead]
    licence: LicenceRead


class MoveCheck(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    # The moves already played from the lesson's start: each learner move and its reply.
    played: list[Annotated[str, Field(pattern=r"^[a-h][1-8][a-h][1-8][qrbn]?$")]] = Field(
        default_factory=list, max_length=8
    )
    move: str | None = Field(default=None, min_length=4, max_length=5)
    hint: bool = False

    @model_validator(mode="after")
    def one_action(self) -> MoveCheck:
        if (self.move is None) != self.hint:
            raise ValueError("Supply either a move or a hint request")
        if len(self.played) % 2:
            raise ValueError("Only learner moves can be checked")
        return self


class AlternativeRead(BaseModel):
    ply: int
    move: str
    san: str
    comment: str | None


class MoveRead(BaseModel):
    accepted: bool
    fen: str
    ply: int
    reply: str | None
    complete: bool
    hints: list[str]
    explanation: str | None
    # Format 2: the accepted answer played and its comment.
    answer: str | None
    comment: str | None
    # After completion: the other accepted answers at each decision point passed.
    also_accepted: list[AlternativeRead]


def _packs() -> SelectOfScalar[LessonPack]:
    # The kept file loads only when it is read: for a format 2 pack whose parsed course is
    # not cached yet (one query per pack, at most 512 KiB each), or to save the file.
    # SQLModel types the column as Mapped; at runtime it is the mapped attribute defer takes.
    original = cast(QueryableAttribute[bytes | None], LessonPack.original)
    return select(LessonPack).options(defer(original))


def _owned(pack_id: str, player_id: str, session: Session) -> LessonPack:
    pack = session.exec(
        _packs().where(LessonPack.pack_id == pack_id, LessonPack.player_id == player_id)
    ).one_or_none()
    if pack is None:
        raise HTTPException(status_code=404, detail="Lesson pack not found")
    return pack


def _lessons(pack: LessonPack, session: Session) -> list[PackLesson]:
    return list(
        session.exec(
            select(PackLesson)
            .where(PackLesson.pack_id == pack.id)
            .order_by(col(PackLesson.position))
        ).all()
    )


def _kept_files(packs: Sequence[LessonPack], session: Session) -> set[UUID]:
    """The packs among these that kept their file, in one query and without loading files."""
    return set(
        session.exec(
            select(LessonPack.id).where(
                col(LessonPack.id).in_([pack.id for pack in packs]),
                col(LessonPack.original).is_not(None),
            )
        ).all()
    )


def course_of(pack: LessonPack) -> CoursePackDocument:
    """A course pack's kept file, the only copy of its chapters and prose."""
    cached = cached_course(pack.sha256)
    if cached is not None:
        return cached
    if pack.original is None:
        raise RuntimeError("A format 2 pack always keeps its file")
    return read_course(pack.sha256, pack.original)


def _page_state(row: PackLesson) -> PageStateRead:
    failed = next((a for a in row.answers or () if a["state"] == "rejected"), None)
    return PageStateRead(
        kind="lesson",
        id=row.lesson_id,
        title=row.title,
        state=row.state,
        failing_ply=row.failing_ply,
        reason=row.reason,
        failing_answer=None if failed is None else failed["id"],
    )


def _checkpoint_check(
    chapter: Chapter, states: dict[str, PageStateRead]
) -> CheckpointCheckRead | None:
    if not isinstance(chapter, UnitChapter) or chapter.checkpoint is None:
        return None
    checked = [states[page.id] for page in chapter.checkpoint_positions()]
    return CheckpointCheckRead(
        positions=len(checked),
        confirmed=sum(1 for state in checked if state.state == "verified"),
        rejected=[
            RejectedPositionRead(id=state.id, number=number, reason=state.reason)
            for number, state in enumerate(checked, start=1)
            if state.state == "rejected"
        ],
    )


def _outline(pack: LessonPack, session: Session) -> list[ChapterRead]:
    if pack.state == "unavailable":
        return []
    rows = _lessons(pack, session)
    if pack.format_version == 1:
        return [
            ChapterRead(
                id=None, title=None, pages=[_page_state(row) for row in rows], checkpoint=None
            )
        ]
    states = {row.lesson_id: _page_state(row) for row in rows}
    return [
        ChapterRead(
            id=chapter.id,
            title=chapter.title,
            checkpoint=_checkpoint_check(chapter, states),
            pages=[
                states[page.id]
                if isinstance(page, LessonPage)
                else PageStateRead(
                    kind="prose",
                    id=page.id,
                    title=page.title,
                    state=None,
                    failing_ply=None,
                    reason=None,
                    failing_answer=None,
                )
                for page in chapter.pages
                if not is_checkpoint(page)
            ],
        )
        for chapter in course_of(pack).chapters
    ]


def concept_reads(ids: list[str]) -> list[ConceptRead]:
    graph = load_concept_graph()
    reads = []
    for concept_id in ids:
        view = concept_view(graph, concept_id)
        reads.append(
            ConceptRead(
                id=view.concept.id,
                name=view.concept.name,
                status=view.concept.status,
                replaced_by=[ConceptNameRead(id=c.id, name=c.name) for c in view.replaced_by],
                prefer=[ConceptNameRead(id=c.id, name=c.name) for c in view.prefer],
            )
        )
    return reads


def _prerequisites(document: CoursePackDocument, ids: list[str]) -> list[PrerequisiteRead]:
    return [
        PrerequisiteRead(
            **concept.model_dump(),
            taught_in=[
                PageLinkRead(id=page.id, title=page.title)
                for page in teaching_pages(document, concept.id)
            ],
        )
        for concept in concept_reads(ids)
    ]


def _licence(
    document: CoursePackDocument, chapter: Chapter, page: ProsePage | LessonPage
) -> LicenceRead:
    licence = licence_for(document, chapter, page)
    return LicenceRead(
        licence=licence.licence,
        licence_from=licence.licence_from,
        attribution=licence.attribution,
        source=licence.source,
    )


def _read(pack: LessonPack, session: Session, kept: set[UUID] | None = None) -> PackRead:
    return PackRead(
        id=pack.pack_id,
        title=pack.title,
        author=pack.author,
        licence=pack.licence,
        version=pack.version,
        description=pack.description,
        source=pack.source,
        sha256=pack.sha256,
        format_version=pack.format_version,
        file_kept=pack.id in (_kept_files([pack], session) if kept is None else kept),
        attribution=None if pack.format_version == 1 else course_of(pack).attribution,
        installed_at=pack.installed_at.replace(tzinfo=UTC),
        state=pack.state,
        reason=pack.reason,
        builtin=pack.builtin,
        chapters=_outline(pack, session),
    )


def enqueue_verification(request: Request, engine: Engine, pack_id: UUID) -> None:
    tasks = cast(
        dict[UUID, asyncio.Task[None]] | None,
        getattr(request.app.state, "lesson_pack_tasks", None),
    )
    if tasks is None:
        # Shutdown owns the remaining tasks; startup marks persisted pending packs for retry.
        return
    lock = cast(asyncio.Lock, request.app.state.lesson_pack_lock)
    manager = cast(EnginePoolManager | None, request.app.state.engine_pool_manager)

    async def run() -> None:
        # Packs share one batch worker, leaving other batch engines to game analysis.
        async with lock:
            await verify_pack(engine, pack_id, manager)

    task = asyncio.create_task(run())
    tasks[pack_id] = task

    def finished(done: asyncio.Task[None]) -> None:
        if tasks.get(pack_id) is done:
            del tasks[pack_id]
        if not done.cancelled():
            done.result()

    task.add_done_callback(finished)


async def cancel_pack_verifications(request: Request, pack_ids: Sequence[UUID]) -> None:
    """Release this owner's verification leases after the deletion transaction."""
    tasks = cast(
        dict[UUID, asyncio.Task[None]] | None,
        getattr(request.app.state, "lesson_pack_tasks", None),
    )
    if tasks is None:
        # Lifespan teardown has already taken responsibility for releasing the leases.
        return
    cancelled = [tasks[pack_id] for pack_id in pack_ids if pack_id in tasks]
    for task in cancelled:
        task.cancel()
    await asyncio.gather(*cancelled, return_exceptions=True)


def write_owner(request: Request, session: Session) -> str:
    player_id = require_authenticated_player(request, session)
    lock_puzzle_player(player_id, session)
    session.expire_all()
    return require_authenticated_player(request, session)


def add_pack_lessons(
    session: Session, pack: LessonPack, document: LessonPackDocument | CoursePackDocument
) -> None:
    """One pending row per lesson, placed by its place in the file, for the check to fill."""
    if isinstance(document, CoursePackDocument):
        # Prose pages and chapter titles are read from the kept file.
        pages = [(chapter, page) for chapter in document.chapters for page in chapter.pages]
        for position, (chapter, page) in enumerate(pages):
            if isinstance(page, LessonPage):
                session.add(
                    PackLesson(
                        pack_id=pack.id,
                        lesson_id=page.id,
                        position=position,
                        chapter_id=chapter.id,
                        title=page.title,
                        payload=page.model_dump(mode="json", exclude_none=True),
                    )
                )
        return
    for position, lesson in enumerate(document.lessons):
        session.add(
            PackLesson(
                pack_id=pack.id,
                lesson_id=lesson.id,
                position=position,
                title=lesson.title,
                payload=lesson.model_dump(),
            )
        )


@router.post("", response_model=PackRead, status_code=201)
async def install_pack(request: Request, session: Session = Depends(get_session)) -> PackRead:
    # The route-specific middleware bounds bytes before JSON parsing.
    require_authenticated_player(request, session)
    session.rollback()
    raw = await request.body()
    try:
        document = parse_pack(raw)
    except (ValueError, ValidationError) as error:
        detail = str(error).encode("utf-8", errors="backslashreplace").decode("utf-8")
        raise HTTPException(status_code=422, detail=detail) from None
    if document.id == PATH_PACK_ID:
        raise HTTPException(
            status_code=409,
            detail=(
                f"The pack id {PATH_PACK_ID!r} belongs to Spot64's foundations path, which "
                "Spot64 installs itself; open it from Foundations"
            ),
        )
    player_id = write_owner(request, session)
    if (
        session.exec(
            select(LessonPack.id).where(
                LessonPack.player_id == player_id, LessonPack.pack_id == document.id
            )
        ).first()
        is not None
    ):
        raise HTTPException(status_code=409, detail="Pack id already installed; uninstall it first")
    # Built-in packs are Spot64's own and never count toward the player's limit.
    installed = session.exec(
        select(func.count())
        .select_from(LessonPack)
        .where(LessonPack.player_id == player_id, col(LessonPack.builtin).is_(False))
    ).one()
    if installed >= MAX_INSTALLED_PACKS:
        raise HTTPException(
            status_code=409,
            detail="At most 20 lesson packs can be installed per player; uninstall a pack first",
        )
    pack = LessonPack(
        player_id=player_id,
        pack_id=document.id,
        title=document.title,
        author=document.author,
        licence=document.licence,
        version=document.version,
        description=document.description,
        source=document.source,
        sha256=sha256(raw).hexdigest(),
        format_version=document.format_version,
        original=raw,
    )
    session.add(pack)
    session.flush()
    add_pack_lessons(session, pack, document)
    installed_id = pack.id
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409, detail="Pack id already installed; uninstall it first"
        ) from None
    result = _read(pack, session)
    engine = session.get_bind()
    session.commit()
    enqueue_verification(request, cast(Engine, engine), installed_id)
    return result


@router.get("", response_model=list[PackRead])
def list_packs(request: Request, session: Session = Depends(get_session)) -> list[PackRead]:
    player_id = require_authenticated_player(request, session)
    # The packs the player added; built-in packs are opened from their own screens.
    packs = session.exec(
        _packs()
        .where(LessonPack.player_id == player_id, col(LessonPack.builtin).is_(False))
        .order_by(col(LessonPack.installed_at))
    ).all()
    kept = _kept_files(packs, session)
    return [_read(pack, session, kept) for pack in packs]


@router.get("/{pack_id}", response_model=PackRead)
def read_pack(pack_id: str, request: Request, session: Session = Depends(get_session)) -> PackRead:
    return _read(_owned(pack_id, require_authenticated_player(request, session), session), session)


@router.get(
    "/{pack_id}/file",
    response_class=Response,
    responses={
        200: {
            "content": {"application/json": {}},
            "description": "The pack file exactly as it was added, with the same SHA-256.",
        },
        409: {"description": "Spot64 did not keep this pack's file when it was added."},
    },
)
def save_pack_file(
    pack_id: str, request: Request, session: Session = Depends(get_session)
) -> Response:
    pack = _owned(pack_id, require_authenticated_player(request, session), session)
    if pack.original is None:
        raise HTTPException(status_code=409, detail=FILE_NOT_KEPT)
    # The pack id is a slug, so it is a safe file name as it stands.
    return Response(
        content=pack.original,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{pack.pack_id}.json"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/{pack_id}/retry", response_model=PackRead)
async def retry_pack(
    pack_id: str, request: Request, session: Session = Depends(get_session)
) -> PackRead:
    pack = _owned(pack_id, write_owner(request, session), session)
    if pack.state not in {"failed", "unavailable"}:
        raise HTTPException(
            status_code=409, detail="Only failed or unavailable verification can retry"
        )
    restart_verification(pack, session)
    session.commit()
    result = _read(pack, session)
    engine = session.get_bind()
    installed_id = pack.id
    session.commit()
    enqueue_verification(request, cast(Engine, engine), installed_id)
    return result


def restart_verification(pack: LessonPack, session: Session) -> None:
    """Make the pack and every answer unchecked again, for the caller to commit and enqueue."""
    pack.state, pack.reason = "pending", None
    session.add(pack)
    for lesson in _lessons(pack, session):
        lesson.state, lesson.failing_ply, lesson.reason = "pending", None, None
        lesson.answers = None
        session.add(lesson)


@router.delete("/{pack_id}", status_code=204)
async def uninstall_pack(
    pack_id: str, request: Request, session: Session = Depends(get_session)
) -> Response:
    pack = _owned(pack_id, write_owner(request, session), session)
    if pack.builtin:
        raise HTTPException(
            status_code=409, detail="This pack is part of Spot64 and cannot be uninstalled"
        )
    installed_id = pack.id
    session.exec(delete(PackLesson).where(col(PackLesson.pack_id) == pack.id))
    session.delete(pack)
    session.commit()
    await cancel_pack_verifications(request, [installed_id])
    return Response(status_code=204)


def _playable(
    pack_id: str, lesson_id: str, request: Request, session: Session
) -> tuple[LessonPack, PackLesson]:
    """Only a verified lesson of a verified pack opens: every accepted answer was confirmed.

    A checkpoint position never opens as a lesson, so it is unseen when a test shows it.
    """
    pack = _owned(pack_id, require_authenticated_player(request, session), session)
    lesson = session.exec(
        select(PackLesson).where(PackLesson.pack_id == pack.id, PackLesson.lesson_id == lesson_id)
    ).one_or_none()
    if (
        lesson is None
        or pack.state != "verified"
        or lesson.state != "verified"
        or (
            pack.format_version != 1
            and is_checkpoint(course_lesson(lesson.payload, pack.format_version))
        )
    ):
        raise HTTPException(status_code=404, detail="Verified pack lesson not found")
    return pack, lesson


def _chapter_of(document: CoursePackDocument, page_id: str) -> Chapter:
    found = find_page(document, page_id)
    if found is None:
        raise RuntimeError("An installed page is always in its pack's kept file")
    return found[0]


@router.get("/{pack_id}/lessons/{lesson_id}", response_model=LessonRead)
def get_lesson(
    pack_id: str, lesson_id: str, request: Request, session: Session = Depends(get_session)
) -> LessonRead:
    pack, row = _playable(pack_id, lesson_id, request, session)
    if pack.format_version == 1:
        lesson = PackLessonDocument.model_validate(row.payload)
        return LessonRead(
            id=lesson.id,
            title=lesson.title,
            pack_id=pack.pack_id,
            pack_title=pack.title,
            author=pack.author,
            builtin=pack.builtin,
            chapter_title=None,
            fen=lesson.fen,
            objective=lesson.objective,
            themes=lesson.themes,
            concepts=[],
            prerequisites=[],
            licence=LicenceRead(
                licence=pack.licence, licence_from="pack", attribution=None, source=pack.source
            ),
        )
    # Play uses the lesson exactly as it was checked; the kept file supplies its chapter.
    page = course_lesson(row.payload, pack.format_version)
    document = course_of(pack)
    chapter = _chapter_of(document, page.id)
    return LessonRead(
        id=page.id,
        title=page.title,
        pack_id=pack.pack_id,
        pack_title=pack.title,
        author=pack.author,
        builtin=pack.builtin,
        chapter_title=chapter.title,
        fen=page.fen,
        objective=page.objective,
        themes=[],
        concepts=concept_reads(page.concepts),
        prerequisites=_prerequisites(document, page.prerequisites),
        licence=_licence(document, chapter, page),
    )


@router.get("/{pack_id}/pages/{page_id}", response_model=ProsePageRead)
def get_page(
    pack_id: str, page_id: str, request: Request, session: Session = Depends(get_session)
) -> ProsePageRead:
    """A prose page is the author's text; it opens once its pack's check has finished."""
    pack = _owned(pack_id, require_authenticated_player(request, session), session)
    if pack.format_version == 1 or pack.state != "verified":
        raise HTTPException(status_code=404, detail="Prose page of a verified pack not found")
    document = course_of(pack)
    found = find_page(document, page_id)
    page = None if found is None else found[1]
    if found is None or not isinstance(page, ProsePage):
        raise HTTPException(status_code=404, detail="Prose page of a verified pack not found")
    chapter = found[0]
    return ProsePageRead(
        id=page.id,
        title=page.title,
        pack_id=pack.pack_id,
        pack_title=pack.title,
        author=pack.author,
        builtin=pack.builtin,
        chapter_title=chapter.title,
        blocks=[
            BlockRead(text=None, fen=block.fen, caption=block.caption)
            if isinstance(block, DiagramBlock)
            else BlockRead(text=block.text, fen=None, caption=None)
            for block in page.blocks
        ],
        concepts=concept_reads(page.concepts),
        prerequisites=_prerequisites(document, page.prerequisites),
        licence=_licence(document, chapter, page),
    )


def _refused(fen: str, ply: int, hints: list[str]) -> MoveRead:
    return MoveRead(
        accepted=False,
        fen=fen,
        ply=ply,
        reply=None,
        complete=False,
        hints=hints,
        explanation=None,
        answer=None,
        comment=None,
        also_accepted=[],
    )


def _check_line(lesson: PackLessonDocument, body: MoveCheck) -> MoveRead:
    ply = len(body.played)
    if ply >= len(lesson.solution) or body.played != lesson.solution[:ply]:
        raise HTTPException(status_code=422, detail="These moves are not on the lesson's line")
    board = chess.Board(lesson.fen)
    for move in body.played:
        board.push_uci(move)
    if body.hint:
        return _refused(board.fen(), ply, lesson.hints)
    if body.move != lesson.solution[ply]:
        return _refused(board.fen(), ply, [])
    board.push_uci(body.move)
    next_ply = ply + 1
    reply = lesson.solution[next_ply] if next_ply < len(lesson.solution) else None
    if reply is not None:
        board.push_uci(reply)
        next_ply += 1
    complete = next_ply == len(lesson.solution)
    return MoveRead(
        accepted=True,
        fen=board.fen(),
        ply=next_ply,
        reply=reply,
        complete=complete,
        hints=[],
        explanation=lesson.explanation if complete else None,
        answer=None,
        comment=None,
        also_accepted=[],
    )


def _check_tree(lesson: LessonPage, body: MoveCheck) -> MoveRead:
    step = follow(lesson, body.played)
    if step is None:
        raise HTTPException(status_code=422, detail="These moves are not on the lesson's lines")
    ply = len(body.played)
    if body.hint:
        return _refused(step.board.fen(), ply, lesson.hints)
    taken = next((answer for answer in step.answers if answer.move == body.move), None)
    if taken is None:
        return _refused(step.board.fen(), ply, [])
    board = step.board.copy(stack=False)
    board.push_uci(taken.move)
    if taken.reply is not None:
        board.push_uci(taken.reply)
    complete = taken.then is None
    passed = [*step.passed, (step.board, step.answers, taken)]
    return MoveRead(
        accepted=True,
        fen=board.fen(),
        ply=ply + (1 if taken.reply is None else 2),
        reply=taken.reply,
        complete=complete,
        hints=[],
        explanation=lesson.explanation if complete else None,
        answer=taken.id,
        comment=taken.comment,
        also_accepted=[
            AlternativeRead(ply=a.ply, move=a.move, san=a.san, comment=a.comment)
            for a in (alternatives(passed) if complete else [])
        ],
    )


@router.post("/{pack_id}/lessons/{lesson_id}/check", response_model=MoveRead)
def check_move(
    pack_id: str,
    lesson_id: str,
    body: MoveCheck,
    request: Request,
    session: Session = Depends(get_session),
) -> MoveRead:
    """Stateless: the client sends the moves played so far, the server walks the lesson."""
    pack, row = _playable(pack_id, lesson_id, request, session)
    if pack.format_version == 1:
        return _check_line(PackLessonDocument.model_validate(row.payload), body)
    return _check_tree(course_lesson(row.payload, pack.format_version), body)
