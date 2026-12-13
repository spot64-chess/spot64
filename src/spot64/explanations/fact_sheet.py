"""One fact sheet for every narrator request: lessons and Analysis Board lines.

A :class:`LessonFactSheet` comes from a lesson's :class:`NarratorFacts`
(``fact_sheet_from_lesson``) and a :class:`BoardFactSheet` from the Analysis
Board's :class:`BoardLinesFacts` (``fact_sheet_from_board``). The two source
documents stay as they are: they are stored, served and validated against.
The JSON Schema is stored at ``schemas/fact-sheet.schema.json`` (regenerate
with ``uv run python -m spot64.explanations.fact_sheet``).

Missing values. A value an engine search or the factor module did not produce
is ``{"status": "unavailable"}``, never null and never a made-up number.
A null field states a fact instead: the move captured nothing, the line was
not cut, the evidence names no tactic.

Identity. Every fact has an ID (``fact_ids``) taken from its source document:
``position``, ``played`` and ``best`` for the mistake's moves, a line's ID
(``L1``, ``line-1``), ``LINE:PLY`` for a move of a line, an evidence ID, and
``factors`` or ``LINE:factors`` for a factor measurement. Removing a fact
never renumbers another: a sheet may hold ``L1`` and ``L3`` without ``L2``,
and each line keeps its ``rank``. ``drop_line`` removes a line: evidence that
stays stops citing it, and evidence that cited only dropped lines goes too.

Trimming. Every fact has a trim priority (``trim_priorities``). A request
over its size budget drops facts level by level in ``TRIM_ORDER`` and, within
a level, the highest line rank first:

1. ``factors``: factor measurements;
2. ``line_tail``: plies after ``PROMPT_CLAUSE_PLIES`` of every line but the top one;
3. ``line``: every line but the top one, its first plies, and the evidence
   that cites only such lines (it goes with the best-ranked line it cites).

``core`` facts are never dropped: the position, the played and best moves,
the mistake, the top line (rank 1) and evidence that cites no line or the top
line.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal

from pydantic import Field, TypeAdapter, model_validator

from spot64.chess.variants import VariantName
from spot64.explanations.factor_facts import FactorFacts
from spot64.explanations.facts import (
    UNAVAILABLE,
    CentipawnEvaluation,
    ColourName,
    Evaluation,
    EvidenceFacts,
    LineEvaluationChange,
    LineOutcome,
    MateEvaluation,
    Material,
    MistakeClass,
    MoveFacts,
    MoveFields,
    Unavailable,
    UnknownEvaluation,
    _Facts,
)

if TYPE_CHECKING:
    from spot64.explanations.board_lines import BoardLineFacts, BoardLinesFacts
    from spot64.explanations.facts import NarratorFacts, VerifiedLineFacts

FACT_SHEET_VERSION: Literal["fact-sheet/1"] = "fact-sheet/1"
SCHEMA_PATH = Path(__file__).resolve().parents[3] / "schemas" / "fact-sheet.schema.json"

# Plies of a line whose clause slots ({capture:L:N} ...) a request lists;
# later plies of a lower-ranked line trim first.
PROMPT_CLAUSE_PLIES = 2

TrimLevel = Literal["factors", "line_tail", "line", "core"]
# Levels a request may drop, first to last. ``core`` is never dropped.
TRIM_ORDER: tuple[TrimLevel, ...] = ("factors", "line_tail", "line")


SheetEvaluation = Annotated[
    CentipawnEvaluation | MateEvaluation | Unavailable, Field(discriminator="status")
]


class SheetMove(MoveFields):
    evaluation_after: SheetEvaluation


class SheetEvaluationChange(_Facts):
    """What the line wins or loses by engine evaluation, from the stated point of view."""

    start: CentipawnEvaluation | MateEvaluation
    end: CentipawnEvaluation | MateEvaluation
    end_ply: int = Field(ge=1, description="The line's last scored move.")
    change_cp: int | Unavailable = Field(
        description="end minus start; unavailable unless both are centipawn scores."
    )


class SheetLine(_Facts):
    line_id: str = Field(description="Stable fact ID; never renumbered.")
    rank: int = Field(ge=1, description="1 is the top line, which is never trimmed.")
    uci: tuple[str, ...] = Field(min_length=1)
    moves: tuple[SheetMove, ...] = Field(min_length=1)
    evaluation_change: SheetEvaluationChange | Unavailable
    full_plies: int | None = Field(
        default=None,
        description="Plies in the engine line when it was cut to the plies shown; null if uncut. "
        "Facts about the whole line hold only for an uncut line.",
    )


class LessonLine(SheetLine):
    origins: tuple[str, ...] = Field(min_length=1, description="Evidence payload fields.")
    begins_with_played_move: bool = False


class BoardLine(SheetLine):
    evaluation: SheetEvaluation = Field(description="Engine score of the line, side to move.")
    difference_from_best_cp: int | Unavailable = Field(
        description="Top line's score minus this line's; unavailable unless both are centipawns."
    )
    depth: int | Unavailable
    seldepth: int | Unavailable
    wdl: tuple[int, int, int] | Unavailable = Field(
        description="Win, draw, loss per mille for the side to move."
    )
    outcome: LineOutcome
    factors: FactorFacts | Unavailable = Field(
        description="Factor changes of this line against the top line."
    )


class LessonPosition(_Facts):
    fen: str
    side_to_move: ColourName = Field(description="The learner, who made the mistake.")
    material: Material
    played_move: SheetMove
    best_move: SheetMove | Unavailable
    evaluation_before: SheetEvaluation
    evaluation_after: SheetEvaluation
    best_move_evaluation: SheetEvaluation
    evaluation_difference_cp: int | Unavailable = Field(
        description="Best-move evaluation minus played-move evaluation, learner's view."
    )
    swing_cp: int | Unavailable
    mistake_class: MistakeClass


class BoardPosition(_Facts):
    fen: str
    variant: VariantName
    side_to_move: ColourName
    material: Material
    evaluation: SheetEvaluation = Field(description="Top line's engine score, side to move.")


def _check_lines(lines: tuple[SheetLine, ...]) -> None:
    ids = [line.line_id for line in lines]
    if len(set(ids)) != len(ids):
        raise ValueError(f"Line IDs repeat: {ids}")
    ranks = [line.rank for line in lines]
    if len(set(ranks)) != len(ranks):
        raise ValueError(f"Line ranks repeat: {ranks}")
    if lines and 1 not in ranks:
        raise ValueError("The top line (rank 1) is missing")


class LessonFactSheet(_Facts):
    """Every fact a lesson request may state; scores are from the learner's point of view."""

    schema_version: Literal["fact-sheet/1"]
    kind: Literal["lesson"]
    position: LessonPosition
    evidence: tuple[EvidenceFacts, ...] = Field(min_length=1)
    lines: tuple[LessonLine, ...] = ()
    factors: FactorFacts | Unavailable

    @model_validator(mode="after")
    def _references_resolve(self) -> LessonFactSheet:
        _check_lines(self.lines)
        lines = {line.line_id for line in self.lines}
        for item in self.evidence:
            if missing := set(item.line_ids) - lines:
                raise ValueError(f"Evidence {item.evidence_id} cites missing lines {missing}")
        _check_fact_ids(self)
        return self


