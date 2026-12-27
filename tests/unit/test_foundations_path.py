"""The shipped foundations path: complete units, the agreed checkpoint numbers, an open licence."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from shutil import which

import pytest
from sqlalchemy import Engine, delete
from sqlmodel import Session, col

from spot64.lesson_packs.course import licence_for
from spot64.lesson_packs.explanation_check import explanation_problem
from spot64.lesson_packs.models import PackLesson
from spot64.lesson_packs.schema import UnitCoursePackDocument, lesson_positions, parse_pack
from spot64.lesson_packs.service import verify_pack
from spot64.providers.stockfish.adapter import StockfishConfig
from spot64.providers.stockfish.pool import EnginePoolManager
from tests.unit.test_checkpoint_checks import install
from tests.unit.test_course_pack_checks import lessons, pack_engine, pack_state

__all__ = ["pack_engine"]

PATH_FILE = Path(__file__).parents[2] / "src/spot64/learning/foundations-path.json"


def path() -> UnitCoursePackDocument:
    document = parse_pack(PATH_FILE.read_bytes())
    assert isinstance(document, UnitCoursePackDocument)
    return document


def test_the_path_is_a_format_3_pack_with_the_paths_id() -> None:
    document = path()
    assert document.id == "spot64-foundations"
    assert document.author == "Spot64 contributors"
    assert document.chapters == document.units()
    assert [unit.id for unit in document.units()] == [
        "attack-and-defence",
        "piece-value-and-exchanges",
        "hanging-pieces",
        "check-and-checkmate",
        "opponent-threats",
        "mate-threats",
        "forcing-moves",
        "double-attacks-and-forks",
    ]


def test_every_unit_has_its_parts_and_the_agreed_checkpoint() -> None:
    for index, unit in enumerate(path().units()):
        roles = [page.role for page in unit.pages]
        assert roles.count("introduction") >= 1 and roles.count("example") >= 1, unit.id
        numbers = unit.checkpoint
        assert numbers is not None
        review = 0 if index == 0 else 2
        assert (numbers.positions, numbers.review, numbers.pass_mark, numbers.attempts) == (
            5,
            review,
            4,
            3,
        ), unit.id
        positions = unit.checkpoint_positions()
        own = [page for page in positions if set(unit.concepts) & set(page.concepts)]
        # Three attempts of (5 - review) own and review positions each.
        assert (len(own), len(positions) - len(own)) == (15 - 3 * review, 3 * review), unit.id


def test_every_page_is_cc0_and_credits_spot64_contributors() -> None:
    document = path()
    for chapter in document.chapters:
        for page in chapter.pages:
            licence = licence_for(document, chapter, page)
            assert (licence.licence, licence.attribution) == (
                "CC0-1.0",
                "Spot64 contributors",
            ), page.id


def test_every_explanation_holds_on_its_board() -> None:
    # The pack check's engine-free part, so it runs where Stockfish is missing too.
    pages = [page for _, page in path().lessons()]
    problems = {
        page.id: problem
        for page in pages
        if (problem := explanation_problem(lesson_positions(page), page.explanation))
    }
    assert Counter(page.role for page in pages) == {"checkpoint": 120, "example": 8}
    assert problems == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("chapter_id", [chapter.id for chapter in path().chapters])
async def test_every_page_passes_the_check_with_real_stockfish(
    pack_engine: Engine, chapter_id: str
) -> None:
    config = StockfishConfig()
    if which(config.binary_path) is None:
        pytest.skip("Stockfish is required to check the shipped path")
    pack_id = install(pack_engine, json.loads(PATH_FILE.read_text(encoding="utf-8")))
    expected = {page.id for chapter, page in path().lessons() if chapter.id == chapter_id}
    # Parse and install the intact pack so review pages keep their earlier units.
    # Give each worker only this chapter's rows to verify, without changing their payloads.
    with Session(pack_engine) as session:
        session.execute(
            delete(PackLesson).where(
                col(PackLesson.pack_id) == pack_id, col(PackLesson.chapter_id) != chapter_id
            )
        )
        session.commit()
    manager = EnginePoolManager(config, interactive_concurrency=1, batch_concurrency=1)
    try:
        await verify_pack(pack_engine, pack_id, manager)
    finally:
        await manager.close()
    assert pack_state(pack_engine, pack_id) == "verified"
    rows = lessons(pack_engine, pack_id)
    assert rows.keys() == expected
    rejected = {key: row.reason for key, row in rows.items() if row.state != "verified"}
    assert rejected == {}
