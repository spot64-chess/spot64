"""Read an installed course (format 2 or 3): its outline, licences, concepts and lines.

Chapter titles, prose pages and inherited licences come from the kept file, the
one copy of the course. Concept names and statuses come from the shipped concept
graph whenever a page is shown, never from a copy; nothing follows a retired
concept's replacement on its own.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock
from typing import Literal

import chess

from spot64.learning.concept_graph import Concept, ConceptGraph
from spot64.lesson_packs.schema import (
    Answer,
    Chapter,
    CoursePackDocument,
    LessonPage,
    ProsePage,
    UnitLessonPage,
    parse_pack,
)

_CACHE_SIZE = 32
_cache: OrderedDict[str, CoursePackDocument] = OrderedDict()
_cache_lock = Lock()


def read_course(sha256: str, original: bytes) -> CoursePackDocument:
    """The kept file of an installed course, parsed once per file while it is in use."""
    with _cache_lock:
        if sha256 in _cache:
            _cache.move_to_end(sha256)
            return _cache[sha256]
    document = parse_pack(original, kept=True)
    if not isinstance(document, CoursePackDocument):
        raise ValueError("The kept file of a course pack is not a course")
    with _cache_lock:
        _cache[sha256] = document
        while len(_cache) > _CACHE_SIZE:
            _cache.popitem(last=False)
    return document


def cached_course(sha256: str) -> CoursePackDocument | None:
    """The parsed course when it is cached, so a list need not load its kept file."""
    with _cache_lock:
        return _cache.get(sha256)


@dataclass(frozen=True)
class Licence:
    licence: str
    licence_from: Literal["page", "chapter", "pack"]
    attribution: str | None
    source: str | None


def licence_for(
    document: CoursePackDocument, chapter: Chapter, page: ProsePage | LessonPage
) -> Licence:
    """What applies to a page: its own declaration, else its chapter's, else the pack's.

    The attribution is the nearest one at or below the level whose licence applies,
    so a page under its own licence never shows the pack author's credit. The
    source is the nearest one given. Worked out for display only; the kept file
    stays as the author wrote it.
    """
    source = next((v for v in (page.source, chapter.source, document.source) if v), None)
    if page.licence is not None:
        return Licence(page.licence, "page", page.attribution, source)
    if chapter.licence is not None:
        return Licence(chapter.licence, "chapter", page.attribution or chapter.attribution, source)
    attribution = page.attribution or chapter.attribution or document.attribution
    return Licence(document.licence, "pack", attribution, source)


def find_page(
    document: CoursePackDocument, page_id: str
) -> tuple[Chapter, ProsePage | LessonPage] | None:
    for chapter in document.chapters:
        for page in chapter.pages:
            if page.id == page_id:
                return chapter, page
    return None


def is_checkpoint(page: ProsePage | LessonPage) -> bool:
    """A format 3 checkpoint position, shown only inside a checkpoint attempt."""
    return isinstance(page, UnitLessonPage) and page.role == "checkpoint"


def teaching_pages(document: CoursePackDocument, concept_id: str) -> list[ProsePage | LessonPage]:
    """The pages of this pack that teach a concept, in file order; never a checkpoint position."""
    return [
        page
        for chapter in document.chapters
        for page in chapter.pages
        if concept_id in page.concepts and not is_checkpoint(page)
    ]


@dataclass(frozen=True)
class ConceptView:
    concept: Concept
    replaced_by: tuple[Concept, ...]
    prefer: tuple[Concept, ...]


def concept_view(graph: ConceptGraph, concept_id: str) -> ConceptView:
    """The concept as written, with the pointers its retirement or deprecation names."""
    concept = graph.concept(concept_id)
    replaced = concept.retirement.replaced_by if concept.retirement is not None else ()
    prefer = concept.deprecation.prefer if concept.deprecation is not None else ()
    return ConceptView(
        concept=concept,
        replaced_by=tuple(graph.concept(other) for other in replaced),
        prefer=tuple(graph.concept(other) for other in prefer),
    )


@dataclass(frozen=True)
class Alternative:
    ply: int
    move: str
    san: str
    comment: str | None


@dataclass(frozen=True)
class Step:
    """Where a learner is in a lesson's tree after the moves played so far."""

    board: chess.Board
    answers: list[Answer]
    # The decision points passed so far: the position, its answers and the one taken.
    passed: list[tuple[chess.Board, list[Answer], Answer]]


def follow(lesson: LessonPage, played: list[str]) -> Step | None:
    """Replay learner moves and replies along accepted answers; None when off the tree."""
    board = chess.Board(lesson.fen)
    answers = lesson.answers
    passed: list[tuple[chess.Board, list[Answer], Answer]] = []
    for index in range(0, len(played), 2):
        taken = next(
            (
                answer
                for answer in answers
                if answer.move == played[index]
                and answer.reply == played[index + 1]
                and answer.then is not None
            ),
            None,
        )
        if taken is None or taken.reply is None or taken.then is None:
            return None
        passed.append((board.copy(stack=False), answers, taken))
        board.push_uci(taken.move)
        board.push_uci(taken.reply)
        answers = taken.then
    return Step(board=board, answers=answers, passed=passed)


def alternatives(passed: list[tuple[chess.Board, list[Answer], Answer]]) -> list[Alternative]:
    """The other accepted answers at each decision point of the path taken."""
    result: list[Alternative] = []
    for index, (board, answers, taken) in enumerate(passed):
        for answer in answers:
            if answer is not taken:
                move = chess.Move.from_uci(answer.move)
                result.append(
                    Alternative(
                        ply=2 * index + 1,
                        move=answer.move,
                        san=board.san(move),
                        comment=answer.comment,
                    )
                )
    return result
