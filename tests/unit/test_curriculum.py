"""Checkpoint rules that need no database: where review goes, what an attempt draws."""

from __future__ import annotations

import json

import pytest

from spot64.learning import curriculum
from spot64.learning.curriculum import draw, pools, read_path, review_places, units_for_code
from spot64.learning.diagnosis.trust import TRUSTED_CODES
from spot64.lesson_packs.schema import UnitCoursePackDocument, parse_pack, position_key
from tests.unit.test_unit_packs import course, pawn_fen


@pytest.mark.parametrize(
    ("positions", "review", "places"),
    [(5, 2, {1, 3}), (5, 0, set()), (3, 1, {1}), (10, 3, {2, 5, 7}), (4, 3, {1, 2, 3})],
)
def test_review_is_spread_through_an_attempt(positions: int, review: int, places: set[int]) -> None:
    assert review_places(positions, review) == places


def document() -> UnitCoursePackDocument:
    parsed = parse_pack(json.dumps(course()).encode())
    assert isinstance(parsed, UnitCoursePackDocument)
    return parsed


def test_an_attempt_takes_the_first_unseen_positions_of_each_pool() -> None:
    unit = document().units()[1]
    drawn = draw(unit, pools(unit))
    assert [(page.id, review) for page, review in drawn] == [
        ("checkmate-c0", False),
        ("checkmate-r0", True),
        ("checkmate-c1", False),
    ]


def test_seen_pages_and_positions_and_unchecked_pages_are_left_out() -> None:
    unit = document().units()[0]
    every = {page.id for page in unit.checkpoint_positions()}
    assert [p.id for p in pools(unit, usable=every - {"check-c0"}).own] == ["check-c1", "check-c2"]
    assert [p.id for p in pools(unit, seen_pages={"check-c1"}).own] == ["check-c0", "check-c2"]
    seen = {position_key(pawn_fen("c2"))}
    assert [p.id for p in pools(unit, seen_positions=seen).own] == ["check-c0", "check-c1"]


def test_drawing_from_too_small_a_pool_is_refused() -> None:
    unit = document().units()[0]
    unseen = pools(unit, seen_pages={"check-c0"})
    assert not unseen.enough_for(unit)
    with pytest.raises(ValueError, match="too few unseen positions"):
        draw(unit, unseen)


def test_a_trusted_code_leads_to_the_units_teaching_its_concepts() -> None:
    shipped = read_path()[1]
    assert [unit.id for unit in units_for_code(shipped, "threat_processing.missed_capture")] == [
        "hanging-pieces"
    ]
    assert [unit.id for unit in units_for_code(shipped, "board_awareness.hanging_piece")] == [
        "hanging-pieces"
    ]


def test_every_trusted_code_leads_to_a_unit_of_the_shipped_path() -> None:
    shipped = read_path()[1]
    units = {code: [unit.id for unit in units_for_code(shipped, code)] for code in TRUSTED_CODES}
    assert units == {
        "board_awareness.hanging_piece": ["hanging-pieces"],
        "threat_processing.missed_capture": ["hanging-pieces"],
        "threat_processing.missed_direct_threat": ["opponent-threats"],
        "threat_processing.allowed_mate": ["mate-threats"],
        "threat_processing.missed_check": ["forcing-moves"],
        "tactics.fork.knight": ["double-attacks-and-forks"],
    }


def test_a_trusted_code_no_unit_teaches_has_no_unit() -> None:
    # This course teaches check and checkmate only.
    assert units_for_code(document(), "threat_processing.missed_capture") == []


@pytest.mark.parametrize("code", ["tactics.pin", "tactics.overloaded_defender", "unknown.code"])
def test_a_code_that_is_not_trusted_never_leads_to_a_unit(code: str) -> None:
    with pytest.raises(ValueError, match="not a trusted diagnosis code"):
        units_for_code(read_path()[1], code)


def test_a_code_dropped_from_the_trusted_list_stops_leading_to_a_unit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    trusted = curriculum.TRUSTED_CODES - {"threat_processing.missed_capture"}
    monkeypatch.setattr(curriculum, "TRUSTED_CODES", trusted)
    with pytest.raises(ValueError, match="not a trusted diagnosis code"):
        units_for_code(read_path()[1], "threat_processing.missed_capture")
