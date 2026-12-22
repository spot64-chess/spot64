"""Format 2 checks: every accepted answer is confirmed before a lesson can be trusted."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager
from hashlib import sha256
from pathlib import Path
from shutil import which
from typing import Any, cast
from uuid import UUID

import chess
import pytest
from sqlalchemy import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from spot64.api.models import Player
from spot64.chess.analysis.models import EngineAnalysis
from spot64.lesson_packs.models import LessonPack, PackLesson
from spot64.lesson_packs.schema import CoursePackDocument, parse_pack
from spot64.lesson_packs.service import UNCONFIRMED, fail_interrupted_packs, verify_pack
from spot64.providers.stockfish.adapter import StockfishConfig
from spot64.providers.stockfish.pool import EnginePoolManager

EXAMPLE = Path(__file__).parents[2] / "docs/course-pack-example.json"

START = chess.STARTING_FEN
AFTER_E4_E5 = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
AFTER_D4_D5 = "rnbqkbnr/ppp1pppp/8/3p4/3P4/8/PPP1PPPP/RNBQKBNR w KQkq - 0 2"
# The engine's sound moves in each position the tests reach.
SOUND = {
    START: ["e2e4", "d2d4"],
    AFTER_E4_E5: ["g1f3", "b1c3"],
    AFTER_D4_D5: ["c2c4"],
}


def answers(second: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    return [
        {
            "id": "e4",
            "move": "e2e4",
            "reply": "e7e5",
            "then": [{"id": "nf3", "move": "g1f3"}, {"id": "nc3", "move": "b1c3"}],
        },
        *(second if second is not None else [{"id": "d4", "move": "d2d4"}]),
    ]


def page(lesson_id: str, tree: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "kind": "lesson",
        "id": lesson_id,
        "title": lesson_id,
        "fen": START,
        "objective": "Open the game.",
        "explanation": "Central moves.",
        "answers": tree,
    }


def course(*lessons: dict[str, Any]) -> bytes:
    return json.dumps(
        {
            "format": "spot64-lesson-pack",
            "format_version": 2,
            "id": "course",
            "title": "Course",
            "author": "Author",
            "licence": "CC0-1.0",
            "version": "1.0",
            "chapters": [{"id": "one", "title": "One", "pages": list(lessons)}],
        }
    ).encode()


class ScriptedAdapter:
    """Each position's sound moves, plus one clearly worse move to end MultiPV widening."""

    def __init__(self) -> None:
        self.calls: dict[str, int] = {}
        self.cancel_on_call: int | None = None

    async def analyze_position(
        self,
        fen: str,
        nodes: int | None = None,
        depth: int | None = None,
        time_ms: int | None = None,
        multipv: int = 1,
    ) -> EngineAnalysis:
        await asyncio.sleep(0)
        self.calls[fen] = self.calls.get(fen, 0) + 1
        if self.cancel_on_call == sum(self.calls.values()):
            raise asyncio.CancelledError
        sound = SOUND[fen]
        worse = next(m.uci() for m in chess.Board(fen).legal_moves if m.uci() not in sound)
        return EngineAnalysis(
            config={"nodes": nodes, "multipv": multipv},
            raw_result=[
                *({"pv": [move], "score_cp": 40} for move in sound),
                {"pv": [worse], "score_cp": -900},
            ],
        )


class Pool:
    def __init__(self, adapter: ScriptedAdapter) -> None:
        self.adapter = adapter

    @asynccontextmanager
    async def acquire(self) -> AsyncGenerator[ScriptedAdapter, None]:
        yield self.adapter


def manager_for(adapter: ScriptedAdapter) -> EnginePoolManager:
    class Manager:
        batch_pool = Pool(adapter)

    return cast(EnginePoolManager, Manager())


@pytest.fixture
def pack_engine() -> Generator[Engine, None, None]:
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    SQLModel.metadata.create_all(
        engine, tables=[Player.__table__, LessonPack.__table__, PackLesson.__table__]
    )
    try:
        yield engine
    finally:
        engine.dispose()


def install(engine: Engine, raw: bytes) -> UUID:
    document = parse_pack(raw)
    assert isinstance(document, CoursePackDocument)
    with Session(engine) as session:
        session.add(Player(id="owner"))
        pack = LessonPack(
            player_id="owner",
            pack_id=document.id,
            title=document.title,
            author=document.author,
            licence=document.licence,
            version=document.version,
            sha256=sha256(raw).hexdigest(),
            format_version=2,
            original=raw,
        )
        session.add(pack)
        session.flush()
        for position, (chapter, lesson) in enumerate(document.lessons()):
            session.add(
                PackLesson(
                    pack_id=pack.id,
                    lesson_id=lesson.id,
                    position=position,
                    chapter_id=chapter.id,
                    title=lesson.title,
                    payload=lesson.model_dump(mode="json", exclude_none=True),
                )
            )
        session.commit()
        return pack.id


