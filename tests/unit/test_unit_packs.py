"""Format 3 lesson packs: units, page roles, checkpoint pools and unseen positions."""

from __future__ import annotations

import json
from typing import Any

import pytest

from spot64.lesson_packs.schema import (
    CoursePackDocument,
    UnitCoursePackDocument,
    UnitLessonPage,
    parse_pack,
    position_key,
)

# Kings on e1 and e8 and one white pawn on a different square in each position.
PAWN_SQUARES = ["a2", "b2", "c2", "d2", "f2", "g2", "h2", "a3", "b3", "c3", "d3", "f3"]


def pawn_fen(square: str) -> str:
    file, rank = "abcdefgh".index(square[0]), int(square[1])
    rows = ["8"] * 8
    rows[0] = "4k3"
    rows[7] = "4K3"
    rows[8 - rank] = ("" if file == 0 else str(file)) + "P" + ("" if file == 7 else str(7 - file))
    return "/".join(rows) + " w - - 0 1"


def position(page_id: str, square: str, concepts: list[str]) -> dict[str, Any]:
    return {
        "kind": "lesson",
        "role": "checkpoint",
        "id": page_id,
        "title": "Find the move",
        "fen": pawn_fen(square),
        "objective": "White to move.",
        "concepts": concepts,
        "explanation": "The king steps up.",
        "answers": [{"id": "up", "move": "e1e2"}],
    }


def unit(
    unit_id: str,
    concepts: list[str],
    squares: list[str],
    *,
    review: list[str] | None = None,
    review_concepts: list[str] | None = None,
    checkpoint: dict[str, Any] | None = None,
) -> dict[str, Any]:
    pages: list[dict[str, Any]] = [
        {
            "kind": "prose",
            "role": "introduction",
            "id": f"{unit_id}-intro",
            "title": "What it is",
            "blocks": [{"text": "Read this first."}],
        },
        {
            "kind": "lesson",
            "role": "example",
            "id": f"{unit_id}-example",
            "title": "Watch it work",
            "fen": "4k3/8/8/8/8/8/8/R3K3 w - - 0 1",
            "objective": "White to move.",
            "hints": ["The rook."],
            "explanation": "The rook checks.",
            "answers": [{"id": "check", "move": "a1a8"}],
        },
    ]
    pages += [
        position(f"{unit_id}-c{index}", square, concepts) for index, square in enumerate(squares)
    ]
    pages += [
        position(f"{unit_id}-r{index}", square, review_concepts or [])
        for index, square in enumerate(review or [])
    ]
    return {
        "id": unit_id,
        "title": unit_id.title(),
        "concepts": concepts,
        "checkpoint": checkpoint or {"positions": 3, "review": 0, "pass": 2, "attempts": 1},
        "pages": pages,
    }


def course() -> dict[str, Any]:
    return {
        "format": "spot64-lesson-pack",
        "format_version": 3,
        "id": "units",
        "title": "Units",
        "author": "A. Author",
        "version": "1.0",
        "licence": "CC0-1.0",
        "chapters": [
            unit("check", ["check"], ["a2", "b2", "c2"]),
            unit(
                "checkmate",
                ["checkmate"],
                ["d2", "f2"],
                review=["g2"],
                review_concepts=["check"],
                checkpoint={"positions": 3, "review": 1, "pass": 2, "attempts": 1},
            ),
        ],
    }


def raw(value: dict[str, Any]) -> bytes:
    return json.dumps(value).encode()


