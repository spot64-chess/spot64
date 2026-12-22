"""Format 2 lesson packs: courses read, version dispatch, limits, concepts and licences."""

from __future__ import annotations

import copy
import json
import re
from typing import Any

import chess
import pytest

from spot64.learning.concept_graph import (
    GRAPH_PATH,
    ConceptGraph,
    load_concept_graph,
    parse_concept_graph,
)
from spot64.lesson_packs.schema import (
    MAX_DECISIONS,
    MAX_PAGES,
    SCHEMA_PATH,
    CoursePackDocument,
    DiagramBlock,
    LessonPackDocument,
    LessonPage,
    ProsePage,
    TextBlock,
    lesson_pack_schema,
    parse_pack,
)

AFTER_E4_E5 = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"


def lesson(lesson_id: str = "open-the-game", **changes: Any) -> dict[str, Any]:
    value: dict[str, Any] = {
        "kind": "lesson",
        "id": lesson_id,
        "title": "Open the game",
        "fen": chess.STARTING_FEN,
        "objective": "Take the centre.",
        "concepts": ["centre_control"],
        "prerequisites": ["development"],
        "answers": [
            {
                "id": "e4",
                "move": "e2e4",
                "reply": "e7e5",
                "then": [{"id": "nf3", "move": "g1f3"}, {"id": "nc3", "move": "b1c3"}],
            },
            {"id": "d4", "move": "d2d4", "comment": "Also good."},
        ],
        "hints": ["A central pawn."],
        "explanation": "Central pawns free the pieces.",
    }
    value.update(changes)
    return value


def course() -> dict[str, Any]:
    return {
        "format": "spot64-lesson-pack",
        "format_version": 2,
        "id": "first-course",
        "title": "First course",
        "author": "A. Author",
        "version": "1.0",
        "licence": "CC-BY-4.0",
        "attribution": "A. Author, 2026",
        "chapters": [
            {
                "id": "basics",
                "title": "The centre",
                "concepts": ["centre_control"],
                "pages": [
                    {
                        "kind": "prose",
                        "id": "intro",
                        "title": "Why the centre",
                        "licence": "CC0-1.0",
                        "blocks": [
                            {"text": "Pieces in the centre reach more squares.\nSo do pawns."},
                            {"fen": AFTER_E4_E5, "caption": "Both sides took a share."},
                        ],
                    },
                    lesson(),
                ],
            }
        ],
    }


def raw(value: dict[str, Any]) -> bytes:
    return json.dumps(value).encode()


def refuses(value: dict[str, Any], match: str, graph: ConceptGraph | None = None) -> None:
    with pytest.raises(ValueError, match=match):
        parse_pack(raw(value), graph)