def lessons(engine: Engine, pack_id: UUID) -> dict[str, PackLesson]:
    with Session(engine) as session:
        rows = session.exec(select(PackLesson).where(PackLesson.pack_id == pack_id)).all()
        return {row.lesson_id: row for row in rows}


def pack_state(engine: Engine, pack_id: UUID) -> str:
    with Session(engine) as session:
        pack = session.get(LessonPack, pack_id)
        assert pack is not None
        return pack.state


def results(row: PackLesson) -> list[tuple[str, str, int | None]]:
    assert row.answers is not None
    return [(a["id"], a["state"], a["failing_ply"]) for a in row.answers]


@pytest.mark.asyncio
async def test_every_answer_is_confirmed_and_each_position_is_analysed_once(
    pack_engine: Engine,
) -> None:
    adapter = ScriptedAdapter()
    pack_id = install(pack_engine, course(page("first", answers()), page("again", answers())))
    await verify_pack(pack_engine, pack_id, manager_for(adapter))
    assert pack_state(pack_engine, pack_id) == "verified"
    rows = lessons(pack_engine, pack_id)
    for row in rows.values():
        assert row.state == "verified"
        assert results(row) == [
            ("e4", "verified", None),
            ("nf3", "verified", None),
            ("nc3", "verified", None),
            ("d4", "verified", None),
        ]
    # Two decision points, shared by both lessons: each is searched once.
    assert set(adapter.calls) == {START, AFTER_E4_E5}
    assert all(count <= 3 for count in adapter.calls.values())
    # Only a pending pack is checked: a verified one is not searched again.
    first = dict(adapter.calls)
    await verify_pack(pack_engine, pack_id, manager_for(adapter))
    assert adapter.calls == first


class LeavingAdapter(ScriptedAdapter):
    """After the first search the pack leaves the checking state, as an uninstall or retry does."""

    def __init__(self, engine: Engine, pack_id: UUID) -> None:
        super().__init__()
        self.engine = engine
        self.pack_id = pack_id

    async def analyze_position(
        self,
        fen: str,
        nodes: int | None = None,
        depth: int | None = None,
        time_ms: int | None = None,
        multipv: int = 1,
    ) -> EngineAnalysis:
        analysis = await super().analyze_position(fen, nodes, depth, time_ms, multipv)
        with Session(self.engine) as session:
            pack = session.get(LessonPack, self.pack_id)
            assert pack is not None
            pack.state = "failed"
            pack.reason = "Left by the test"
            session.commit()
        return analysis


@pytest.mark.asyncio
async def test_a_check_that_stops_mid_lesson_stores_nothing_and_searches_no_further(
    pack_engine: Engine,
) -> None:
    pack_id = install(pack_engine, course(page("first", answers()), page("second", answers())))
    adapter = LeavingAdapter(pack_engine, pack_id)
    await verify_pack(pack_engine, pack_id, manager_for(adapter))
    # The first lesson's second decision point is never searched.
    assert set(adapter.calls) == {START}
    assert pack_state(pack_engine, pack_id) == "failed"
    for row in lessons(pack_engine, pack_id).values():
        assert (row.state, row.answers) == ("pending", None)


@pytest.mark.asyncio
async def test_an_illegal_move_hidden_deep_in_another_answer_rejects_the_lesson(
    pack_engine: Engine,
) -> None:
    hidden = [
        {"id": "d4", "move": "d2d4", "reply": "d7d5", "then": [{"id": "ke3", "move": "e1e3"}]}
    ]
    pack_id = install(pack_engine, course(page("hidden", answers(hidden))))
    await verify_pack(pack_engine, pack_id, manager_for(ScriptedAdapter()))
    row = lessons(pack_engine, pack_id)["hidden"]
    assert (row.state, row.failing_ply) == ("rejected", 3)
    assert row.reason == "This move is illegal in the lesson position"
    assert results(row) == [
        ("e4", "verified", None),
        ("nf3", "verified", None),
        ("nc3", "verified", None),
        ("d4", "verified", None),
        ("ke3", "rejected", 3),
    ]


