"""Checkpoint rules that need no database: where review goes, what an attempt draws."""

from __future__ import annotations

import json

import pytest

from spot64.learning.curriculum import draw, pools, review_places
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
