"""Generated inputs for the Analysis Board's grammar and slot validators."""

from __future__ import annotations

import json

import chess
import pytest
from chess_lesson_spec import Explanation, ExplanationClaim
from hypothesis import given, note
from hypothesis import strategies as st
from hypothesis.strategies import DataObject

from spot64.explanations.board_lines import (
    BoardLinesFacts,
    board_lines_grounding,
    board_slot_grounding,
    template_board_claims,
)
from spot64.explanations.fact_sheet import fact_sheet_from_board
from spot64.explanations.validator import (
    REJECTION_REASONS,
    GroundedExplanationContext,
    GroundedExplanationValidationError,
    RejectionReason,
    render_slot_text,
    validate_generated_explanation,
)
from spot64.providers.llm.contracts import GeneratedExplanation
from tests.property.profiles import property_settings
from tests.property.strategies import (
    BoardSearch,
    ClaimMutation,
    GroundingPath,
    board_search,
    generated_text,
    invalid_claims,
    offered_slot_claims,
    template_claims,
)


def _grounding(facts: BoardLinesFacts, path: GroundingPath) -> GroundedExplanationContext:
    return board_slot_grounding(facts) if path == "slots" else board_lines_grounding(facts)


def _with_claim(claim: ExplanationClaim) -> GeneratedExplanation:
    return GeneratedExplanation(claims=(claim,))


def check_template_claims(facts: BoardLinesFacts) -> None:
    validate_generated_explanation(
        template_board_claims(fact_sheet_from_board(facts)), board_lines_grounding(facts)
    )


def check_accepted_lines(
    facts: BoardLinesFacts,
    path: GroundingPath,
    claim: ExplanationClaim,
    *,
    must_accept: bool = False,
) -> None:
    context = _grounding(facts, path)
    try:
        accepted = validate_generated_explanation(_with_claim(claim), context)
    except GroundedExplanationValidationError:
        if must_accept:
            raise
        return

    for accepted_claim in accepted.claims:
        # The generated text names a move, so an accepted claim must carry a replay.
        cited = accepted_claim.line
        assert cited
        replay = chess.Board(context.fen)
        for uci in cited:
            assert replay.push_uci(uci)
        assert any(
            line[: len(cited)] == cited
            for line in context.verified_lines[accepted_claim.evidence_ref]
        )


def check_invalid_claim(facts: BoardLinesFacts, mutation: ClaimMutation) -> None:
    context = _grounding(facts, mutation.path)
    with pytest.raises(GroundedExplanationValidationError) as error:
        validate_generated_explanation(_with_claim(mutation.claim), context)
    assert error.value.reason == mutation.reason


def _outcome(
    generated: GeneratedExplanation, context: GroundedExplanationContext
) -> Explanation | RejectionReason:
    try:
        accepted = validate_generated_explanation(generated, context)
    except GroundedExplanationValidationError as error:
        assert error.reason in REJECTION_REASONS
        return error.reason
    assert isinstance(accepted, Explanation)
    return accepted


def check_totality(facts: BoardLinesFacts, path: GroundingPath, claim: ExplanationClaim) -> None:
    context = _grounding(facts, path)
    generated = _with_claim(claim)
    assert _outcome(generated, context) == _outcome(generated, context)


def check_first_slot_san(facts: BoardLinesFacts) -> None:
    context = board_slot_grounding(facts)
    catalogue = context.slots
    assert catalogue is not None
    board = chess.Board(context.fen)
    separator = "." if board.turn == chess.WHITE else "..."
    for line in facts.lines:
        move = chess.Move.from_uci(line.uci[0])
        expected = f"{board.fullmove_number}{separator}{board.san(move)}"
        assert render_slot_text(f"{{first:{line.line_id}}}", catalogue, line.line_id) == expected


def _note_case(
    family: str,
    search: BoardSearch,
    *,
    expected: str,
    path: GroundingPath | None = None,
    claim: ExplanationClaim | None = None,
) -> None:
    case: dict[str, object] = {
        "property": family,
        "name": "shrunk-example",
        "fen": search.fen,
        "lines": search.lines,
        "expected": expected,
    }
    if path is not None:
        case["path"] = path
    if claim is not None:
        case["claim"] = claim.model_dump(mode="json")
    note(json.dumps(case))


# max_examples: 100 in ci, 1,000 in explore. Check every template claim in the search.
@property_settings()
@given(search=board_search())
def test_template_claims_validate(search: BoardSearch) -> None:
    facts = search.facts()
    _note_case("template_claims", search, expected="accepted")
    try:
        check_template_claims(facts)
    except GroundedExplanationValidationError:
        note(template_board_claims(fact_sheet_from_board(facts)).model_dump_json())
        raise


# max_examples: 100 in ci, 1,000 in explore. Exercise both paths per search.
@property_settings()
@given(search=board_search(), data=st.data())
def test_accepted_lines_replay(search: BoardSearch, data: DataObject) -> None:
    facts = search.facts()
    catalogue = board_slot_grounding(facts).slots
    assert catalogue is not None
    grammar = data.draw(template_claims(facts), label="template claim")
    slotted = data.draw(offered_slot_claims(catalogue), label="offered slot claim")
    cases: tuple[tuple[GroundingPath, ExplanationClaim], ...] = (
        ("grammar", grammar),
        ("slots", slotted),
    )
    for path, claim in cases:
        must_accept = path == "slots"
        _note_case(
            "accepted_lines",
            search,
            expected="accepted_prefix" if must_accept else "legal_prefix",
            path=path,
            claim=claim,
        )
        check_accepted_lines(facts, path, claim, must_accept=must_accept)


# max_examples: 100 in ci, 1,000 in explore. Every mutation is tried per search.
@property_settings()
@given(search=board_search(min_lines=2), data=st.data())
def test_invalid_claims_have_exact_reasons(search: BoardSearch, data: DataObject) -> None:
    facts = search.facts()
    catalogue = board_slot_grounding(facts).slots
    assert catalogue is not None
    for mutation in data.draw(invalid_claims(facts, catalogue), label="controlled mutations"):
        _note_case(
            "invalid_claims",
            search,
            expected=mutation.reason,
            path=mutation.path,
            claim=mutation.claim,
        )
        check_invalid_claim(facts, mutation)


# max_examples: 100 in ci, 1,000 in explore. Try each text twice on each path.
@property_settings()
@given(search=board_search(), text=generated_text(), data=st.data())
def test_validator_is_total_and_deterministic(
    search: BoardSearch, text: str, data: DataObject
) -> None:
    facts = search.facts()
    ref = data.draw(st.sampled_from([line.line_id for line in facts.lines]), label="evidence item")
    claim = ExplanationClaim(text=text, evidence_ref=ref, disclosure_level=1)
    for path in ("grammar", "slots"):
        _note_case("totality", search, expected="stable_outcome", path=path, claim=claim)
        check_totality(facts, path, claim)


# max_examples: 100 in ci, 1,000 in explore. Compare every candidate's first slot.
@property_settings()
@given(search=board_search())
def test_first_slot_uses_numbered_san(search: BoardSearch) -> None:
    _note_case("first_slot_san", search, expected="numbered_san")
    check_first_slot_san(search.facts())
