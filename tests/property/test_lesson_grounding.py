"""Ground lesson claims against composed evidence, slots and search provenance."""

from __future__ import annotations

import asyncio
import dataclasses
import re

import chess
import pytest
from chess_lesson_spec import Diagnosis, Explanation, ExplanationClaim
from hypothesis import given
from hypothesis import strategies as st
from hypothesis.strategies import DataObject

from spot64.explanations.assembly import grounding_context_for
from spot64.explanations.citations import supports_lesson_replay
from spot64.explanations.templates.provider import (
    ACCEPTED_MOVES_FIELD,
    TemplateExplanationProvider,
    better_move_sentences,
    name_stored_moves,
)
from spot64.explanations.validator import (
    REJECTION_REASONS,
    GroundedExplanationContext,
    GroundedExplanationValidationError,
    RejectionReason,
    validate_generated_explanation,
)
from spot64.providers.llm.contracts import GeneratedExplanation
from tests.property.profiles import property_settings
from tests.property.strategies import (
    LessonSearch,
    allowed_mate_search,
    generated_text,
    lesson_search,
    motif_search,
)
from tests.property.test_evidence_composition import compose, note_case

_ALLOWED_MATE = "threat_processing.allowed_mate"
_LESSON_SEARCHES = st.one_of(
    lesson_search(different_best=True),
    allowed_mate_search(),
    motif_search("tactics.back_rank"),
    motif_search("tactics.skewer"),
    motif_search("tactics.discovered_attack"),
)


def lesson_context(search: LessonSearch) -> GroundedExplanationContext:
    # Stable aliases keep failure notes replayable. The evidence, its source
    # IDs and the slot catalogue still come from the real lesson path.
    evidence = [
        item.model_copy(update={"evidence_id": f"evidence-{index}"})
        for index, item in enumerate(compose(search))
    ]
    # The facts builder needs a seeded taxonomy code even for a raw engine
    # sample without a diagnosis. No claim here assumes that this code fired.
    diagnosis = Diagnosis(
        primary="calculation.stopped_too_early",
        confidence=0,
        evidence_refs=[item.evidence_id for item in evidence],
    )
    return grounding_context_for(diagnosis, evidence, search.fen)


def _assert_replay(
    claim: ExplanationClaim, context: GroundedExplanationContext, search: LessonSearch
) -> None:
    if not claim.line:
        return
    board = chess.Board(context.fen)
    for uci in claim.line:
        move = chess.Move.from_uci(uci)
        assert move in board.legal_moves
        board.push(move)
    assert any(
        line[: len(claim.line)] == claim.line for line in context.verified_lines[claim.evidence_ref]
    )
    # Check the original searches independently of the validator's merged and
    # possibly shortened display line. Only reply/focused searches need a lead-in.
    saved = [tuple(search.fast[0]["pv"])]
    saved.extend(tuple(entry["pv"]) for entry in search.mate_source or [])
    saved.extend((search.played, *entry["pv"]) for entry in search.reply[:1] + search.focused)
    assert any(line[: len(claim.line)] == claim.line for line in saved)


def check_lesson_replay(
    search: LessonSearch,
    context: GroundedExplanationContext,
    claim: ExplanationClaim,
    *,
    must_accept: bool,
) -> None:
    try:
        explanation = validate_generated_explanation(GeneratedExplanation(claims=(claim,)), context)
    except GroundedExplanationValidationError:
        if must_accept:
            raise
        return
    for accepted in explanation.claims:
        assert accepted.line, "A claim naming an offered line should have a replay"
        _assert_replay(accepted, context, search)


def check_invalid_lesson_claim(
    context: GroundedExplanationContext, claim: ExplanationClaim, expected: RejectionReason
) -> None:
    with pytest.raises(GroundedExplanationValidationError) as error:
        validate_generated_explanation(GeneratedExplanation(claims=(claim,)), context)
    assert error.value.reason == expected