@pytest.mark.asyncio
async def test_an_explanation_may_mean_any_position_along_the_accepted_lines(
    pack_engine: Engine,
) -> None:
    # Nf3 is legal, and its target stands on e5, only after the first answer and its reply.
    supported = page("supported", answers()) | {
        "explanation": "Nf3 attacks the pawn on e5. White's pawn on d4 takes the centre at once."
    }
    # No accepted line puts a pawn on d5.
    unsupported = page("unsupported", answers()) | {"explanation": "Nf3 meets the pawn on d5."}
    pack_id = install(pack_engine, course(supported, unsupported))
    await verify_pack(pack_engine, pack_id, manager_for(ScriptedAdapter()))
    rows = lessons(pack_engine, pack_id)
    assert rows["supported"].state == "verified"
    row = rows["unsupported"]
    reason = "The explanation puts a pawn on d5, but no position it describes has one there"
    # The page fails, not one of its answers: none is checked, so none is named.
    assert (row.state, row.failing_ply, row.reason) == ("rejected", None, reason)
    assert row.answers == []


@pytest.mark.asyncio
async def test_an_accepted_answer_the_engine_does_not_confirm_rejects_the_lesson(
    pack_engine: Engine,
) -> None:
    tree = answers()
    tree[0]["then"][1] = {"id": "bc4", "move": "f1c4"}
    pack_id = install(pack_engine, course(page("unsound", tree)))
    await verify_pack(pack_engine, pack_id, manager_for(ScriptedAdapter()))
    row = lessons(pack_engine, pack_id)["unsound"]
    assert (row.state, row.failing_ply, row.reason) == ("rejected", 3, UNCONFIRMED)
    assert ("bc4", "rejected", 3) in results(row)


@pytest.mark.asyncio
async def test_an_illegal_reply_rejects_the_answer_at_the_reply(pack_engine: Engine) -> None:
    bad_reply = [
        {"id": "d4", "move": "d2d4", "reply": "d7d3", "then": [{"id": "c4", "move": "c2c4"}]}
    ]
    pack_id = install(pack_engine, course(page("reply", answers(bad_reply))))
    await verify_pack(pack_engine, pack_id, manager_for(ScriptedAdapter()))
    row = lessons(pack_engine, pack_id)["reply"]
    assert (row.state, row.failing_ply) == ("rejected", 2)
    assert row.reason == "The opponent's reply is illegal"
    assert results(row)[-2:] == [("d4", "rejected", 2), ("c4", "rejected", 2)]
    assert row.answers is not None
    assert row.answers[-1]["reason"] == "Follows the rejected answer 'd4'"


@pytest.mark.asyncio
async def test_an_interrupted_check_never_leaves_a_lesson_verified(pack_engine: Engine) -> None:
    # The main line's two positions are searched, then the check stops before the alternative.
    alternative = [
        {"id": "d4", "move": "d2d4", "reply": "d7d5", "then": [{"id": "c4", "move": "c2c4"}]}
    ]
    adapter = ScriptedAdapter()
    pack_id = install(pack_engine, course(page("interrupted", answers(alternative))))
    adapter.cancel_on_call = 3
    with pytest.raises(asyncio.CancelledError):
        await verify_pack(pack_engine, pack_id, manager_for(adapter))
    assert AFTER_D4_D5 in adapter.calls
    row = lessons(pack_engine, pack_id)["interrupted"]
    assert (row.state, row.answers) == ("pending", None)
    assert pack_state(pack_engine, pack_id) == "failed"


@pytest.mark.asyncio
async def test_documented_course_with_real_stockfish(pack_engine: Engine) -> None:
    config = StockfishConfig()
    if which(config.binary_path) is None:
        pytest.skip("Stockfish binary is required for the real course fixture")
    pack_id = install(pack_engine, EXAMPLE.read_bytes())
    manager = EnginePoolManager(config, interactive_concurrency=1, batch_concurrency=1)
    try:
        await verify_pack(pack_engine, pack_id, manager)
    finally:
        await manager.close()
    assert pack_state(pack_engine, pack_id) == "verified"
    rows = lessons(pack_engine, pack_id)
    assert {lesson_id: row.state for lesson_id, row in rows.items()} == {
        "two-queen-mates": "verified",
        "rejected-stalemate": "rejected",
        "king-and-rook": "verified",
    }
    assert results(rows["rejected-stalemate"]) == [
        ("qg7", "verified", None),
        ("qe6", "rejected", 1),
    ]
    assert [state for _, state, _ in results(rows["king-and-rook"])] == ["verified"] * 4


@pytest.mark.asyncio
async def test_a_restart_clears_every_answer_result(pack_engine: Engine) -> None:
    pack_id = install(pack_engine, course(page("checked", answers())))
    await verify_pack(pack_engine, pack_id, manager_for(ScriptedAdapter()))
    with Session(pack_engine) as session:
        pack = session.get(LessonPack, pack_id)
        assert pack is not None
        pack.state = "verifying"
        session.add(pack)
        session.commit()
    fail_interrupted_packs(pack_engine)
    row = lessons(pack_engine, pack_id)["checked"]
    assert (row.state, row.answers, row.failing_ply) == ("pending", None, None)
    assert pack_state(pack_engine, pack_id) == "failed"
