"""Format 3 checks: a checkpoint position must accept every move the engine rates as good."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from hashlib import sha256
from typing import Any, cast
from uuid import UUID

import chess
import pytest
from sqlalchemy import Engine
from sqlmodel import Session

from spot64.api.models import Player
from spot64.chess.analysis.models import EngineAnalysis
from spot64.learning.exercises.sound_moves import sound_set_status
from spot64.lesson_packs.models import LessonPack, PackLesson
from spot64.lesson_packs.schema import UnitCoursePackDocument, parse_pack
from spot64.lesson_packs.service import (
    TOO_MANY_GOOD_MOVES,
    UNCONFIRMED,
    UNSCORED_LINES,
    verify_pack,
)
from spot64.providers.stockfish.pool import EnginePoolManager
from tests.unit.test_course_pack_checks import lessons, pack_engine, pack_state
from tests.unit.test_unit_packs import course, pawn_fen

__all__ = ["pack_engine"]

EXAMPLE = "4k3/8/8/8/8/8/8/R3K3 w - - 0 1"
ROOK = "4k3/8/8/8/8/8/8/4K2R w - - 0 1"


class LinesAdapter:
    """Scripted MultiPV lines per position: (move, centipawns), best first."""

    def __init__(self, lines: dict[str, list[tuple[str, int]]]) -> None:
        self.lines = lines

    async def analyze_position(self, fen: str, **kwargs: Any) -> EngineAnalysis:
        await asyncio.sleep(0)
        default = [("e1e2", 50)]
        scripted = self.lines.get(fen, default)
        board = chess.Board(fen)
        listed = {move for move, _ in scripted}
        worse = [(m.uci(), -900) for m in board.legal_moves if m.uci() not in listed]
        every = [*scripted, *worse]
        return EngineAnalysis(
            config=kwargs,
            raw_result=[{"pv": [move], "score_cp": cp} for move, cp in every[: kwargs["multipv"]]],
        )


def manager(lines: dict[str, list[tuple[str, int]]]) -> EnginePoolManager:
    adapter = LinesAdapter({EXAMPLE: [("a1a8", 50)], **lines})

    class Pool:
        @asynccontextmanager
        async def acquire(self) -> AsyncGenerator[LinesAdapter, None]:
            yield adapter

    class Manager:
        batch_pool = Pool()

    return cast(EnginePoolManager, Manager())


def install(engine: Engine, value: dict[str, Any], *, kept: bool = False) -> UUID:
    raw = json.dumps(value).encode()
    document = parse_pack(raw, kept=kept)
    assert isinstance(document, UnitCoursePackDocument)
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
            format_version=3,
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


async def check(
    engine: Engine, lines: dict[str, list[tuple[str, int]]], value: dict[str, Any] | None = None
) -> dict[str, PackLesson]:
    pack_id = install(engine, course() if value is None else value)
    await verify_pack(engine, pack_id, manager(lines))
    assert pack_state(engine, pack_id) == "verified"
    return lessons(engine, pack_id)


@pytest.mark.asyncio
async def test_a_position_accepting_every_good_move_is_verified(pack_engine: Engine) -> None:
    # Every other move is far worse: Ke2 is the only good move, and the only answer.
    rows = await check(pack_engine, {pawn_fen("a2"): [("e1e2", 50), ("e1d2", -300)]})
    assert {row.lesson_id: (row.state, row.reason) for row in rows.values()} == {
        lesson_id: ("verified", None) for lesson_id in rows
    }


@pytest.mark.asyncio
async def test_an_explanation_no_position_supports_rejects_the_position_unsearched(
    pack_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []
    search = LinesAdapter.analyze_position

    async def recorded(self: LinesAdapter, fen: str, **kwargs: Any) -> EngineAnalysis:
        asked.append(fen)
        return await search(self, fen, **kwargs)

    monkeypatch.setattr(LinesAdapter, "analyze_position", recorded)
    value = course()
    # Ke2 is the answer, but it is not mate.
    value["chapters"][0]["pages"][2]["explanation"] = "Ke2# ends the game."
    rows = await check(pack_engine, {}, value)
    row = rows["check-c0"]
    reason = (
        "The explanation names Ke2#, but that move is not legal, or does not give that check "
        "or mate, in any position it describes"
    )
    assert (row.state, row.reason) == ("rejected", reason)
    assert (row.failing_ply, row.answers) == (None, [])
    assert pawn_fen("a2") not in asked
    assert rows["check-c1"].state == "verified" and pawn_fen("b2") in asked


@pytest.mark.asyncio
async def test_an_example_page_explanation_is_checked_too(pack_engine: Engine) -> None:
    value = course()
    example = value["chapters"][0]["pages"][1]
    assert example["role"] == "example"
    example["explanation"] = "Ra8# ends the game."
    row = (await check(pack_engine, {}, value))[example["id"]]
    assert row.state == "rejected"
    assert row.reason is not None and "names Ra8#" in row.reason


@pytest.mark.asyncio
async def test_a_kept_answer_no_board_can_read_rejects_only_its_lesson(
    pack_engine: Engine,
) -> None:
    # A pack added before such a move was refused when added (#547), checked again.
    value = course()
    value["chapters"][0]["pages"][2]["answers"] = [{"id": "up", "move": "e1e1"}]
    pack_id = install(pack_engine, value, kept=True)
    await verify_pack(pack_engine, pack_id, manager({}))
    assert pack_state(pack_engine, pack_id) == "verified"
    rows = lessons(pack_engine, pack_id)
    reason = "This move is illegal in the lesson position"
    assert (rows["check-c0"].state, rows["check-c0"].reason) == ("rejected", reason)
    assert {row.state for lesson_id, row in rows.items() if lesson_id != "check-c0"} == {"verified"}


CASTLE = "4k3/8/8/8/8/8/8/4K2R w K - 0 1"


@pytest.mark.parametrize(
    ("move", "state", "reason"),
    [
        ("e1g1", "verified", None),
        # A player castles as e1g1, so an answer written king onto rook could never match.
        ("e1h1", "rejected", "Write this move as e1g1"),
    ],
)
@pytest.mark.asyncio
async def test_a_castling_answer_is_written_as_the_kings_move(
    pack_engine: Engine, move: str, state: str, reason: str | None
) -> None:
    value = course()
    page = value["chapters"][0]["pages"][2]
    page["fen"], page["answers"] = CASTLE, [{"id": "castle", "move": move}]
    rows = await check(pack_engine, {CASTLE: [("e1g1", 50)]}, value)
    assert (rows["check-c0"].state, rows["check-c0"].reason) == (state, reason)


@pytest.mark.asyncio
async def test_a_reply_may_castle_king_onto_rook(pack_engine: Engine) -> None:
    # Spot64 plays the reply itself, so e8h8 castles as e8g8 does.
    start = "4k2r/8/8/8/8/8/8/R3K3 w k - 0 1"
    castled = chess.Board(start)
    castled.push_uci("a1a2")
    castled.push_uci("e8g8")
    value = course()
    value["chapters"][0]["pages"][1].update(
        fen=start,
        answers=[
            {"id": "up", "move": "a1a2", "reply": "e8h8", "then": [{"id": "on", "move": "a2a3"}]}
        ],
    )
    rows = await check(pack_engine, {start: [("a1a2", 50)], castled.fen(): [("a2a3", 50)]}, value)
    assert (rows["check-example"].state, rows["check-example"].reason) == ("verified", None)


@pytest.mark.asyncio
async def test_a_good_move_the_position_does_not_accept_rejects_it(pack_engine: Engine) -> None:
    rows = await check(pack_engine, {pawn_fen("a2"): [("e1e2", 50), ("e1d2", 45)]})
    row = rows["check-c0"]
    assert row.state == "rejected"
    assert row.failing_ply == 1
    assert row.reason == (
        "The engine also rates Kd2 as good; a checkpoint must accept every good move"
    )
    # The accepted answer itself is confirmed; the position is unusable as a test.
    assert row.answers == [{"id": "up", "state": "verified", "failing_ply": None, "reason": None}]
    assert rows["check-c1"].state == "verified"


@pytest.mark.asyncio
async def test_more_good_moves_than_the_search_lists_rejects_the_position(
    pack_engine: Engine,
) -> None:
    value = course()
    value["chapters"][0]["pages"][2]["fen"] = ROOK
    moves = [m.uci() for m in chess.Board(ROOK).legal_moves]
    assert len(moves) > 8
    rows = await check(
        pack_engine, {ROOK: [("e1e2", 50), *((m, 50) for m in moves if m != "e1e2")]}, value
    )
    row = rows["check-c0"]
    assert row.state == "rejected"
    assert row.reason == TOO_MANY_GOOD_MOVES


@pytest.mark.asyncio
async def test_a_listed_answer_the_engine_does_not_confirm_still_names_the_answer(
    pack_engine: Engine,
) -> None:
    rows = await check(pack_engine, {pawn_fen("a2"): [("e1d2", 50)]})
    row = rows["check-c0"]
    assert row.state == "rejected"
    assert row.reason == UNCONFIRMED
    assert row.answers == [
        {"id": "up", "state": "rejected", "failing_ply": 1, "reason": UNCONFIRMED}
    ]


@pytest.mark.asyncio
async def test_an_example_need_not_accept_every_good_move(pack_engine: Engine) -> None:
    rows = await check(pack_engine, {EXAMPLE: [("a1a8", 50), ("a1a7", 50)]})
    assert rows["check-example"].state == "verified"


def analysis(lines: Sequence[tuple[str, int | None]]) -> EngineAnalysis:
    return EngineAnalysis(
        config={},
        raw_result=[
            {"pv": [move], **({} if cp is None else {"score_cp": cp})} for move, cp in lines
        ],
    )


def test_the_sound_set_is_complete_when_the_search_ends_outside_the_tolerance() -> None:
    board = chess.Board(ROOK)
    lines = [("e1e2", 50), ("e1d2", 40), ("h1h2", -300)]
    assert sound_set_status(board, analysis(lines)) == "complete"
    assert sound_set_status(board, analysis(lines[:2])) == "too_many"


def test_the_sound_set_is_complete_when_every_legal_move_was_searched() -> None:
    board = chess.Board(pawn_fen("a2"))
    every = [(move.uci(), 50) for move in board.legal_moves]
    assert sound_set_status(board, analysis(every)) == "complete"
    assert sound_set_status(board, analysis(every[:-1])) == "too_many"


def test_an_unscored_line_leaves_the_sound_set_unknown() -> None:
    board = chess.Board(ROOK)
    unscored = [("e1e2", 50), ("e1d2", None), ("h1h2", -300)]
    assert sound_set_status(board, analysis(unscored)) == "unscored"
    assert sound_set_status(board, analysis([])) == "unscored"


@pytest.mark.asyncio
async def test_a_position_with_an_unscored_line_says_so(pack_engine: Engine) -> None:
    class Unscored(LinesAdapter):
        async def analyze_position(self, fen: str, **kwargs: Any) -> EngineAnalysis:
            analysis = await super().analyze_position(fen, **kwargs)
            if fen == pawn_fen("a2") and len(analysis.raw_result) > 1:
                analysis.raw_result[1].pop("score_cp")
            return analysis

    pack_id = install(pack_engine, course())
    adapter = Unscored({EXAMPLE: [("a1a8", 50)], pawn_fen("a2"): [("e1e2", 50), ("e1d2", 45)]})

    class Pool:
        @asynccontextmanager
        async def acquire(self) -> AsyncGenerator[LinesAdapter, None]:
            yield adapter

    class Manager:
        batch_pool = Pool()

    await verify_pack(pack_engine, pack_id, cast(EnginePoolManager, Manager()))
    assert lessons(pack_engine, pack_id)["check-c0"].reason == UNSCORED_LINES
