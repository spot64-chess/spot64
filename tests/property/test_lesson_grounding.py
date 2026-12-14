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
from spot64.explanations.lesson_sentence_proofs import sentence_ranges
from spot64.explanations.templates.provider import (
    ACCEPTED_MOVES_FIELD,
    HANGING_PIECE_ADVICE,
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
    TEMPLATE_CODES,
    LessonSearch,
    allowed_mate_search,
    generated_text,
    lesson_search,
    motif_search,
    template_search,
)
from tests.property.test_evidence_composition import (
    PLAYER,
    compose,
    detector_for,
    note_case,
    opportunity_for,
)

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
# Each form matches one whole sentence of a trusted code's template.
_MOVE = r"\S+"
_PIECE_ON = r"\w+ on [a-h][1-8]"
_TEMPLATE_GRAMMAR: dict[str, RejectionReason | None] = {
    # Allowed mate.
    rf"After {_MOVE}, you allow the opponent a forced mate in \d+\.": None,
    # No rule reads what a move threatens. The template names the first move of
    # the saved mating line, and replay checks that line.
    rf"The threat starts with {_MOVE}\.": "unrecognised_claim",
    # Evidence saved without before_fen names the whole mating line instead.
    rf"The engine's mating line is: {_MOVE}(?: {_MOVE})*\.": None,
    # Allowed mate, hanging piece and missed direct threat. No rule compares a
    # move with the best move (#348). The template names the saved search's
    # first move, and replay recognises exactly that sentence.
    rf"A better move was {_MOVE}\.": "unrecognised_claim",
    # Advice, not a fact: replay finds no score in it to check, while the
    # grammar reads "safe" as a king-safety claim no rule checks.
    r"Look for a move that keeps your king safe\.": "unrecognised_claim",
    # Missed check.
    rf"You played {_MOVE}\.": None,
    # No rule reads "it" as the move named before the colon, so the grammar
    # cannot tie "gives check" to a move. Replay checks the saved first move.
    rf"Look for {_MOVE} instead: it gives check and your opponent has to answer it\.": (
        "unrecognised_claim"
    ),
    # Missed capture.
    rf"Instead of {_MOVE}, {_MOVE} captures the {_PIECE_ON}\.": None,
    # Missed direct threat. No rule reads "can play", a move the opponent may
    # make rather than one played. Replay checks the saved reply line.
    rf"After {_MOVE}, your opponent can play {_MOVE} to capture your {_PIECE_ON}\.": (
        "unrecognised_claim"
    ),
    # Hanging piece.
    rf"After {_MOVE}, your opponent can take your {_PIECE_ON} and come out ahead after "
    r"the captures\.": None,
    re.escape(HANGING_PIECE_ADVICE): None,
    # Knight fork. "it attacks ..." names no attacker, so no fact proves the
    # attack. Replay checks the fork from the saved fast line.
    rf"Playing {_MOVE} (?:forks \w+ pieces|makes a fork) on [a-h][1-8]: it attacks "
    rf"{_PIECE_ON}(?:, {_PIECE_ON})*, but you played {_MOVE} instead\.": "threat_not_supported",
}


def check_template_grammar(context: GroundedExplanationContext, claim: ExplanationClaim) -> None:
    """Pin each sentence's verdict, split at the boundaries saved replay uses."""
    grammar = dataclasses.replace(context, slots=None)
    for start, end in sentence_ranges(claim.text):
        sentence = claim.text[start:end]
        forms = [form for form in _TEMPLATE_GRAMMAR if re.fullmatch(form, sentence)]
        assert len(forms) == 1, f"Pin the grammar verdict of new template text: {sentence!r}"
        single = GeneratedExplanation(claims=(claim.model_copy(update={"text": sentence}),))
        try:
            validate_generated_explanation(single, grammar)
        except GroundedExplanationValidationError as error:
            assert (sentence, error.reason) == (sentence, _TEMPLATE_GRAMMAR[forms[0]])
        else:
            assert (sentence, None) == (sentence, _TEMPLATE_GRAMMAR[forms[0]])


async def check_bare_template(
    search: LessonSearch, code: str, *, better: bool, legacy: bool = False
) -> None:
    """A template with prose only, replayed sentence by sentence.

    That is every trusted template except allowed mate, and allowed mate too
    for ``legacy`` evidence, saved before the composer recorded ``before_fen``.
    """
    evidence = compose(search)
    opportunity = opportunity_for(search, 0.0, -search.swing_cp / 100)
    (candidate, *_) = await detector_for(code).detect(opportunity, evidence, PLAYER)
    matched = next(item for item in evidence if item.evidence_id == candidate.evidence_ids[0])
    payload = dict(matched.payload)
    if legacy:
        del payload["before_fen"]
    if better and (candidates := better_move_sentences(payload)):
        payload[ACCEPTED_MOVES_FIELD] = [candidates[0][0]]
    matched = matched.model_copy(update={"payload": payload})
    evidence = [matched if item.evidence_id == matched.evidence_id else item for item in evidence]
    diagnosis = Diagnosis(primary=code, confidence=1.0, evidence_refs=[matched.evidence_id])
    template = await TemplateExplanationProvider().explain(diagnosis, evidence)
    assert not template.claims
    context = grounding_context_for(diagnosis, evidence, search.fen)
    check_template_grammar(context, _claim(matched.evidence_id, template.text))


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


# max_examples: 20 per code in ci, 200 in explore. Vary side to move, move
# number and whether the retry accepts a better move the template can name.
@pytest.mark.parametrize("code", TEMPLATE_CODES)
@property_settings(max_examples_percent=20)
@given(data=st.data(), better=st.booleans())
def test_built_in_lesson_sentences_have_pinned_grammar_verdicts(
    code: str, data: DataObject, better: bool
) -> None:
    search = data.draw(template_search(code))
    note_case("template_grammar", search, expected="pinned_verdicts", code=code, better=better)
    asyncio.run(check_bare_template(search, code, better=better))


# max_examples: 20 in ci, 200 in explore. Older saved mate evidence has no
# before_fen, so the template names the whole mating line and has no claims.
@property_settings(max_examples_percent=20)
@given(search=allowed_mate_search())
def test_legacy_mate_lesson_sentences_have_pinned_grammar_verdicts(search: LessonSearch) -> None:
    note_case("template_grammar", search, expected="pinned_verdicts", code=_ALLOWED_MATE)
    asyncio.run(check_bare_template(search, _ALLOWED_MATE, better=False, legacy=True))
