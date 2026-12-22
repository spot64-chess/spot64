"""Bound untrusted pack bytes before parsing; never coerce community content.

A pack file is ``format_version`` 1, a flat list of one-line lessons, 2, a
course of chapters, prose pages and lessons whose accepted answers branch, or 3,
a format 2 course whose chapters may be units with a checkpoint test.
``parse_pack`` reads the version first and refuses any it does not know; every
version Spot64 has read stays readable. The JSON Schema of all three is stored at
``schemas/lesson-pack.schema.json`` (regenerate with
``uv run python -m spot64.lesson_packs.schema``); the rules that span records,
such as unique IDs, legal positions and known concept IDs, are checked here.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Annotated, Any, Literal

import chess
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Discriminator,
    Field,
    Tag,
    TypeAdapter,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic.json_schema import GenerateJsonSchema, JsonSchemaValue
from pydantic_core import core_schema

from spot64.learning.concept_graph import ConceptGraph, ConceptId, load_concept_graph

MAX_PACK_BYTES = 512 * 1024
SCHEMA_PATH = Path(__file__).resolve().parents[3] / "schemas" / "lesson-pack.schema.json"
# The schema covers every format; its version is the newest one.
SCHEMA_ID = "urn:spot64:lesson-pack:3"
# Format 2 limits. 150 decision points is format 1's most: 50 lessons of 3 moves to find.
MAX_CHAPTERS = 20
MAX_PAGES = 200
MAX_BLOCKS = 50
MAX_ANSWERS = 4
MAX_PATH_PLIES = 9
MAX_DECISIONS = 150
# Format 3 checkpoint numbers.
MIN_CHECKPOINT_POSITIONS = 3
MAX_CHECKPOINT_POSITIONS = 10
MAX_CHECKPOINT_ATTEMPTS = 10


def _plain_text(value: str, *, multiline: bool = False) -> str:
    if not value.strip():
        raise ValueError("Text must not be blank")
    if any(
        unicodedata.category(character).startswith("C") and not (multiline and character == "\n")
        for character in value
    ):
        raise ValueError("Text must not contain control characters")
    return value


def _single_line(value: str) -> str:
    return _plain_text(value)


def _multiline(value: str) -> str:
    return _plain_text(value, multiline=True)


def _format_version(value: object) -> object:
    if type(value) is not int:
        raise ValueError("format_version must be an integer")
    return value


Text = Annotated[str, Field(min_length=1, max_length=2000), AfterValidator(_single_line)]
LongText = Annotated[str, Field(min_length=1, max_length=2000), AfterValidator(_multiline)]
# The pattern sits beside the length so the published schema carries it too.
Slug = Annotated[
    str,
    Field(min_length=1, max_length=2000, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$"),
    AfterValidator(_single_line),
]


def _check_start(fen: str, plies: int) -> None:
    """A lesson starts on a legal, unfinished position that its longest line cannot draw."""
    if len(fen.split()) != 6:
        raise ValueError("FEN must contain all six fields")
    try:
        board = chess.Board(fen)
    except ValueError as error:
        raise ValueError(f"Invalid FEN: {error}") from error
    if not board.is_valid():
        raise ValueError("Invalid chess position")
    if board.is_game_over(claim_draw=False):
        raise ValueError("FEN must not be an automatically terminal position")
    if board.halfmove_clock + plies >= 100:
        raise ValueError("FEN halfmove clock plus solution length must be below 100")


class PackLessonDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: Slug
    title: Text
    fen: Text
    solution: Annotated[list[Text], Field(min_length=1, max_length=5)]
    objective: LongText
    hints: Annotated[list[LongText], Field(max_length=3)]
    explanation: LongText
    themes: list[Text]

    @model_validator(mode="after")
    def valid_position(self) -> PackLessonDocument:
        _check_start(self.fen, len(self.solution))
        return self


class LessonPackDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    format: Literal["spot64-lesson-pack"]
    format_version: Annotated[Literal[1], BeforeValidator(_format_version)]
    id: Slug
    title: Text
    author: Text
    licence: Text
    version: Text
    description: LongText | None = None
    source: Text | None = None
    lessons: Annotated[list[PackLessonDocument], Field(min_length=1, max_length=50)]

    @field_validator("description", "source", mode="before")
    @classmethod
    def supplied_optional_text(cls, value: object) -> object:
        if value is None:
            raise ValueError("Optional text must be a string when supplied")
        return value

    @model_validator(mode="after")
    def unique_lesson_ids(self) -> LessonPackDocument:
        ids = [lesson.id for lesson in self.lessons]
        if len(ids) != len(set(ids)):
            raise ValueError("Repeated lesson id")
        return self


# --- Format 2: courses -----------------------------------------------------------------

_SPDX_ID = re.compile(
    r"^(?:DocumentRef-[A-Za-z0-9.-]+:)?LicenseRef-[A-Za-z0-9.-]+$|^[A-Za-z0-9.-]+\+?$"
)
_SPDX_EXCEPTION = re.compile(r"^[A-Za-z0-9.-]+$")
_SPDX_OPERATORS = {"AND", "OR", "WITH", "(", ")"}
# Parentheses nest at most this deep, so parsing a licence stays a short recursion.
_SPDX_MAX_DEPTH = 8


def _spdx_expression(value: str) -> str:
    """Check SPDX licence expression syntax only; which licence it names is the author's."""
    tokens = value.replace("(", " ( ").replace(")", " ) ").split()
    depth = 0
    for token in tokens:
        depth += {"(": 1, ")": -1}.get(token, 0)
        if depth > _SPDX_MAX_DEPTH:
            raise ValueError(
                f"Licence expression nests parentheses more than {_SPDX_MAX_DEPTH} deep"
            )
    position = 0

    def take(expected: str | None = None) -> str:
        nonlocal position
        if position >= len(tokens) or (expected is not None and tokens[position] != expected):
            raise ValueError
        position += 1
        return tokens[position - 1]

    def atom() -> None:
        if position < len(tokens) and tokens[position] == "(":
            take("(")
            either()
            take(")")
            return
        if take() in _SPDX_OPERATORS or not _SPDX_ID.match(tokens[position - 1]):
            raise ValueError
        if position < len(tokens) and tokens[position] == "WITH":
            take("WITH")
            exception = take()
            if exception in _SPDX_OPERATORS or not _SPDX_EXCEPTION.match(exception):
                raise ValueError

    def both() -> None:
        atom()
        while position < len(tokens) and tokens[position] == "AND":
            take("AND")
            atom()

    def either() -> None:
        both()
        while position < len(tokens) and tokens[position] == "OR":
            take("OR")
            both()

    try:
        either()
        if position != len(tokens):
            raise ValueError
    except ValueError:
        raise ValueError(
            "Licence must be an SPDX licence expression, such as CC-BY-4.0, "
            "CC0-1.0 OR MIT, or LicenseRef-… for other terms"
        ) from None
    return value


