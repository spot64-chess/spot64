"""Narrator requests within their provider's prompt budget (#401).

A request over its budget loses optional facts in ``TRIM_ORDER``, then its
lowest-ranked sentences; one still over it is refused before dispatch.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import chess
import pytest
from chess_lesson_spec import Diagnosis, Explanation, ExplanationClaim

from spot64.chess.analysis.models import EngineAnalysis
from spot64.explanations import assembly
from spot64.explanations.assembly import (
    ExplanationOutcome,
    _BudgetedProvider,
    _explanation_request,
    _grounding_context,
    _lesson_frame_request,
    narrator_counts,
    resolve_explanation,
)
from spot64.explanations.board_lines import (
    BoardLinesFacts,
    _candidate_menus,
    _candidate_options,
    _candidate_request,
    _template_sentence_claim,
    board_slot_catalogue,
    build_board_lines_facts,
    resolve_board_lines_explanation,
    scored_legal_lines,
    template_board_claims,
    template_board_explanation,
)
from spot64.explanations.fact_sheet import (
    PROMPT_CLAUSE_PLIES,
    LessonFactSheet,
    fact_ids,
    fact_sheet_from_board,
    fact_sheet_from_lesson,
    trimmed_sheets,
    verified_lines_by_evidence,
)
from spot64.explanations.facts import Unavailable, build_narrator_facts
from spot64.explanations.lesson_frames import lesson_frame_menus
from spot64.explanations.request_budget import estimated_prompt_tokens
from spot64.explanations.slots import lesson_slot_catalogue
from spot64.explanations.validator import (
    GroundedExplanationValidationError,
    validate_generated_explanation,
)
from spot64.learning.evidence.models import Evidence
from spot64.providers.llm import ExplanationRequest, LLMProviderError
from spot64.providers.llm.contracts import FrameChoiceRequest, GeneratedExplanation

ROOT = Path(__file__).parents[2]
POSITIONS = json.loads((ROOT / "benchmarks/narrator/positions.json").read_text(encoding="utf-8"))
BOARD = json.loads((ROOT / "tests/fixtures/analysis_board_lines.json").read_text(encoding="utf-8"))
MODEL = "ollama/budget-test"


@dataclass(frozen=True)
class _Lesson:
    name: str
    diagnosis: Diagnosis
    evidence: list[Evidence]
    fen: str

    @property
    def sheet(self) -> LessonFactSheet:
        return fact_sheet_from_lesson(build_narrator_facts(self.diagnosis, self.evidence, self.fen))


LESSONS = [
    _Lesson(
        item["position_id"],
        Diagnosis(**item["diagnosis"]),
        [Evidence(**e) for e in item["evidence"]],
        item["fen"],
    )
    for item in POSITIONS["positions"]
]


def _board(name: str, count: int = 4) -> BoardLinesFacts:
    entry = BOARD["positions"][name]
    board = chess.Board(entry["fen"])
    analysis = EngineAnalysis.from_search(
        board, config=entry["config"], raw_result=entry["raw_result"]
    )
    return build_board_lines_facts(board, scored_legal_lines(board, analysis)[:count])


def _lesson_with_lines_and_factors() -> _Lesson:
    return next(
        lesson
        for lesson in LESSONS
        if len(lesson.sheet.lines) >= 3 and not isinstance(lesson.sheet.factors, Unavailable)
    )


@dataclass
class _Model:
    """A provider with a prompt budget that records every request it is sent."""

    prompt_token_budget: int
    model_identity: str = MODEL
    requests: list[ExplanationRequest | FrameChoiceRequest] = field(default_factory=list)

    async def generate(self, request: ExplanationRequest) -> GeneratedExplanation:
        self.requests.append(request)
        if not request.claim_text_choices:
            raise LLMProviderError("this model only picks offered wordings")
        # Pick the plain fact wording of every offered candidate.
        refs = [
            line.split('"')[1]
            for line in request.messages[1].content.splitlines()
            if line.startswith("evidence_ref ")
        ]
        claims = tuple(
            ExplanationClaim(text="{fact:" + ref + "}", evidence_ref=ref, disclosure_level=1)
            for ref in refs
        )
        return GeneratedExplanation(claims=claims)

    async def choose_frames(self, request: FrameChoiceRequest) -> object:
        self.requests.append(request)
        return {"frames": [request.frame_ids[0]], "opener": None}


def test_every_trimmed_sheet_keeps_every_reference_resolving() -> None:
    for lesson in LESSONS:
        sheets = list(trimmed_sheets(lesson.sheet))
        for sheet in sheets:
            ids = set(fact_ids(sheet))
            catalogue = lesson_slot_catalogue(sheet)
            for item in sheet.evidence:
                for slot in catalogue.slots_for(item.evidence_id).values():
                    assert slot.fact_id in ids, (lesson.name, slot.name)
            uci = {line.uci for line in sheet.lines}
            for lines in verified_lines_by_evidence(sheet).values():
                assert set(lines) <= uci, lesson.name
        menus = list(lesson_frame_menus(lesson.diagnosis, lesson.evidence, lesson.fen))
        # One menu per trimmed sheet, then the last sheet's menu with fewer sentences.
        for index, menu in enumerate(menus):
            ids = set(fact_ids(sheets[min(index, len(sheets) - 1)]))
            for offer in menu.frames:
                assert set(offer.fact_ids) <= ids, (lesson.name, offer.text)

    for name in BOARD["positions"]:
        facts = _board(name)
        originals = [_template_sentence_claim(c) for c in template_board_explanation(facts).claims]
        for board in trimmed_sheets(fact_sheet_from_board(facts)):
            board_ids = set(fact_ids(board))
            board_catalogue = board_slot_catalogue(board)
            for board_line in board.lines:
                for slot in board_catalogue.slots_for(board_line.line_id).values():
                    assert slot.fact_id in board_ids, (name, slot.name)
            by_id = {board_line.line_id: board_line for board_line in board.lines}
            for ref, wordings in _candidate_options(board, originals, "coach").items():
                for wording in wordings.values():
                    assert wording.claim.line == by_id[ref].uci[: len(wording.claim.line)]


def test_trimming_drops_facts_in_the_documented_order() -> None:
    lesson = _lesson_with_lines_and_factors()
    full = lesson.sheet
    first, *rest = list(trimmed_sheets(full))[1:]
    assert isinstance(first.factors, Unavailable)
    assert first.lines == full.lines
    lower = sorted((line for line in full.lines if line.rank > 1), key=lambda line: -line.rank)
    cut = [line for line in lower if len(line.moves) > PROMPT_CLAUSE_PLIES]
    for sheet, line in zip(rest, cut, strict=False):
        (trimmed,) = [other for other in sheet.lines if other.line_id == line.line_id]
        assert len(trimmed.moves) == PROMPT_CLAUSE_PLIES
        assert trimmed.full_plies == (line.full_plies or len(line.uci))
    last = rest[-1]
    assert [line.line_id for line in last.lines] == [full.lines[0].line_id]
    assert last.lines[0] == full.lines[0]
    assert last.position == full.position


def test_trimming_is_deterministic() -> None:
    def requests() -> list[str]:
        out = []
        for lesson in LESSONS[:10]:
            for sheet in trimmed_sheets(lesson.sheet):
                out.append(_explanation_request(sheet, "coach").model_dump_json())
            for menu in lesson_frame_menus(lesson.diagnosis, lesson.evidence, lesson.fen):
                out.append(_lesson_frame_request(menu, "coach").model_dump_json())
        facts = _board("start")
        originals = [_template_sentence_claim(c) for c in template_board_explanation(facts).claims]
        for options in _candidate_menus(fact_sheet_from_board(facts), originals, "coach"):
            out.append(_candidate_request(options, "coach").model_dump_json())
        return out

    assert requests() == requests()


@pytest.mark.asyncio
async def test_an_oversized_hosted_lesson_request_is_trimmed_to_its_budget() -> None:
    lesson = _lesson_with_lines_and_factors()
    requests = [_explanation_request(sheet, "coach") for sheet in trimmed_sheets(lesson.sheet)]
    # Room for the request without factors and the last line's tail, not the full one.
    budget = estimated_prompt_tokens(requests[2])
    assert budget < estimated_prompt_tokens(requests[0])
    model = _Model(budget)
    explanation, outcome = await assembly._attempt_grounded_generation(
        model,
        lesson.diagnosis,
        lesson.evidence,
        lesson.fen,
        Explanation(text="Built-in."),
        "coach",
    )
    (sent,) = model.requests
    assert isinstance(sent, ExplanationRequest)
    assert estimated_prompt_tokens(sent) <= budget
    # The most complete request within the budget.
    assert sent == next(r for r in requests if estimated_prompt_tokens(r) <= budget)
    assert "{factor:" not in sent.messages[1].content
    assert (explanation.text, outcome.kind) == ("Built-in.", "provider_error")


@pytest.mark.asyncio
async def test_an_oversized_lesson_menu_is_trimmed_to_its_budget() -> None:
    lesson = _lesson_with_lines_and_factors()
    menus = list(lesson_frame_menus(lesson.diagnosis, lesson.evidence, lesson.fen))
    sizes = [estimated_prompt_tokens(_lesson_frame_request(menu, "coach")) for menu in menus]
    budget = sizes[-2]
    assert budget < sizes[0]
    model = _Model(budget)
    _, outcome = await assembly._attempt_frame_choice(
        model,
        lesson.diagnosis,
        lesson.evidence,
        lesson.fen,
        Explanation(text="Built-in."),
        "coach",
        None,
    )
    (sent,) = model.requests
    assert isinstance(sent, FrameChoiceRequest)
    assert estimated_prompt_tokens(sent) <= budget
    assert len(sent.frame_ids) < len(menus[0].frames)
    assert outcome == ExplanationOutcome("accepted", MODEL)


@pytest.mark.asyncio
async def test_an_oversized_board_request_withholds_lower_candidates() -> None:
    facts = _board("start", 4)
    originals = [_template_sentence_claim(c) for c in template_board_explanation(facts).claims]
    menus = list(_candidate_menus(fact_sheet_from_board(facts), originals, "coach"))
    top_only = next(menu for menu in menus if list(menu) == ["line-1"])
    budget = estimated_prompt_tokens(_candidate_request(top_only, "coach"))
    model = _Model(budget)
    resolved = await resolve_board_lines_explanation(
        facts, local_provider=model, environment={}, voice="coach"
    )
    (sent,) = model.requests
    assert sent == _candidate_request(top_only, "coach")
    assert resolved.outcome == ExplanationOutcome("accepted", MODEL)
    assert (resolved.source, resolved.fallback_reason) == ("mixed", "request_too_large")
    template = template_board_explanation(facts)
    assert resolved.explanation.claims[1:] == template.claims[1:]


@pytest.mark.asyncio
async def test_a_request_still_over_its_budget_is_refused_before_dispatch() -> None:
    lesson = LESSONS[0]
    before = narrator_counts()["lesson"]
    model = _Model(50)
    explanation, outcome = await resolve_explanation(
        lesson.diagnosis, lesson.evidence, lesson.fen, local_provider=model, environment={}
    )
    assert model.requests == []
    assert outcome == ExplanationOutcome("not_attempted", MODEL, "request_too_large")
    assert explanation.text == explanation.deterministic_text
    after = narrator_counts()["lesson"]
    assert after.attempts == before.attempts
    assert after.not_attempted_by_reason["request_too_large"] == (
        before.not_attempted_by_reason.get("request_too_large", 0) + 1
    )

    hosted = _BudgetedProvider(model, 30, None)
    _, outcome = await assembly._attempt_grounded_generation(
        hosted, lesson.diagnosis, lesson.evidence, lesson.fen, Explanation(text="Built-in.")
    )
    assert model.requests == []
    assert outcome == ExplanationOutcome("not_attempted", MODEL, "request_too_large")

    facts = _board("start", 4)
    resolved = await resolve_board_lines_explanation(facts, local_provider=model, environment={})
    assert model.requests == []
    assert resolved.outcome == ExplanationOutcome("not_attempted", MODEL, "request_too_large")
    assert (resolved.source, resolved.fallback_reason) == ("template", "request_too_large")
    assert resolved.explanation == template_board_explanation(facts)


def test_a_trimmed_fact_is_unavailable_and_cannot_be_cited() -> None:
    lesson = _lesson_with_lines_and_factors()
    full = lesson.sheet
    *_, last = trimmed_sheets(full)
    assert isinstance(last.factors, Unavailable)
    context = _grounding_context(last, lesson.evidence, lesson.fen)
    item = last.evidence[0].evidence_id
    full_slots = lesson_slot_catalogue(full).slots_for(item)
    dropped = next(line for line in full.lines if line.rank > 1)
    factor = next(name for name in full_slots if name.startswith("factor:"))
    for name in (f"line:{dropped.line_id}", factor):
        claim = ExplanationClaim(
            text=f"You played {{played}}; see {{{name}}}.", evidence_ref=item, disclosure_level=1
        )
        with pytest.raises(GroundedExplanationValidationError) as raised:
            validate_generated_explanation(GeneratedExplanation(claims=(claim,)), context)
        assert raised.value.reason in {"unknown_slot", "slot_not_in_evidence"}, name


def test_a_cut_board_line_states_nothing_about_its_whole_line() -> None:
    sheet = fact_sheet_from_board(_board("scholar_mate_in_one", 4))
    longest = max((line for line in sheet.lines if line.rank > 1), key=lambda line: len(line.uci))
    assert len(longest.uci) > PROMPT_CLAUSE_PLIES
    cut = next(
        trimmed
        for trimmed in trimmed_sheets(sheet)
        if any(line.full_plies for line in trimmed.lines if line.line_id == longest.line_id)
    )
    slots = board_slot_catalogue(cut).slots_for(longest.line_id)
    whole = ("outcome:", "balance:", "checks:", "end:")
    assert not [name for name in slots if name.startswith(whole)]
    full_slots = board_slot_catalogue(sheet).slots_for(longest.line_id)
    assert [name for name in full_slots if name.startswith(whole)]
    claims = template_board_claims(sheet).claims
    originals = [_template_sentence_claim(claim) for claim in claims]
    options = _candidate_options(cut, originals, "coach")
    for wording in options.get(longest.line_id, {}).values():
        assert len(wording.claim.line) <= PROMPT_CLAUSE_PLIES