class BoardFactSheet(_Facts):
    """Every fact an Analysis Board request may state; scores are from the side to move."""

    schema_version: Literal["fact-sheet/1"]
    kind: Literal["board"]
    position: BoardPosition
    lines: tuple[BoardLine, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _references_resolve(self) -> BoardFactSheet:
        _check_lines(self.lines)
        _check_fact_ids(self)
        return self


FactSheet = Annotated[LessonFactSheet | BoardFactSheet, Field(discriminator="kind")]


def available[T](value: T | Unavailable) -> T | None:
    """``value``, or ``None`` when it is unavailable."""
    return None if isinstance(value, Unavailable) else value


def verified_lines_by_evidence(sheet: LessonFactSheet) -> dict[str, tuple[tuple[str, ...], ...]]:
    """The lines a claim citing each evidence item may cite (prefixes allowed)."""
    by_id = {line.line_id: line.uci for line in sheet.lines}
    return {
        item.evidence_id: tuple(by_id[line_id] for line_id in item.line_ids)
        for item in sheet.evidence
        if item.line_ids
    }


# --- Building -------------------------------------------------------------------


def _value[T](value: T | None) -> T | Unavailable:
    return UNAVAILABLE if value is None else value


def _evaluation(evaluation: Evaluation) -> CentipawnEvaluation | MateEvaluation | Unavailable:
    return UNAVAILABLE if isinstance(evaluation, UnknownEvaluation) else evaluation


def _move(move: MoveFacts) -> SheetMove:
    fields = {name: getattr(move, name) for name in MoveFields.model_fields}
    return SheetMove(**fields, evaluation_after=_evaluation(move.evaluation_after))


def _change(change: LineEvaluationChange | None) -> SheetEvaluationChange | Unavailable:
    if change is None:
        return UNAVAILABLE
    return SheetEvaluationChange(
        start=change.start,
        end=change.end,
        end_ply=change.end_ply,
        change_cp=_value(change.change_cp),
    )


def _lesson_line(line: VerifiedLineFacts, rank: int) -> LessonLine:
    return LessonLine(
        line_id=line.line_id,
        rank=rank,
        uci=line.uci,
        moves=tuple(_move(move) for move in line.moves),
        evaluation_change=_change(line.evaluation_change),
        origins=line.origins,
        begins_with_played_move=line.begins_with_played_move,
        full_plies=line.full_plies,
    )


def fact_sheet_from_lesson(facts: NarratorFacts) -> LessonFactSheet:
    """The lesson's facts; lines rank in the order the lesson numbers them."""
    position = facts.position
    best = position.best_move
    return LessonFactSheet(
        schema_version=FACT_SHEET_VERSION,
        kind="lesson",
        position=LessonPosition(
            fen=position.fen,
            side_to_move=position.side_to_move,
            material=position.material,
            played_move=_move(position.played_move),
            best_move=UNAVAILABLE if best is None else _move(best),
            evaluation_before=_evaluation(position.evaluation_before),
            evaluation_after=_evaluation(position.evaluation_after),
            best_move_evaluation=_evaluation(position.best_move_evaluation),
            evaluation_difference_cp=_value(position.evaluation_difference_cp),
            swing_cp=_value(position.swing_cp),
            mistake_class=position.mistake_class,
        ),
        evidence=facts.evidence,
        lines=tuple(_lesson_line(line, rank) for rank, line in enumerate(facts.lines, start=1)),
        factors=_value(facts.factors),
    )


def _board_line(line: BoardLineFacts) -> BoardLine:
    return BoardLine(
        line_id=line.line_id,
        rank=line.rank,
        uci=line.uci,
        moves=tuple(_move(move) for move in line.moves),
        evaluation_change=_change(line.evaluation_change),
        evaluation=_evaluation(line.evaluation),
        difference_from_best_cp=_value(line.difference_from_best_cp),
        depth=_value(line.depth),
        seldepth=_value(line.seldepth),
        wdl=_value(line.wdl),
        outcome=line.outcome,
        factors=_value(line.factors),
    )


def fact_sheet_from_board(facts: BoardLinesFacts) -> BoardFactSheet:
    """The Analysis Board's facts; lines keep their engine rank."""
    position = facts.position
    return BoardFactSheet(
        schema_version=FACT_SHEET_VERSION,
        kind="board",
        position=BoardPosition(
            fen=position.fen,
            variant=facts.variant,
            side_to_move=position.side_to_move,
            material=position.material,
            evaluation=_evaluation(position.evaluation),
        ),
        lines=tuple(_board_line(line) for line in facts.lines),
    )


def drop_line[S: (LessonFactSheet, BoardFactSheet)](sheet: S, line_id: str) -> S:
    """``sheet`` without line ``line_id``; no other fact is renumbered.

    Evidence that stays stops citing the line; evidence that cited only dropped
    lines is dropped with it. The top line is core and is never dropped.
    """
    line = next((line for line in sheet.lines if line.line_id == line_id), None)
    if line is None:
        raise ValueError(f"No line {line_id}")
    if line.rank == 1:
        raise ValueError("The top line is core and is never dropped")
    lines = tuple(line for line in sheet.lines if line.line_id != line_id)
    if isinstance(sheet, BoardFactSheet):
        return sheet.model_validate({**dict(sheet), "lines": lines})
    evidence = []
    for item in sheet.evidence:
        cited = tuple(cited for cited in item.line_ids if cited != line_id)
        if cited == item.line_ids:
            evidence.append(item)
        elif cited:
            evidence.append(item.model_copy(update={"line_ids": cited}))
    return sheet.model_validate({**dict(sheet), "lines": lines, "evidence": tuple(evidence)})


def drop_line_tail[S: (LessonFactSheet, BoardFactSheet)](sheet: S, line_id: str) -> S:
    """``sheet`` with line ``line_id`` cut to its first ``PROMPT_CLAUSE_PLIES`` plies.

    The cut line keeps its ID and rank and records its full length in
    ``full_plies``; a score change measured beyond the cut becomes unavailable.
    The top line is core and is never cut.
    """
    line = next((line for line in sheet.lines if line.line_id == line_id), None)
    if line is None:
        raise ValueError(f"No line {line_id}")
    if line.rank == 1:
        raise ValueError("The top line is core and is never cut")
    kept = PROMPT_CLAUSE_PLIES
    if len(line.moves) <= kept:
        return sheet
    change = line.evaluation_change
    cut = line.model_copy(
        update={
            "uci": line.uci[:kept],
            "moves": line.moves[:kept],
            "full_plies": line.full_plies or len(line.uci),
            "evaluation_change": UNAVAILABLE
            if isinstance(change, Unavailable) or change.end_ply > kept
            else change,
        }
    )
    lines = tuple(cut if other.line_id == line_id else other for other in sheet.lines)
    return sheet.model_validate({**dict(sheet), "lines": lines})


def _without_factors[S: (LessonFactSheet, BoardFactSheet)](sheet: S, line_id: str | None) -> S:
    if isinstance(sheet, LessonFactSheet):
        return sheet.model_validate({**dict(sheet), "factors": UNAVAILABLE})
    lines = tuple(
        line.model_copy(update={"factors": UNAVAILABLE}) if line.line_id == line_id else line
        for line in sheet.lines
    )
    return sheet.model_validate({**dict(sheet), "lines": lines})


def trimmed_sheets[S: (LessonFactSheet, BoardFactSheet)](sheet: S) -> Iterator[S]:
    """``sheet``, then one more trim step at a time, in ``TRIM_ORDER``.

    Within a level the highest line rank goes first: factor measurements, then
    the plies after ``PROMPT_CLAUSE_PLIES`` of each line but the top one, then
    each line but the top one with the evidence that cites only it. Core facts
    stay. The steps depend only on the sheet, so trimming is deterministic.
    """
    yield sheet
    lower = sorted((line for line in sheet.lines if line.rank > 1), key=lambda line: -line.rank)
    if isinstance(sheet, LessonFactSheet):
        if not isinstance(sheet.factors, Unavailable):
            sheet = _without_factors(sheet, None)
            yield sheet
    else:
        for line in sorted(sheet.lines, key=lambda line: -line.rank):
            if not isinstance(line.factors, Unavailable):
                sheet = _without_factors(sheet, line.line_id)
                yield sheet
    for line in lower:
        if len(line.moves) > PROMPT_CLAUSE_PLIES:
            sheet = drop_line_tail(sheet, line.line_id)
            yield sheet
    for line in lower:
        sheet = drop_line(sheet, line.line_id)
        yield sheet


# --- Identity and trim priority -----------------------------------------------------


@dataclass(frozen=True)
class TrimPriority:
    """``level`` from ``TRIM_ORDER`` (or ``core``); within a level, higher ``rank`` goes first.

    ``rank`` is the line rank the fact belongs to; 0 for a fact of no line.
    """

    level: TrimLevel
    rank: int = 0


_CORE = TrimPriority("core")


def _line_priorities(line: SheetLine) -> list[tuple[str, TrimPriority]]:
    if line.rank == 1:
        own = _CORE
        tail = _CORE
    else:
        own = TrimPriority("line", line.rank)
        tail = TrimPriority("line_tail", line.rank)
    return [
        (line.line_id, own),
        *(
            (f"{line.line_id}:{move.ply}", own if move.ply <= PROMPT_CLAUSE_PLIES else tail)
            for move in line.moves
        ),
    ]


def _priorities(sheet: LessonFactSheet | BoardFactSheet) -> list[tuple[str, TrimPriority]]:
    priorities = [("position", _CORE)]
    if isinstance(sheet, LessonFactSheet):
        priorities.append(("played", _CORE))
        if not isinstance(sheet.position.best_move, Unavailable):
            priorities.append(("best", _CORE))
        if not isinstance(sheet.factors, Unavailable):
            priorities.append(("factors", TrimPriority("factors")))
    for line in sheet.lines:
        priorities += _line_priorities(line)
        if isinstance(line, BoardLine) and not isinstance(line.factors, Unavailable):
            priorities.append((f"{line.line_id}:factors", TrimPriority("factors", line.rank)))
    if isinstance(sheet, LessonFactSheet):
        ranks = {line.line_id: line.rank for line in sheet.lines}
        for item in sheet.evidence:
            best_rank = min((ranks[line_id] for line_id in item.line_ids), default=1)
            priority = _CORE if best_rank == 1 else TrimPriority("line", best_rank)
            priorities.append((item.evidence_id, priority))
    return priorities


def _check_fact_ids(sheet: LessonFactSheet | BoardFactSheet) -> None:
    ids = [fact_id for fact_id, _ in _priorities(sheet)]
    if repeated := sorted({fact_id for fact_id in ids if ids.count(fact_id) > 1}):
        raise ValueError(f"Fact IDs repeat: {repeated}")


def trim_priorities(sheet: LessonFactSheet | BoardFactSheet) -> dict[str, TrimPriority]:
    """Every available fact's ID and trim priority, in sheet order."""
    return dict(_priorities(sheet))


def fact_ids(sheet: LessonFactSheet | BoardFactSheet) -> tuple[str, ...]:
    """Every available fact's ID, in sheet order."""
    return tuple(trim_priorities(sheet))


# --- Schema ---------------------------------------------------------------------------


def fact_sheet_schema() -> dict[str, Any]:
    schema = TypeAdapter(FactSheet).json_schema()
    schema["$id"] = "https://github.com/spot64-chess/spot64/schemas/fact-sheet.schema.json"
    return schema


def write_schema(path: Path = SCHEMA_PATH) -> None:
    path.write_text(
        json.dumps(fact_sheet_schema(), indent=2) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    write_schema()
    print(f"Wrote {SCHEMA_PATH}")