def first_lesson(value: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = value["chapters"][0]["pages"][1]
    return found


def test_a_course_reads_as_format_2_with_pages_in_file_order() -> None:
    document = parse_pack(raw(course()))
    assert isinstance(document, CoursePackDocument)
    (chapter,) = document.chapters
    prose, page = chapter.pages
    assert isinstance(prose, ProsePage) and isinstance(page, LessonPage)
    assert [type(block) for block in prose.blocks] == [TextBlock, DiagramBlock]
    assert [answer.id for answer in page.answers] == ["e4", "d4"]
    assert page.answers[0].then is not None
    assert [answer.move for answer in page.answers[0].then] == ["g1f3", "b1c3"]
    assert [lesson.id for _, lesson in document.lessons()] == ["open-the-game"]


def test_format_1_still_reads_as_format_1() -> None:
    value = {
        "format": "spot64-lesson-pack",
        "format_version": 1,
        "id": "old-pack",
        "title": "Old pack",
        "author": "Author",
        "licence": "Any free text",
        "version": "1.0",
        "lessons": [
            {
                "id": "mate",
                "title": "Mate",
                "fen": "7k/5Q2/6K1/8/8/8/8/8 w - - 0 1",
                "solution": ["f7g7"],
                "objective": "Mate.",
                "hints": [],
                "explanation": "Mate.",
                "themes": ["mate"],
            }
        ],
    }
    assert isinstance(parse_pack(raw(value)), LessonPackDocument)


@pytest.mark.parametrize(
    ("version", "match"),
    [
        (4, "format version 4, which this version of Spot64 cannot read"),
        (0, "format version 0, which this version of Spot64 cannot read"),
        ("2", "format_version must be an integer"),
        (2.0, "format_version must be an integer"),
        (True, "format_version must be an integer"),
    ],
)
def test_unknown_or_coerced_versions_refuse_the_file(version: object, match: str) -> None:
    value = course()
    value["format_version"] = version
    refuses(value, match)


def test_a_missing_version_refuses_the_file() -> None:
    value = course()
    del value["format_version"]
    refuses(value, "format_version must be an integer")


def test_a_signature_field_is_refused_so_no_pack_can_present_as_signed() -> None:
    value = course()
    value["signature"] = {"key": "ab12", "value": "c0ffee"}
    refuses(value, "signature")


@pytest.mark.parametrize("where", ["pack", "chapter", "page", "answer"])
def test_null_is_never_read_as_an_omitted_field(where: str) -> None:
    value = course()
    target = {
        "pack": value,
        "chapter": value["chapters"][0],
        "page": first_lesson(value),
        "answer": first_lesson(value)["answers"][1],
    }[where]
    target["source"] = None
    refuses(value, "Omit 'source' instead of writing null")


# --- Answers ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "answer",
    [
        {"id": "e4", "move": "e2e4", "reply": "e7e5"},
        {"id": "e4", "move": "e2e4", "then": [{"id": "nf3", "move": "g1f3"}]},
    ],
)
def test_every_line_ends_on_a_learner_move(answer: dict[str, Any]) -> None:
    value = course()
    first_lesson(value)["answers"] = [answer]
    refuses(value, "every line ends on a learner move")


def chain(learner_moves: int) -> list[dict[str, Any]]:
    """A line of the given number of learner moves: knights out and back."""
    moves = [("g1f3", "g8f6"), ("f3g1", "f6g8")] * 3
    answer: dict[str, Any] = {"id": f"move-{learner_moves}", "move": moves[learner_moves - 1][0]}
    for index in range(learner_moves - 1, 0, -1):
        move, reply = moves[index - 1]
        answer = {"id": f"move-{index}", "move": move, "reply": reply, "then": [answer]}
    return [answer]


def test_a_line_may_have_five_moves_to_find_and_no_more() -> None:
    value = course()
    first_lesson(value)["answers"] = chain(5)
    assert isinstance(parse_pack(raw(value)), CoursePackDocument)
    first_lesson(value)["answers"] = chain(6)
    refuses(value, "at most 9 plies")


def test_answers_nested_hundreds_deep_are_refused_by_the_line_limit() -> None:
    answer: dict[str, Any] = {"id": "last", "move": "g1f3"}
    for depth in range(300):
        answer = {"id": f"a{depth}", "move": "g1f3", "reply": "g8f6", "then": [answer]}
    value = course()
    first_lesson(value)["answers"] = [answer]
    refuses(value, "at most 9 plies")


def test_the_halfmove_clock_counts_the_longest_line() -> None:
    value = course()
    page = first_lesson(value)
    page["answers"] = chain(5)
    page["fen"] = chess.STARTING_FEN.replace(" 0 1", " 91 50")
    refuses(value, "halfmove clock plus solution length must be below 100")
    page["answers"] = chain(1)
    assert isinstance(parse_pack(raw(value)), CoursePackDocument)


def test_a_decision_point_accepts_at_most_four_answers() -> None:
    value = course()
    first_lesson(value)["answers"] = [
        {"id": f"pawn-{file}", "move": f"{file}2{file}3"} for file in "abcde"
    ]
    refuses(value, "at most 4 items")


def test_answer_ids_are_unique_within_a_lesson() -> None:
    value = course()
    first_lesson(value)["answers"][1]["id"] = "nf3"
    refuses(value, "Repeated answer id in lesson 'open-the-game'")


def test_one_move_is_accepted_once_per_decision_point() -> None:
    value = course()
    first_lesson(value)["answers"][1]["move"] = "e2e4"
    refuses(value, "Repeated accepted move")