def _uci_move(value: str, info: ValidationInfo) -> str:
    # The pattern lets this one shape through, and no board can read it as a move.
    # A kept file was accepted before this rule and stays readable (see parse_pack).
    if value[:2] == value[2:4] and not (info.context or {}).get("kept"):
        raise ValueError(f"{value} is not a move: it starts and ends on the same square")
    return value


Licence = Annotated[Text, AfterValidator(_spdx_expression)]
Uci = Annotated[str, Field(pattern=r"^[a-h][1-8][a-h][1-8][qrbn]?$"), AfterValidator(_uci_move)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @model_validator(mode="before")
    @classmethod
    def _omitted_not_null(cls, data: object) -> object:
        if isinstance(data, dict):
            for key, value in data.items():
                if value is None:
                    raise ValueError(f"Omit {key!r} instead of writing null")
        return data


class _Element(_Strict):
    """A chapter or page: what it teaches and builds on, and its own licence if it differs."""

    concepts: list[ConceptId] = Field(
        default_factory=list, description="Concept-graph IDs of what this element teaches."
    )
    prerequisites: list[ConceptId] = Field(
        default_factory=list,
        description="Concept-graph IDs this element builds on. They advise and never lock.",
    )
    licence: Licence | None = Field(
        default=None, description="Only when it differs from the chapter's or the pack's."
    )
    attribution: Text | None = Field(default=None, description="How to credit this element.")
    source: Text | None = Field(
        default=None, description="Where this element comes from, as text; never fetched."
    )

    @model_validator(mode="after")
    def _distinct_concepts(self) -> _Element:
        for name, ids in (("concepts", self.concepts), ("prerequisites", self.prerequisites)):
            if len(ids) != len(set(ids)):
                raise ValueError(f"Repeated concept in {name}")
        both = set(self.concepts) & set(self.prerequisites)
        if both:
            raise ValueError(f"Concept {min(both)!r} is both taught and a prerequisite")
        return self


class Answer(_Strict):
    """One accepted move at a decision point, and what follows it."""

    id: Slug = Field(description="Unique within its lesson; kept when the tree is reordered.")
    move: Uci = Field(description="The learner's move in UCI, with a promotion letter if any.")
    reply: Uci | None = Field(
        default=None, description="The opponent's reply. Without one, the line ends here."
    )
    comment: LongText | None = Field(default=None, description="Shown after the move is played.")
    then: Annotated[list[Answer], Field(min_length=1, max_length=MAX_ANSWERS)] | None = Field(
        default=None, description="The accepted answers at the next decision point."
    )

    @model_validator(mode="after")
    def _ends_on_a_learner_move(self) -> Answer:
        if (self.reply is None) != (self.then is None):
            raise ValueError(
                "An answer with an opponent 'reply' needs the next decision 'then', and "
                "'then' needs a 'reply': every line ends on a learner move"
            )
        return self


def _paths(answers: list[Answer]) -> Iterator[list[Answer]]:
    for answer in answers:
        if answer.then is None:
            yield [answer]
        else:
            yield from ([answer, *rest] for rest in _paths(answer.then))


def _decisions(answers: list[Answer]) -> int:
    return 1 + sum(_decisions(answer.then) for answer in answers if answer.then is not None)


def path_plies(path: list[Answer]) -> int:
    return sum(1 if answer.reply is None else 2 for answer in path)


class TextBlock(_Strict):
    text: LongText = Field(description="Plain text, never HTML or markup.")


class DiagramBlock(_Strict):
    fen: Text = Field(description="A legal position shown on a read-only board.")
    caption: Text | None = None

    @model_validator(mode="after")
    def _legal_position(self) -> DiagramBlock:
        if len(self.fen.split()) != 6:
            raise ValueError("Diagram FEN must contain all six fields")
        try:
            board = chess.Board(self.fen)
        except ValueError as error:
            raise ValueError(f"Invalid diagram FEN: {error}") from error
        if not board.is_valid():
            raise ValueError("Invalid diagram position")
        return self


def _block_kind(value: object) -> str:
    return "diagram" if isinstance(value, dict) and "fen" in value else "text"


# A block with a "fen" is a diagram, any other a text block, so errors name one shape.
Block = Annotated[
    Annotated[TextBlock, Tag("text")] | Annotated[DiagramBlock, Tag("diagram")],
    Discriminator(_block_kind),
]


class ProsePage(_Element):
    """The author's text and diagrams. It never decides an answer."""

    kind: Literal["prose"]
    id: Slug = Field(description="Unique within the pack; kept when the page moves.")
    title: Text
    blocks: Annotated[list[Block], Field(min_length=1, max_length=MAX_BLOCKS)]


class LessonPage(_Element):
    """A position and the accepted answers the engine must confirm before it opens."""

    kind: Literal["lesson"]
    id: Slug = Field(description="Unique within the pack; kept when the page moves.")
    title: Text
    fen: Text
    objective: LongText
    hints: Annotated[list[LongText], Field(max_length=3)] = Field(default_factory=list)
    explanation: LongText
    answers: Annotated[list[Answer], Field(min_length=1, max_length=MAX_ANSWERS)] = Field(
        description="The accepted answers at the first decision point."
    )

    @model_validator(mode="before")
    @classmethod
    def _shallow_tree(cls, data: object) -> object:
        # Each level of 'then' adds at least one ply. Refuse a deeper chain before
        # validating it, or the validator's own recursion guard answers first.
        pending: list[tuple[object, int]] = (
            [(data.get("answers"), 1)] if isinstance(data, dict) else []
        )
        while pending:
            answers, depth = pending.pop()
            if not isinstance(answers, list):
                continue
            if depth > MAX_PATH_PLIES:
                raise ValueError(f"A line of answers must be at most {MAX_PATH_PLIES} plies")
            pending.extend(
                (answer.get("then"), depth + 1) for answer in answers if isinstance(answer, dict)
            )
        return data

    @model_validator(mode="after")
    def _bounded_tree(self) -> LessonPage:
        longest = max(path_plies(path) for path in _paths(self.answers))
        if longest > MAX_PATH_PLIES:
            raise ValueError(f"A line of answers must be at most {MAX_PATH_PLIES} plies")
        _check_start(self.fen, longest)
        ids: list[str] = []
        pending = list(self.answers)
        while pending:
            answer = pending.pop()
            ids.append(answer.id)
            pending.extend(answer.then or ())
        if len(ids) != len(set(ids)):
            raise ValueError(f"Repeated answer id in lesson {self.id!r}")
        for answers in self.decision_points():
            moves = [answer.move for answer in answers]
            if len(moves) != len(set(moves)):
                raise ValueError(f"Repeated accepted move at one decision point of {self.id!r}")
        return self

    def decision_points(self) -> Iterator[list[Answer]]:
        pending = [self.answers]
        while pending:
            answers = pending.pop()
            yield answers
            pending.extend(answer.then for answer in answers if answer.then is not None)


Page = Annotated[ProsePage | LessonPage, Field(discriminator="kind")]


class Chapter(_Element):
    id: Slug = Field(description="Unique within the pack.")
    title: Text
    pages: Annotated[list[Page], Field(min_length=1, max_length=MAX_PAGES)]


class CoursePackDocument(_Strict):
    """Format 2: a course of chapters, prose pages and lessons with branching answers."""

    format: Literal["spot64-lesson-pack"]
    format_version: Annotated[Literal[2], BeforeValidator(_format_version)]
    id: Slug
    title: Text
    author: Text
    licence: Licence = Field(description="Applies to every element that does not set its own.")
    attribution: Text | None = None
    version: Text = Field(description="The author's content version, not the format version.")
    description: LongText | None = None
    source: Text | None = None
    chapters: Annotated[list[Chapter], Field(min_length=1, max_length=MAX_CHAPTERS)]

    @model_validator(mode="after")
    def _pack_limits(self) -> CoursePackDocument:
        chapter_ids = [chapter.id for chapter in self.chapters]
        if len(chapter_ids) != len(set(chapter_ids)):
            raise ValueError("Repeated chapter id")
        page_ids = [page.id for chapter in self.chapters for page in chapter.pages]
        if len(page_ids) > MAX_PAGES:
            raise ValueError(f"A pack has at most {MAX_PAGES} pages")
        if len(page_ids) != len(set(page_ids)):
            raise ValueError("Repeated page id")
        if sum(_decisions(lesson.answers) for _, lesson in self.lessons()) > MAX_DECISIONS:
            raise ValueError(f"A pack has at most {MAX_DECISIONS} decision points to check")
        return self

    def lessons(self) -> Iterator[tuple[Chapter, LessonPage]]:
        for chapter in self.chapters:
            for page in chapter.pages:
                if isinstance(page, LessonPage):
                    yield chapter, page

    def elements(self) -> Iterator[tuple[str, _Element]]:
        for chapter in self.chapters:
            yield f"chapter {chapter.id!r}", chapter
            for page in chapter.pages:
                yield f"page {page.id!r}", page


# --- Format 3: units and checkpoints ---------------------------------------------------


def position_key(fen: str) -> str:
    """A position as a player sees it: board, side to move, castling and en passant.

    Move counters are left out, so the same position reached at another move
    number is still the same position.
    """
    return chess.Board(fen).epd()


class Checkpoint(_Strict):
    """How a unit's checkpoint is taken. The numbers stay with the file that set them."""

    positions: int = Field(
        ge=MIN_CHECKPOINT_POSITIONS,
        le=MAX_CHECKPOINT_POSITIONS,
        description="Positions in one attempt.",
    )
    review: int = Field(
        ge=0, description="How many of an attempt's positions review earlier units."
    )
    pass_mark: int = Field(
        alias="pass", ge=1, description="Right first moves needed to pass an attempt."
    )
    attempts: int = Field(
        ge=1,
        le=MAX_CHECKPOINT_ATTEMPTS,
        description="Attempts the pool must supply, each with positions not shown before.",
    )

    @model_validator(mode="after")
    def _consistent(self) -> Checkpoint:
        if self.review >= self.positions:
            raise ValueError("A checkpoint's review must be fewer than its positions")
        if not self.positions < 2 * self.pass_mark <= 2 * self.positions:
            raise ValueError(
                "A checkpoint's pass mark must be more than half of its positions and no "
                "more than all of them"
            )
        return self


class UnitProsePage(ProsePage):
    role: Literal["introduction"] | None = Field(
        default=None, description="In a unit: the text that introduces it."
    )


class UnitLessonPage(LessonPage):
    role: Literal["example", "checkpoint"] | None = Field(
        default=None,
        description=(
            "In a unit: the guided example, or a checkpoint position, which is shown only "
            "inside a checkpoint attempt."
        ),
    )

    @model_validator(mode="after")
    def _checkpoint_position(self) -> UnitLessonPage:
        if self.role != "checkpoint":
            return self
        if any(answer.reply is not None for answer in self.answers):
            raise ValueError(
                f"Checkpoint position {self.id!r} is one move to find: its answers have no 'reply'"
            )
        if self.hints:
            raise ValueError(f"Checkpoint position {self.id!r} has no hints")
        if not self.concepts:
            raise ValueError(f"Checkpoint position {self.id!r} must name the concepts it tests")
        return self


UnitPage = Annotated[UnitProsePage | UnitLessonPage, Field(discriminator="kind")]


class UnitChapter(Chapter):
    pages: Annotated[list[UnitPage], Field(min_length=1, max_length=MAX_PAGES)]  # type: ignore[assignment]
    checkpoint: Checkpoint | None = Field(
        default=None,
        description=(
            "Makes the chapter a unit: an introduction, a guided example and a pool of "
            "checkpoint positions."
        ),
    )

    @model_validator(mode="after")
    def _unit_pages(self) -> UnitChapter:
        if self.checkpoint is None:
            for page in self.pages:
                if page.role is not None:
                    raise ValueError(
                        f"Page {page.id!r} has a role, which only a unit's pages have: give "
                        f"chapter {self.id!r} a checkpoint"
                    )
            return self
        if not self.concepts:
            raise ValueError(f"Unit {self.id!r} must name the concepts it teaches")
        for page in self.pages:
            if page.role is None:
                raise ValueError(
                    f"Every page of unit {self.id!r} needs a role; {page.id!r} has none"
                )
        roles = {page.role for page in self.pages}
        for role, missing in (
            ("introduction", "introduction (a prose page with the role 'introduction')"),
            ("example", "guided example (a lesson page with the role 'example')"),
        ):
            if role not in roles:
                raise ValueError(f"Unit {self.id!r} has no {missing}")
        return self

    def checkpoint_positions(self) -> list[UnitLessonPage]:
        return [
            page
            for page in self.pages
            if isinstance(page, UnitLessonPage) and page.role == "checkpoint"
        ]

    def is_own(self, position: UnitLessonPage) -> bool:
        """A position testing one of this unit's concepts; any other one reviews earlier units."""
        return bool(set(self.concepts) & set(position.concepts))


def line_positions(fen: str, line: Iterable[str]) -> Iterator[str]:
    """The key of the start position and of each one along a line of UCI moves."""
    yield position_key(fen)
    board = chess.Board(fen)
    for uci in line:
        try:
            board.push(board.parse_uci(uci))
        except ValueError:
            # The check rejects the lesson; nothing after this move is ever shown.
            break
        yield board.epd()


def lesson_positions(lesson: LessonPage) -> list[str]:
    """Every position a lesson shows: its start and each one along its accepted lines."""
    lines = (
        [uci for answer in path for uci in (answer.move, answer.reply) if uci is not None]
        for path in _paths(lesson.answers)
    )
    return list(dict.fromkeys(key for line in lines for key in line_positions(lesson.fen, line)))


class UnitCoursePackDocument(CoursePackDocument):
    """Format 3: a format 2 course whose chapters may be units with a checkpoint test."""

    format_version: Annotated[Literal[3], BeforeValidator(_format_version)]  # type: ignore[assignment]
    chapters: Annotated[list[UnitChapter], Field(min_length=1, max_length=MAX_CHAPTERS)]  # type: ignore[assignment]

    @model_validator(mode="after")
    def _units(self) -> UnitCoursePackDocument:
        units = self.units()
        if not units:
            raise ValueError(
                "A format 3 pack has at least one unit, a chapter with a 'checkpoint'; "
                "use format 2 for a course without units"
            )
        earlier: set[str] = set()
        for index, unit in enumerate(units):
            assert unit.checkpoint is not None
            own_concepts = set(unit.concepts)
            own = review = 0
            for page in unit.checkpoint_positions():
                outside = set(page.concepts) - own_concepts - earlier
                if outside:
                    raise ValueError(
                        f"Checkpoint position {page.id!r} tests {min(outside)!r}, which neither "
                        f"unit {unit.id!r} nor an earlier unit teaches"
                    )
                if unit.is_own(page):
                    own += 1
                else:
                    review += 1
            numbers = unit.checkpoint
            if index == 0 and numbers.review:
                raise ValueError(
                    f"Unit {unit.id!r} is the first unit, with nothing earlier to review: its "
                    "checkpoint review must be 0"
                )
            for kind, found, needed in (
                (
                    "on its own concepts",
                    own,
                    numbers.attempts * (numbers.positions - numbers.review),
                ),
                ("reviewing earlier units", review, numbers.attempts * numbers.review),
            ):
                if found < needed:
                    raise ValueError(
                        f"Unit {unit.id!r} has {found} checkpoint positions {kind}; "
                        f"{numbers.attempts} attempts of its checkpoint need at least {needed}"
                    )
            earlier |= own_concepts
        self._unseen_by_construction()
        return self

    def _unseen_by_construction(self) -> None:
        """No checkpoint position is shown anywhere else in the pack."""
        tested: dict[str, str] = {}
        for unit in self.units():
            for position in unit.checkpoint_positions():
                key = position_key(position.fen)
                if key in tested:
                    raise ValueError(
                        f"Checkpoint positions {tested[key]!r} and {position.id!r} are the "
                        "same position"
                    )
                tested[key] = position.id
        for chapter in self.chapters:
            for page in chapter.pages:
                if isinstance(page, UnitLessonPage) and page.role == "checkpoint":
                    continue
                if isinstance(page, LessonPage):
                    shown = lesson_positions(page)
                else:
                    shown = [
                        position_key(block.fen)
                        for block in page.blocks
                        if isinstance(block, DiagramBlock)
                    ]
                for key in shown:
                    if key in tested:
                        raise ValueError(
                            f"Checkpoint position {tested[key]!r} is also shown on page "
                            f"{page.id!r}; a checkpoint position must not appear anywhere else"
                        )

    def units(self) -> list[UnitChapter]:
        return [chapter for chapter in self.chapters if chapter.checkpoint is not None]


PackDocument = LessonPackDocument | CoursePackDocument | UnitCoursePackDocument


def course_lesson(payload: dict[str, Any], format_version: int) -> LessonPage:
    """An installed course lesson as it was checked, read by its pack's format.

    A stored lesson comes from a kept file, so it is read as kept (see parse_pack).
    """
    if format_version == 3:
        return UnitLessonPage.model_validate(payload, context={"kept": True})
    if format_version == 2:
        return LessonPage.model_validate(payload, context={"kept": True})
    raise ValueError(f"Format {format_version} has no course lessons")


def check_concepts(document: CoursePackDocument, graph: ConceptGraph) -> None:
    """Refuse unknown concept IDs. Deprecated and retired ones stay: IDs are never deleted."""
    known = {concept.id for concept in graph.concepts}
    for label, element in document.elements():
        for concept_id in (*element.concepts, *element.prerequisites):
            if concept_id not in known:
                raise ValueError(
                    f"The {label} names concept {concept_id!r}, which is not in this version "
                    f"of Spot64's concept graph ({graph.version})"
                )


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Repeated JSON field: {key!r}")
        result[key] = value
    return result


def _invalid_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant: {value}")


def parse_pack(
    raw: bytes, graph: ConceptGraph | None = None, *, kept: bool = False
) -> PackDocument:
    """Read the format version first, then only that version's document.

    ``kept`` reads an installed pack's kept file: a file accepted once stays valid,
    so a rule added since (a move that starts and ends on one square) applies only
    to files being added.
    """
    if len(raw) > MAX_PACK_BYTES:
        raise ValueError(f"Lesson pack exceeds {MAX_PACK_BYTES} bytes")
    # Decode explicitly: json.loads(bytes) otherwise also accepts UTF-16/32.
    try:
        document = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_invalid_constant,
        )
    except (UnicodeError, RecursionError) as error:
        raise ValueError("Lesson pack must be bounded UTF-8 JSON") from error
    if not isinstance(document, dict):
        raise ValueError("Lesson pack must be a JSON object")
    version = document.get("format_version")
    if type(version) is not int:
        raise ValueError("format_version must be an integer")
    context = {"kept": kept}
    if version == 1:
        return LessonPackDocument.model_validate(document, context=context)
    if version in (2, 3):
        model = CoursePackDocument if version == 2 else UnitCoursePackDocument
        course = model.model_validate(document, context=context)
        check_concepts(course, load_concept_graph() if graph is None else graph)
        return course
    raise ValueError(
        f"This pack uses format version {version}, which this version of Spot64 cannot read"
    )


