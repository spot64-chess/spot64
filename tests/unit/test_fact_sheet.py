"""fact-sheet/1: one contract for lesson and Analysis Board requests (#401)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import chess
import pytest
from chess_lesson_spec import Diagnosis
from pydantic import TypeAdapter, ValidationError

from spot64.chess.analysis.models import EngineAnalysis
from spot64.explanations.board_lines import (
    BoardLinesFacts,
    build_board_lines_facts,
    scored_legal_lines,
)
from spot64.explanations.fact_sheet import (
    SCHEMA_PATH,
    TRIM_ORDER,
    UNAVAILABLE,
    BoardFactSheet,
    FactSheet,
    LessonFactSheet,
    TrimPriority,
    Unavailable,
    drop_line,
    fact_ids,
    fact_sheet_from_board,
    fact_sheet_from_lesson,
    fact_sheet_schema,
    trim_priorities,
)
from spot64.explanations.facts import (
    UNKNOWN,
    Evaluation,
    EvidenceFacts,
    NarratorFacts,
    UnknownEvaluation,
    build_narrator_facts,
)
from spot64.learning.evidence.models import Evidence

ROOT = Path(__file__).parents[2]
SHEETS: TypeAdapter[LessonFactSheet | BoardFactSheet] = TypeAdapter(FactSheet)


def _lessons() -> list[NarratorFacts]:
    raw = json.loads((ROOT / "benchmarks/narrator/positions.json").read_text(encoding="utf-8"))
    return [
        build_narrator_facts(
            Diagnosis(**item["diagnosis"]),
            [Evidence(**e) for e in item["evidence"]],
            item["fen"],
        )
        for item in raw["positions"]
    ]


def _boards(count: int = 4) -> list[BoardLinesFacts]:
    raw = json.loads(
        (ROOT / "tests/fixtures/analysis_board_lines.json").read_text(encoding="utf-8")
    )
    out = []
    for entry in raw["positions"].values():
        board = chess.Board(entry["fen"])
        analysis = EngineAnalysis.from_search(
            board, config=entry["config"], raw_result=entry["raw_result"]
        )
        out.append(build_board_lines_facts(board, scored_legal_lines(board, analysis)[:count]))
    return out


LESSONS = _lessons()
BOARDS = _boards()


def _expected(evaluation: Evaluation) -> object:
    return UNAVAILABLE if isinstance(evaluation, UnknownEvaluation) else evaluation


def _rebuilt(
    sheet: LessonFactSheet | BoardFactSheet, **fields: Any
) -> LessonFactSheet | BoardFactSheet:
    """Validate ``sheet`` with ``fields`` replaced, as a trimmed request would."""
    return SHEETS.validate_python({**dict(sheet), **fields})


def test_stored_schema_matches_the_models() -> None:
    stored = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert stored == fact_sheet_schema(), (
        "schemas/fact-sheet.schema.json is stale: run "
        "`uv run python -m spot64.explanations.fact_sheet`"
    )


def test_lesson_sheets_keep_every_source_id_and_value() -> None:
    for facts in LESSONS:
        sheet = fact_sheet_from_lesson(facts)
        assert SHEETS.validate_json(sheet.model_dump_json()) == sheet
        assert sheet.evidence == facts.evidence
        assert [(line.line_id, line.rank) for line in sheet.lines] == [
            (line.line_id, rank) for rank, line in enumerate(facts.lines, start=1)
        ]
        for line, source in zip(sheet.lines, facts.lines, strict=True):
            assert line.uci == source.uci
            assert [m.evaluation_after for m in line.moves] == [
                _expected(m.evaluation_after) for m in source.moves
            ]
        position, source_position = sheet.position, facts.position
        assert position.played_move.san == source_position.played_move.san
        assert position.evaluation_before == _expected(source_position.evaluation_before)
        assert position.evaluation_after == _expected(source_position.evaluation_after)
        ids = fact_ids(sheet)
        assert ids[:2] == ("position", "played")
        assert {line.line_id for line in facts.lines} <= set(ids)
        assert {item.evidence_id for item in facts.evidence} <= set(ids)


def test_board_sheets_keep_every_source_id_and_value() -> None:
    for facts in BOARDS:
        sheet = fact_sheet_from_board(facts)
        assert SHEETS.validate_json(sheet.model_dump_json()) == sheet
        assert sheet.position.variant == facts.variant
        for line, source in zip(sheet.lines, facts.lines, strict=True):
            assert (line.line_id, line.rank, line.uci) == (source.line_id, source.rank, source.uci)
            assert line.evaluation == _expected(source.evaluation)
            for field in ("depth", "seldepth", "wdl", "difference_from_best_cp", "factors"):
                value = getattr(source, field)
                assert getattr(line, field) == (UNAVAILABLE if value is None else value), field


def test_missing_engine_values_are_unavailable_and_have_no_fact_id() -> None:
    board = chess.Board("r2q2kr/p3b1pp/1p3p2/1B2Q3/3p2b1/2N1B3/PPP3PP/3R1RK1 b - - 0 19")
    # A search that reported no depth, selective depth or WDL.
    engine = EngineAnalysis.from_search(board, raw_result=[{"pv": ["g4d1"], "score_cp": -427}])
    (line,) = fact_sheet_from_board(
        build_board_lines_facts(board, scored_legal_lines(board, engine))
    ).lines
    dumped = json.loads(line.model_dump_json())
    for field in ("depth", "seldepth", "wdl", "factors"):
        assert dumped[field] == {"status": "unavailable"}, field

    facts = LESSONS[0]
    # No stored search named a best move or scored the position after the mistake.
    position = facts.position.model_copy(
        update={"best_move": None, "best_move_evaluation": UNKNOWN, "evaluation_after": UNKNOWN}
    )
    sheet = fact_sheet_from_lesson(facts.model_copy(update={"position": position}))
    dumped = json.loads(sheet.model_dump_json())["position"]
    for field in ("best_move", "best_move_evaluation", "evaluation_after"):
        assert dumped[field] == {"status": "unavailable"}, field
    assert "best" not in fact_ids(sheet)


def _lesson_with_lines(count: int) -> LessonFactSheet:
    facts = next(facts for facts in LESSONS if len(facts.lines) >= count)
    return fact_sheet_from_lesson(facts)


def test_dropping_a_line_renumbers_nothing() -> None:
    sheet = fact_sheet_from_board(BOARDS[0])
    assert [line.line_id for line in sheet.lines][:3] == ["line-1", "line-2", "line-3"]
    trimmed = drop_line(sheet, "line-2")
    assert [(line.line_id, line.rank) for line in trimmed.lines] == [
        (line.line_id, line.rank) for line in sheet.lines if line.line_id != "line-2"
    ]
    assert trimmed.lines[1].rank == 3
    assert "line-3:1" in fact_ids(trimmed)
    assert not any(fact_id.startswith("line-2") for fact_id in fact_ids(trimmed))


def test_dropping_lesson_lines_keeps_every_kept_reference_resolving() -> None:
    lesson = _lesson_with_lines(3)
    evidence = (
        EvidenceFacts(evidence_id="top", kind="k", claim="c", line_ids=("L1", "L3")),
        EvidenceFacts(evidence_id="lower", kind="k", claim="c", line_ids=("L2", "L3")),
        EvidenceFacts(evidence_id="third", kind="k", claim="c", line_ids=("L3",)),
    )
    sheet = _rebuilt(lesson, evidence=evidence)
    assert isinstance(sheet, LessonFactSheet)
    without_third = drop_line(sheet, "L3")
    assert [(item.evidence_id, item.line_ids) for item in without_third.evidence] == [
        ("top", ("L1",)),
        ("lower", ("L2",)),
    ]
    assert trim_priorities(without_third)["L2"] == TrimPriority("line", 2)
    without_lower = drop_line(without_third, "L2")
    assert [(item.evidence_id, item.line_ids) for item in without_lower.evidence] == [
        ("top", ("L1",))
    ]
    with pytest.raises(ValueError, match="never dropped"):
        drop_line(without_lower, "L1")

    # Every benchmark lesson's evidence cites L1 with lower lines; dropping the
    # lower lines, last first, leaves every sheet valid and L1 untouched.
    for facts in LESSONS:
        sheet = fact_sheet_from_lesson(facts)
        for line in reversed(sheet.lines[1:]):
            sheet = drop_line(sheet, line.line_id)
        assert [line.line_id for line in sheet.lines] == [line.line_id for line in facts.lines[:1]]
        assert all(set(item.line_ids) <= {"L1"} for item in sheet.evidence)


def test_a_sheet_rejects_dangling_and_repeated_references() -> None:
    lesson = _lesson_with_lines(2)
    top, second = lesson.lines[:2]
    cites_second = EvidenceFacts(evidence_id="e2", kind="tactic", claim="c", line_ids=("L2",))
    with pytest.raises(ValidationError, match="cites missing lines"):
        _rebuilt(lesson, lines=(top,), evidence=(cites_second,))
    with pytest.raises(ValidationError, match="top line"):
        _rebuilt(lesson, lines=(second,), evidence=(cites_second,))
    with pytest.raises(ValidationError, match="Line IDs repeat"):
        _rebuilt(lesson, lines=(top, second.model_copy(update={"line_id": top.line_id})))
    named_like_a_line = EvidenceFacts(evidence_id="L1", kind="tactic", claim="c")
    with pytest.raises(ValidationError, match="Fact IDs repeat"):
        _rebuilt(lesson, evidence=(named_like_a_line,))


def test_trim_priorities_follow_the_documented_order() -> None:
    lesson = _lesson_with_lines(2)
    evidence = (
        EvidenceFacts(evidence_id="no-line", kind="k", claim="c"),
        EvidenceFacts(evidence_id="top", kind="k", claim="c", line_ids=("L1", "L2")),
        EvidenceFacts(evidence_id="second", kind="k", claim="c", line_ids=("L2",)),
    )
    priorities = trim_priorities(_rebuilt(lesson, evidence=evidence))
    core = TrimPriority("core")
    assert priorities["position"] == priorities["played"] == priorities["L1"] == core
    assert priorities["no-line"] == priorities["top"] == core
    assert priorities["second"] == priorities["L2"] == TrimPriority("line", 2)
    assert all(priorities[f"L1:{move.ply}"] == core for move in lesson.lines[0].moves)
    if "factors" in priorities:
        assert priorities["factors"] == TrimPriority("factors")

    board = fact_sheet_from_board(BOARDS[0])
    priorities = trim_priorities(board)
    second = board.lines[1]
    assert len(second.moves) > 2
    assert priorities["line-2:2"] == TrimPriority("line", 2)
    assert priorities["line-2:3"] == TrimPriority("line_tail", 2)
    assert all(priorities[f"line-1:{move.ply}"] == core for move in board.lines[0].moves)
    if not isinstance(second.factors, Unavailable):
        assert priorities["line-2:factors"] == TrimPriority("factors", 2)
    sheets: list[LessonFactSheet | BoardFactSheet] = [
        *map(fact_sheet_from_lesson, LESSONS),
        *map(fact_sheet_from_board, BOARDS),
    ]
    for sheet in sheets:
        levels = {priority.level for priority in trim_priorities(sheet).values()}
        assert levels <= {*TRIM_ORDER, "core"}