def check_lesson_totality(context: GroundedExplanationContext, claim: ExplanationClaim) -> None:
    generated = GeneratedExplanation(claims=(claim,))

    def outcome() -> Explanation | RejectionReason:
        try:
            accepted = validate_generated_explanation(generated, context)
        except GroundedExplanationValidationError as error:
            assert error.reason in REJECTION_REASONS
            return error.reason
        assert isinstance(accepted, Explanation)
        return accepted

    assert outcome() == outcome()


# Saved-lesson replay checks a code-written lesson sentence against its saved
# line and stated scores. The grammar reads model-written prose and rejects any
# chess word no rule checks. Built-in lessons never take the grammar path, so the
# two may differ; each built-in sentence's grammar verdict is pinned with why.
_TEMPLATE_GRAMMAR: dict[str, RejectionReason | None] = {
    "After ": None,
    # No rule reads what a move threatens. The template names the first move of
    # the saved mating line, and replay checks that line.
    "The threat starts with ": "unrecognised_claim",
    # No rule compares a move with the best move (#348). The template names the
    # saved search's first move, and replay recognises exactly that sentence.
    "A better move was ": "unrecognised_claim",
    # Advice, not a fact: replay finds no score in it to check, while the
    # grammar reads "safe" as a king-safety claim no rule checks.
    "Look for a move that keeps your king safe.": "unrecognised_claim",
}
_SENTENCE_END = re.compile(r"(?<=\.)\s+")


def check_template_grammar(context: GroundedExplanationContext, claim: ExplanationClaim) -> None:
    grammar = dataclasses.replace(context, slots=None)
    for sentence in _SENTENCE_END.split(claim.text):
        form = next((form for form in _TEMPLATE_GRAMMAR if sentence.startswith(form)), None)
        assert form is not None, f"Pin the grammar verdict of new template text: {sentence!r}"
        single = GeneratedExplanation(claims=(claim.model_copy(update={"text": sentence}),))
        try:
            validate_generated_explanation(single, grammar)
        except GroundedExplanationValidationError as error:
            assert (sentence, error.reason) == (sentence, _TEMPLATE_GRAMMAR[form])
        else:
            assert (sentence, None) == (sentence, _TEMPLATE_GRAMMAR[form])


async def check_lesson_template(search: LessonSearch, *, better: bool = False) -> None:
    evidence = compose(search)
    mate = next(item for item in evidence if item.payload.get("blunder_type") == "allowed_mate")
    payload = dict(mate.payload)
    if better and (candidates := better_move_sentences(payload)):
        # The lesson builder records the retry's accepted moves before wording.
        payload[ACCEPTED_MOVES_FIELD] = [candidates[0][0]]
    mate = mate.model_copy(update={"payload": payload})
    evidence = [mate if item.evidence_id == mate.evidence_id else item for item in evidence]
    diagnosis = Diagnosis(primary=_ALLOWED_MATE, confidence=1.0, evidence_refs=[mate.evidence_id])
    template = await TemplateExplanationProvider().explain(diagnosis, evidence)
    # Other built-in lesson templates supply prose only. The mate template has
    # structured claims in the stored lesson, not model-facing slot markup.
    assert template.claims
    context = grounding_context_for(diagnosis, evidence, search.fen)
    for claim in template.claims:
        assert claim.line
        _assert_replay(claim, context, search)
        assert supports_lesson_replay(
            context.citations[claim.evidence_ref],
            chess.Board(search.fen),
            mate,
            claim.line,
            text=claim.text,
            summary=template.text,
        )
        assert name_stored_moves(claim.text, (mate.payload,)) == claim.text
        check_template_grammar(context, claim)
    assert name_stored_moves(template.text, (mate.payload,)) == template.text


def _claim(ref: str, text: str, line: tuple[str, ...] = ()) -> ExplanationClaim:
    return ExplanationClaim(text=text, evidence_ref=ref, line=line, disclosure_level=1)


def _note_claim(family: str, search: LessonSearch, claim: ExplanationClaim, expected: str) -> None:
    note_case(family, search, expected=expected, claim=claim.model_dump(mode="json"))