@pytest.mark.parametrize("move", ["e2e9", "E2E4", "e2e4k", "O-O", "e4"])
def test_answer_moves_are_uci(move: str) -> None:
    value = course()
    first_lesson(value)["answers"][1]["move"] = move
    refuses(value, "move")


# --- Pack shape and limits ---------------------------------------------------------


def test_page_ids_are_unique_across_chapters() -> None:
    value = course()
    value["chapters"].append(
        {"id": "more", "title": "More", "pages": [copy.deepcopy(first_lesson(value))]}
    )
    refuses(value, "Repeated page id")


def test_chapter_ids_are_unique() -> None:
    value = course()
    value["chapters"].append({**copy.deepcopy(value["chapters"][0])})
    for page in value["chapters"][1]["pages"]:
        page["id"] += "-again"
    refuses(value, "Repeated chapter id")


def test_a_pack_has_at_most_its_page_limit() -> None:
    value = course()
    prose = value["chapters"][0]["pages"][0]
    value["chapters"] = [
        {
            "id": f"chapter-{chapter}",
            "title": "Chapter",
            "pages": [
                {**prose, "id": f"page-{chapter}-{page}"}
                for page in range(MAX_PAGES // 10 + (1 if chapter == 0 else 0))
            ],
        }
        for chapter in range(10)
    ]
    refuses(value, f"at most {MAX_PAGES} pages")


def test_a_pack_has_at_most_its_decision_point_limit() -> None:
    value = course()
    # Each lesson has three decision points: the start and after each knight move pair.
    lessons = [lesson(f"lesson-{index}", answers=chain(3)) for index in range(MAX_DECISIONS // 3)]
    value["chapters"] = [
        {"id": f"chapter-{index}", "title": "Chapter", "pages": lessons[index::10]}
        for index in range(10)
    ]
    assert isinstance(parse_pack(raw(value)), CoursePackDocument)
    value["chapters"][0]["pages"].append(lesson("one-more", answers=chain(1)))
    refuses(value, f"at most {MAX_DECISIONS} decision points")


@pytest.mark.parametrize(
    ("fen", "match"),
    [
        ("8/8/8/8/8/8/8/8 w - - 0 1", "Invalid diagram position"),
        ("not a fen at all x", "Invalid diagram FEN"),
        ("7k/8/8/8/8/8/8/K7 w - -", "six fields"),
    ],
)
def test_a_diagram_is_a_legal_position(fen: str, match: str) -> None:
    value = course()
    value["chapters"][0]["pages"][0]["blocks"][1]["fen"] = fen
    refuses(value, match)


def test_a_diagram_may_show_a_finished_game() -> None:
    value = course()
    value["chapters"][0]["pages"][0]["blocks"][1]["fen"] = "7k/6Q1/6K1/8/8/8/8/8 b - - 1 1"
    assert isinstance(parse_pack(raw(value)), CoursePackDocument)


def test_an_unknown_page_kind_is_refused() -> None:
    value = course()
    value["chapters"][0]["pages"][0]["kind"] = "video"
    refuses(value, "kind")


# --- Concepts ------------------------------------------------------------------------


def graph_with_old_concepts() -> ConceptGraph:
    """The shipped graph plus one retired and one deprecated concept, which it has none of."""
    data: dict[str, Any] = json.loads(GRAPH_PATH.read_text(encoding="utf-8"))
    area = data["concepts"][0]["area"]
    data["concepts"] += [
        {
            "id": "old_idea",
            "name": "Old idea",
            "definition": "A retired test idea.",
            "area": area,
            "since": data["version"],
            "retirement": {
                "in_version": data["version"],
                "reason": "Test.",
                "replacement": "renamed",
                "replaced_by": ["fork"],
            },
        },
        {
            "id": "faded_idea",
            "name": "Faded idea",
            "definition": "A deprecated test idea.",
            "area": area,
            "since": data["version"],
            "deprecation": {"in_version": data["version"], "reason": "Test.", "prefer": ["pin"]},
        },
    ]
    return parse_concept_graph(json.dumps(data))


@pytest.mark.parametrize("field", ["concepts", "prerequisites"])
def test_an_unknown_concept_refuses_the_file_and_names_it(field: str) -> None:
    value = course()
    first_lesson(value)[field] = ["fork_typo"]
    version = re.escape(load_concept_graph().version)
    refuses(value, rf"page 'open-the-game' names concept 'fork_typo'.*concept graph \({version}\)")


def test_a_chapter_concept_is_checked_too() -> None:
    value = course()
    value["chapters"][0]["concepts"] = ["no_such_concept"]
    refuses(value, "chapter 'basics' names concept 'no_such_concept'")


def test_retired_and_deprecated_concepts_are_kept_as_written() -> None:
    value = course()
    first_lesson(value)["concepts"] = ["old_idea", "faded_idea"]
    document = parse_pack(raw(value), graph_with_old_concepts())
    assert isinstance(document, CoursePackDocument)
    (_, page), *_ = document.lessons()
    assert page.concepts == ["old_idea", "faded_idea"]


def test_a_concept_is_listed_once_and_not_both_taught_and_required() -> None:
    value = course()
    first_lesson(value)["concepts"] = ["fork", "fork"]
    refuses(value, "Repeated concept in concepts")
    first_lesson(value)["concepts"] = ["fork"]
    first_lesson(value)["prerequisites"] = ["fork"]
    refuses(value, "'fork' is both taught and a prerequisite")


# --- Licences --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "licence",
    [
        "CC-BY-4.0",
        "CC0-1.0 OR MIT",
        "(MIT AND BSD-3-Clause) OR Apache-2.0",
        "GPL-2.0-or-later WITH Classpath-exception-2.0",
        "GPL-2.0+",
        "LicenseRef-author-terms",
        "DocumentRef-terms:LicenseRef-author",
    ],
)
def test_licences_are_spdx_expressions(licence: str) -> None:
    value = course()
    value["licence"] = licence
    first_lesson(value)["licence"] = licence
    assert isinstance(parse_pack(raw(value)), CoursePackDocument)


@pytest.mark.parametrize(
    "licence",
    [
        "Public domain",
        "CC BY 4.0",
        "MIT and BSD-3-Clause",
        "MIT OR",
        "(MIT",
        "MIT)",
        "MIT WITH",
        "OR MIT",
        "MIT WITH (Classpath)",
    ],
)
@pytest.mark.parametrize("where", ["pack", "page"])
def test_a_licence_that_is_not_an_spdx_expression_refuses_the_file(
    licence: str, where: str
) -> None:
    value = course()
    (value if where == "pack" else first_lesson(value))["licence"] = licence
    refuses(value, "Licence must be an SPDX licence expression")


@pytest.mark.parametrize("depth", [9, 500])
def test_deeply_nested_licence_parentheses_refuse_the_file(depth: int) -> None:
    value = course()
    value["licence"] = "(" * depth + "MIT" + ")" * depth
    refuses(value, "nests parentheses more than 8 deep")


def test_licence_parentheses_may_nest_eight_deep() -> None:
    value = course()
    value["licence"] = "(" * 8 + "MIT OR CC0-1.0" + ")" * 8
    assert isinstance(parse_pack(raw(value)), CoursePackDocument)


# --- Schema -------------------------------------------------------------------------


def _nodes(value: object) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        return [value, *(node for child in value.values() for node in _nodes(child))]
    if isinstance(value, list):
        return [node for child in value for node in _nodes(child)]
    return []


def test_the_schema_allows_no_null_because_the_parser_refuses_it() -> None:
    nodes = _nodes(lesson_pack_schema())
    assert not [node for node in nodes if node.get("type") == "null"]
    assert not [node for node in nodes if "default" in node and node["default"] is None]


def test_the_schema_carries_the_id_pattern_the_parser_checks() -> None:
    definitions = lesson_pack_schema()["$defs"]
    slug = "^[a-z0-9]+(?:-[a-z0-9]+)*$"
    for name in ("CoursePackDocument", "Chapter", "ProsePage", "LessonPage", "Answer"):
        assert definitions[name]["properties"]["id"]["pattern"] == slug, name


def test_stored_schema_matches_the_models() -> None:
    stored = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert stored == lesson_pack_schema(), (
        "schemas/lesson-pack.schema.json is stale: run "
        "`uv run python -m spot64.lesson_packs.schema`"
    )