class _OmittedNotNull(GenerateJsonSchema):
    """Optional fields are omitted, never null, so the schema allows no null either."""

    def nullable_schema(self, schema: core_schema.NullableSchema) -> JsonSchemaValue:
        return self.generate_inner(schema["schema"])

    def default_schema(self, schema: core_schema.WithDefaultSchema) -> JsonSchemaValue:
        if schema.get("default") is None:
            return self.generate_inner(schema["schema"])
        return super().default_schema(schema)


def lesson_pack_schema() -> dict[str, Any]:
    schema: dict[str, Any] = {"$schema": "https://json-schema.org/draft/2020-12/schema"}
    # The versions differ in their format_version constant, so exactly one matches.
    schema.update(TypeAdapter(PackDocument).json_schema(schema_generator=_OmittedNotNull))
    schema["$id"] = SCHEMA_ID
    schema["title"] = "Spot64 lesson pack"
    schema["description"] = (
        "A lesson pack file. Format 1 is a list of one-line lessons; format 2 is a course of "
        "chapters, prose pages and lessons with branching answers; format 3 is a format 2 "
        "course whose chapters may be units with a checkpoint test. Rules that span records "
        "(unique IDs, legal positions and lines, known concept IDs, units, limits) are in "
        "docs/lesson-packs.md."
    )
    return schema


def write_schema(path: Path = SCHEMA_PATH) -> None:
    path.write_text(
        json.dumps(lesson_pack_schema(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


if __name__ == "__main__":
    write_schema()