# max_examples: 100 in ci, 1,000 in explore. Exercise a known-accepted fast
# move and a catalogue variation, which may have ambiguous search provenance.
@property_settings()
@given(search=_LESSON_SEARCHES, data=st.data())
def test_accepted_lesson_lines_replay(search: LessonSearch, data: DataObject) -> None:
    context = lesson_context(search)
    assert context.slots is not None
    ref = data.draw(st.sampled_from(tuple(context.slots.by_evidence)))
    best = _claim(ref, "{best}.")
    _note_claim("lesson_replay", search, best, "accepted_prefix")
    check_lesson_replay(search, context, best, must_accept=True)
    choices = [name for name in context.slots.slots_for(ref) if name.startswith("line:")]
    line = data.draw(st.sampled_from(choices))
    variation = _claim(ref, f"{{{line}}}.")
    _note_claim("lesson_replay", search, variation, "legal_prefix")
    check_lesson_replay(search, context, variation, must_accept=False)


# max_examples: 100 in ci, 1,000 in explore. Exercise all applicable mutations
# per search (ownership and off-variation moves depend on the catalogue).
@property_settings()
@given(search=_LESSON_SEARCHES, data=st.data())
def test_invalid_lesson_claims_have_exact_reasons(search: LessonSearch, data: DataObject) -> None:
    context = lesson_context(search)
    assert context.slots is not None
    ref = data.draw(st.sampled_from(tuple(context.slots.by_evidence)))
    board = chess.Board(search.fen)
    variants: list[tuple[ExplanationClaim, RejectionReason]] = [
        (_claim(ref, "{best}.", ("not-uci",)), "malformed_line_move"),
        (_claim(ref, "{best}.", ("0000",)), "illegal_line_move"),
        (_claim(ref, "{unknown}."), "unknown_slot"),
    ]
    verified_first = {line[0] for line in context.verified_lines.get(ref, ())}
    if alternatives := [move for move in board.legal_moves if move.uci() not in verified_first]:
        other = data.draw(st.sampled_from(alternatives))
        variants.append((_claim(ref, "{best}.", (other.uci(),)), "unverified_line"))
        for token in (other.uci(), board.san(other), chess.square_name(other.to_square)):
            variants.append((_claim(ref, f"You played {token}."), "chess_token_outside_slot"))
    foreign_slots = sorted(context.slots.names() - context.slots.slots_for(ref).keys())
    if foreign_slots:
        foreign = data.draw(st.sampled_from(foreign_slots))
        variants.append((_claim(ref, f"{{{foreign}}}."), "slot_not_in_evidence"))
    for claim, reason in variants:
        _note_claim("lesson_invalid", search, claim, reason)
        check_invalid_lesson_claim(context, claim, reason)


# max_examples: 100 in ci, 1,000 in explore. Mix arbitrary text with actual
# lesson slots so the validator sees both rejected and accepted outcomes.
@property_settings()
@given(search=_LESSON_SEARCHES, text=generated_text(), data=st.data())
def test_lesson_validator_is_total_and_deterministic(
    search: LessonSearch, text: str, data: DataObject
) -> None:
    context = lesson_context(search)
    assert context.slots is not None
    ref = data.draw(st.sampled_from(tuple(context.slots.by_evidence)))
    claim = _claim(ref, data.draw(st.sampled_from((text, "{best}.", "You played {played}."))))
    _note_claim("lesson_totality", search, claim, "stable_outcome")
    check_lesson_totality(context, claim)


# max_examples: 100 in ci, 1,000 in explore. Vary move counters, side to move
# and whether the retry accepts a better move the template can name.
@property_settings()
@given(search=allowed_mate_search(), better=st.booleans())
def test_code_written_mate_lesson_claim_replays(search: LessonSearch, better: bool) -> None:
    note_case("lesson_template", search, expected="saved_replay_and_text", better=better)
    asyncio.run(check_lesson_template(search, better=better))