def refuses(value: dict[str, Any], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        parse_pack(raw(value))


def pages(value: dict[str, Any], chapter: int = 0) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = value["chapters"][chapter]["pages"]
    return found


def test_a_course_with_units_reads_as_format_3() -> None:
    document = parse_pack(raw(course()))
    assert isinstance(document, UnitCoursePackDocument)
    assert isinstance(document, CoursePackDocument)
    first, second = document.units()
    assert first.checkpoint is not None and first.checkpoint.pass_mark == 2
    assert [page.id for page in second.checkpoint_positions()] == [
        "checkmate-c0",
        "checkmate-c1",
        "checkmate-r0",
    ]
    assert [page.role for page in first.pages][:2] == ["introduction", "example"]


def test_a_chapter_without_a_checkpoint_is_an_ordinary_chapter() -> None:
    value = course()
    value["chapters"].append(
        {
            "id": "more",
            "title": "More",
            "pages": [
                {"kind": "prose", "id": "more-text", "title": "More", "blocks": [{"text": "…"}]}
            ],
        }
    )
    document = parse_pack(raw(value))
    assert isinstance(document, UnitCoursePackDocument)
    assert [chapter.id for chapter in document.units()] == ["check", "checkmate"]


def test_format_3_needs_a_unit() -> None:
    value = course()
    for chapter in value["chapters"]:
        del chapter["checkpoint"]
        for page in chapter["pages"]:
            del page["role"]
    refuses(value, "at least one unit")


def test_format_2_has_no_roles_or_checkpoints() -> None:
    value = course()
    value["format_version"] = 2
    refuses(value, "Extra inputs are not permitted")


def test_a_role_outside_a_unit_names_the_chapter() -> None:
    value = course()
    value["chapters"].append(
        {
            "id": "more",
            "title": "More",
            "pages": [
                {
                    "kind": "prose",
                    "role": "introduction",
                    "id": "more-text",
                    "title": "More",
                    "blocks": [{"text": "…"}],
                }
            ],
        }
    )
    refuses(value, "'more-text' has a role.*give chapter 'more' a checkpoint")


@pytest.mark.parametrize(
    ("role", "missing"), [("introduction", "introduction"), ("example", "guided example")]
)
def test_a_unit_without_an_introduction_or_example_is_refused(role: str, missing: str) -> None:
    value = course()
    value["chapters"][0]["pages"] = [p for p in pages(value) if p.get("role") != role]
    refuses(value, f"Unit 'check' has no {missing}")


def test_every_page_of_a_unit_has_a_role() -> None:
    value = course()
    del pages(value)[2]["role"]
    refuses(value, "Every page of unit 'check' needs a role; 'check-c0' has none")


@pytest.mark.parametrize(
    ("kind", "role"), [("prose", "example"), ("prose", "checkpoint"), ("lesson", "introduction")]
)
def test_a_role_fits_its_page_kind(kind: str, role: str) -> None:
    value = course()
    page = next(p for p in pages(value) if p["kind"] == kind)
    page["role"] = role
    refuses(value, "role")


def test_a_unit_names_what_it_teaches() -> None:
    value = course()
    del value["chapters"][0]["concepts"]
    refuses(value, "Unit 'check' must name the concepts it teaches")


@pytest.mark.parametrize(
    ("change", "match"),
    [
        ({"reply": "e8e7", "then": [{"id": "next", "move": "e2e3"}]}, "one move to find"),
        ({"hints": ["Look."]}, "has no hints"),
        ({"concepts": []}, "must name the concepts it tests"),
    ],
)
def test_a_checkpoint_position_is_one_move_to_find_without_hints(
    change: dict[str, Any], match: str
) -> None:
    value = course()
    page = pages(value)[2]
    if "reply" in change:
        page["answers"][0].update(change)
    else:
        page.update(change)
    refuses(value, match)


@pytest.mark.parametrize(
    ("page", "answer", "where"),
    [
        # A checkpoint answer, an example answer, and an opponent's reply.
        (2, {"id": "up", "move": "e1e1"}, r"pages\.2\.lesson\.answers\.0\.move"),
        (1, {"id": "check", "move": "a1a1"}, r"pages\.1\.lesson\.answers\.0\.move"),
        (
            1,
            {
                "id": "check",
                "move": "a1a8",
                "reply": "e8e8",
                "then": [{"id": "on", "move": "a8b8"}],
            },
            r"pages\.1\.lesson\.answers\.0\.reply",
        ),
    ],
)
def test_a_move_that_starts_and_ends_on_one_square_is_refused(
    page: int, answer: dict[str, Any], where: str
) -> None:
    value = course()
    pages(value)[page]["answers"] = [answer]
    move = answer.get("reply", answer["move"])
    refuses(value, rf"{where}\n.*{move} is not a move: it starts and ends on the same square")


@pytest.mark.parametrize(
    ("numbers", "match"),
    [
        ({"positions": 2, "review": 0, "pass": 2, "attempts": 1}, "greater than or equal to 3"),
        ({"positions": 11, "review": 0, "pass": 6, "attempts": 1}, "less than or equal to 10"),
        ({"positions": 3, "review": 3, "pass": 2, "attempts": 1}, "review must be fewer"),
        ({"positions": 4, "review": 0, "pass": 2, "attempts": 1}, "more than half"),
        ({"positions": 3, "review": 0, "pass": 4, "attempts": 1}, "no more than all"),
        ({"positions": 3, "review": 0, "pass": 2, "attempts": 0}, "greater than or equal to 1"),
        ({"positions": 3, "review": 0, "pass": True, "attempts": 1}, "valid integer"),
        ({"positions": 3, "review": 0, "pass_mark": 2, "attempts": 1}, "pass"),
    ],
)
def test_checkpoint_numbers_are_consistent(numbers: dict[str, Any], match: str) -> None:
    value = course()
    value["chapters"][0]["checkpoint"] = numbers
    refuses(value, match)


def test_the_first_unit_has_nothing_to_review() -> None:
    value = course()
    value["chapters"][0]["checkpoint"]["review"] = 1
    refuses(value, "Unit 'check' is the first unit.*review must be 0")


def test_a_pool_too_small_for_its_own_positions_is_refused() -> None:
    value = course()
    value["chapters"][0]["checkpoint"]["attempts"] = 2
    refuses(value, "Unit 'check' has 3 checkpoint positions on its own concepts; 2 attempts .* 6")


def test_a_pool_too_small_for_its_review_is_refused() -> None:
    value = course()
    value["chapters"][1]["pages"] = pages(value, 1)[:-1]
    refuses(value, "Unit 'checkmate' has 0 checkpoint positions reviewing earlier units")


def test_a_position_testing_a_later_unit_is_refused() -> None:
    value = course()
    pages(value)[2]["concepts"] = ["checkmate"]
    refuses(value, "'check-c0' tests 'checkmate', which neither unit 'check' nor an earlier")


def test_a_position_on_both_the_unit_and_an_earlier_one_counts_as_the_units_own() -> None:
    value = course()
    pages(value, 1)[2]["concepts"] = ["checkmate", "check"]
    document = parse_pack(raw(value))
    assert isinstance(document, UnitCoursePackDocument)


def test_two_checkpoint_positions_may_not_be_the_same_position() -> None:
    value = course()
    # Move counters differ, the position does not.
    pages(value, 1)[2]["fen"] = pawn_fen("a2").replace(" 0 1", " 3 9")
    refuses(value, "Checkpoint positions 'check-c0' and 'checkmate-c0' are the same position")


def test_a_checkpoint_position_must_not_be_shown_as_a_diagram() -> None:
    value = course()
    pages(value, 1)[0]["blocks"].append({"fen": pawn_fen("b2")})
    refuses(value, "'check-c1' is also shown on page 'checkmate-intro'")


def test_a_checkpoint_position_must_not_be_on_an_examples_line() -> None:
    value = course()
    # The example's rook check reaches this position after a1a8.
    after = "R3k3/8/8/8/8/8/8/4K3 b - - 1 1"
    pages(value)[2]["fen"] = after
    refuses(value, "'check-c0' is also shown on page 'check-example'")


def test_position_keys_ignore_move_counters_only() -> None:
    assert position_key(pawn_fen("a2")) == position_key(pawn_fen("a2").replace(" 0 1", " 7 40"))
    assert position_key(pawn_fen("a2")) != position_key(pawn_fen("a2").replace(" w ", " b "))


def test_an_installed_checkpoint_page_keeps_its_role() -> None:
    document = parse_pack(raw(course()))
    assert isinstance(document, UnitCoursePackDocument)
    page = document.units()[0].checkpoint_positions()[0]
    payload = page.model_dump(mode="json", exclude_none=True)
    assert UnitLessonPage.model_validate(payload).role == "checkpoint"
