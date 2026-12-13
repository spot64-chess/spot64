"""Slot narration: the model writes prose, code writes every chess token.

A claim on the slot path passes only if every slot names a fact listed for its
evidence item and the prose outside the slots holds no chess content. The
rendered text holds the code-rendered slot values.
"""

from __future__ import annotations

import dataclasses
import random
from collections.abc import Mapping
from typing import Any

import chess
import pytest
from chess_lesson_spec import Diagnosis, ExplanationClaim

from spot64.chess.analysis.models import EngineAnalysis, StoredSentenceProofs
from spot64.explanations import assembly
from spot64.explanations.assembly import resolve_explanation
from spot64.explanations.board_lines import (
    board_slot_catalogue,
    board_slot_grounding,
    build_board_lines_facts,
    scored_legal_lines,
)
from spot64.explanations.fact_sheet import fact_sheet_from_board, fact_sheet_from_lesson
from spot64.explanations.facts import build_narrator_facts
from spot64.explanations.slots import (
    CHESS_PROSE,
    Slot,
    SlotCatalogue,
    lesson_slot_catalogue,
    numbered_san,
    slot_names,
)
from spot64.explanations.validator import (
    REJECTION_REASONS,
    GroundedExplanationContext,
    GroundedExplanationValidationError,
    validate_generated_explanation,
)
from spot64.learning.evidence.models import Evidence
from spot64.providers.llm import ExplanationRequest, GeneratedExplanation
from tests.unit.test_board_lines import POSITIONS
from tests.unit.test_board_lines import _facts as _board_facts
from tests.unit.test_claim_text_grounding import ADVERSARIAL, CORRECT
from tests.unit.test_narrator_facts import _FEN, _missed_capture


def _context() -> tuple[GroundedExplanationContext, str]:
    diagnosis, evidence = _missed_capture()
    facts = build_narrator_facts(diagnosis, evidence, _FEN)
    context = assembly._grounding_context(fact_sheet_from_lesson(facts), evidence, _FEN)
    return context, facts.evidence[0].evidence_id


def _claim(text: str, evidence_ref: str, line: tuple[str, ...] = ()) -> ExplanationClaim:
    return ExplanationClaim(text=text, evidence_ref=evidence_ref, line=line, disclosure_level=1)


def _render(text: str, line: tuple[str, ...] = ()) -> str:
    context, evidence_id = _context()
    explanation = validate_generated_explanation(
        GeneratedExplanation(claims=(_claim(text, evidence_id, line),)), context
    )
    return explanation.text


def _reason(text: str, context: GroundedExplanationContext | None = None) -> str:
    if context is None:
        context, evidence_id = _context()
    else:
        evidence_id = context.evidence[0].evidence_id
    with pytest.raises(GroundedExplanationValidationError) as raised:
        validate_generated_explanation(
            GeneratedExplanation(claims=(_claim(text, evidence_id),)), context
        )
    assert raised.value.reason in REJECTION_REASONS
    return raised.value.reason


@pytest.mark.parametrize("separator", [" ", ", then ", " followed by ", " → ", "; ", ". ", " / "])
def test_bare_ply_slots_cannot_recreate_a_variation_in_coaching_prose(separator: str) -> None:
    assert _reason(separator.join(("{move:L1:1}", "{move:L1:2}"))) == "unsupported_claim"


def test_sentence_proof_keeps_repeated_san_at_its_own_ply() -> None:
    board = chess.Board("7k/8/8/8/8/8/8/R3K3 w - - 0 1")
    pv = ["a1a8", "h8h7", "a8a1", "h7h8", "a1a8"]
    analysis = EngineAnalysis.from_search(board, raw_result=[{"pv": pv, "score_cp": 500}])
    facts = build_board_lines_facts(board, scored_legal_lines(board, analysis))
    context = board_slot_grounding(facts)
    evidence_id = context.evidence[0].evidence_id
    claim = _claim("{check:line-1:1}. {check:line-1:5}. Look again.", evidence_id)
    proofs: StoredSentenceProofs = []
    result = validate_generated_explanation(
        GeneratedExplanation(claims=(claim,)), context, sentence_proofs=proofs
    )
    first, repeat, advice = result.text.split(". ")
    assert first == repeat == "Ra8+ gives check"
    assert result.claims[0].line == tuple(pv)
    assert proofs == [
        [
            (len(first) + 1, 1),
            (len(first) + len(repeat) + 3, 5),
            (len(result.text), "advice"),
        ]
    ]
    assert advice == "Look again."


def test_mixed_line_sentence_does_not_change_narrator_acceptance() -> None:
    context, evidence_id = _context()
    generated = GeneratedExplanation(
        claims=(
            _claim(
                "You played {played}, but {best} was stronger: {capture:best}. Look again.",
                evidence_id,
            ),
        )
    )
    plain = validate_generated_explanation(generated, context)
    proofs: StoredSentenceProofs = []
    result = validate_generated_explanation(generated, context, sentence_proofs=proofs)
    assert result == plain
    assert proofs == [
        [(len(result.text) - len(" Look again."), None), (len(result.text), "advice")]
    ]


def test_bare_moves_in_separate_claims_still_form_a_variation() -> None:
    context, evidence_id = _context()
    generated = GeneratedExplanation(
        claims=tuple(_claim(f"{{move:L1:{ply}}}.", evidence_id) for ply in (1, 2))
    )
    with pytest.raises(GroundedExplanationValidationError, match="lists moves"):
        validate_generated_explanation(generated, context)


def test_a_fact_on_another_ply_does_not_explain_a_move_list() -> None:
    assert _reason("Consider {move:L1:1}, then {move:L1:2}. Later {capture:L1:3}.") == (
        "unsupported_claim"
    )


@pytest.mark.parametrize(
    "texts",
    [
        ["{move:line-1:1}; in reply {move:line-1:2}; and then {move:line-1:3}."],
        ["{first:line-1}, then {move:line-1:2}."],
        ["{line:line-1}.", "In reply, consider {move:line-1:2}."],
    ],
)
def test_board_move_lists_are_recognised_from_the_cited_plies(texts: list[str]) -> None:
    context = board_slot_grounding(_board_facts("king_pawn", 3))
    generated = GeneratedExplanation(claims=tuple(_claim(text, "line-1") for text in texts))
    with pytest.raises(GroundedExplanationValidationError, match="lists moves"):
        validate_generated_explanation(generated, context)


def test_an_illustrative_move_can_be_followed_by_an_explained_reply() -> None:
    context, evidence_id = _context()
    assert context.slots is not None
    slots = context.slots.slots_for(evidence_id)
    reply = next(name for name in slots if name.startswith("capture:L") and name.endswith(":2"))
    line_id = reply.split(":")[1]
    rendered = _render(f"Consider {{move:{line_id}:1}}. In reply, {{{reply}}}.")
    assert slots[reply].value in rendered
    named_reply = _render(f"In {{line:{line_id}}}, consider {{move:{line_id}:2}}: {{{reply}}}.")
    assert slots[reply].value in named_reply


def test_the_catalogue_renders_values_from_the_facts() -> None:
    context, evidence_id = _context()
    assert context.slots is not None
    values = {name: slot.value for name, slot in context.slots.slots_for(evidence_id).items()}
    assert values["played"] == "Nf3"
    assert values["best"] == "Bxg5"
    assert values["capture:best"] == "Bxg5 captures the black queen on g5"
    assert values["mistake"] == "Missed capture"
    assert values["eval_before"] == "+8.50 pawns"
    assert values["eval_after"] == "-0.40 pawns"
    assert values["eval_diff"] == "8.90 pawns"
    line_values = [value for name, value in values.items() if name.startswith("line:")]
    assert "the continuation after 3.Bxg5" in line_values
    assert "the continuation after 3.Nf3" in line_values


@pytest.mark.parametrize(
    ("text", "rendered"),
    [
        (
            "You played {played}, but {capture:best}.",
            "You played Nf3, but Bxg5 captures the black queen on g5.",
        ),
        (
            "{capture:best}, and you played {played}.",
            "Bxg5 captures the black queen on g5, and you played Nf3.",
        ),
        (
            "The evaluation went from {eval_before} to {eval_after}.",
            "The evaluation went from +8.50 pawns to -0.40 pawns.",
        ),
        ("{played} cost you {eval_diff}.", "Nf3 cost you 8.90 pawns."),
        ("{mistake}: look for {best} next time.", "Missed capture: look for Bxg5 next time."),
    ],
)
def test_valid_slots_render(text: str, rendered: str) -> None:
    assert _render(text) == rendered


def test_unchecked_chess_advice_falls_back() -> None:
    """ "Forcing moves" states chess content no construction checks (#311)."""
    with pytest.raises(GroundedExplanationValidationError) as raised:
        _render("Slow down and compare forcing moves.")
    assert raised.value.reason == "unrecognised_claim"


@pytest.mark.parametrize(
    "text",
    [
        "{best} lures {piece:1} away.",
        "{best}\tlures {piece:1} away.",
        "{best} pulls {piece:1} out.",
        "{best} drags {piece:1} into the open.",
        "{best} drives {piece:1} back.",
        "{best} sends {piece:1} packing.",
        "{best} chases {piece:1}.",
        "{best} kicks {piece:1}.",
        "{best} pushes {piece:1} back.",
        "{best} forces {piece:1} to move.",
        "{best} entices {piece:1} forward.",
        "{best} coaxes {piece:1} forward.",
        "{best} goes for {piece:1}.",
        "{best} goes after {piece:1}.",
        "{best} closes in on {piece:1}.",
        "{best} zeroes in on {piece:1}.",
        "{piece:1} is tempted forward by {best}.",
        "{piece:1} is tempted forward.",
        "{piece:1} is lured away.",
        "{piece:1} runs away.",
        "After {best}, {piece:1} has to retreat.",
        "{best}! {piece:1} must retreat.",
        "{piece:1} after {best} must retreat.",
        "{piece:1}, after {best}, runs away.",
        "{piece:1} with {best} runs away.",
        "{best} is after {piece:1}.",
        "{best} is   after {piece:1}.",
        "{best} is about {piece:1}.",
        "{best} is beyond {piece:1}.",
        "{best} is through {piece:1}.",
        "{best} involves {piece:1}.",
        "Watch how {piece:1} gets chased.",
        "Notice that {piece:1} must retreat.",
        "See how {piece:1} runs away.",
        "Keep an eye on {piece:1}. {best} lures it away.",
        "{capture:best}, and it runs away.",
        "{threat:L1:3}, luring it out.",
        "{capture:best}, chasing it away.",
        "{capture:best}: it runs away.",
        "{capture:best} - it is lured out.",
        "{capture:best} when it runs away.",
        "{capture:best} to drive it back.",
        "{capture:best} or it runs away.",
        "{capture:best} since it was lured out.",
        "{capture:best} (it runs away).",
        "{capture:best} (which runs away).",
        "Your king safety suffered: it was lured out.",
        "Your king safety suffered when it was lured out.",
        "It looks like it was lured out.",
        "They are better prepared, chasing your king.",
        "{capture:best} and chases {piece:1}.",
        "{capture:best} and lures it away.",
        "{capture:best}, which now runs away.",
        "{capture:best},which now runs away.",
        "{capture:best} which now runs away.",
        "{capture:best} that runs away.",
        "{capture:best}, That now runs away.",
        "{capture:best}, Which now runs away.",
        "{capture:best}\nWhich now runs away.",
        "{capture:best}, and then the {piece:1} runs away.",
        "{capture:best}, so the {piece:1} runs away.",
        "You played {played} and lured {piece:1} away.",
        "{piece:1} was there for you.",
        "{piece:1} deserves a second look.",
        "{piece:1} is important here.",
        "Use {piece:1}.",
        "Don't forget {piece:1}.",
        "Never overlook {piece:1}.",
        "Find {piece:1}.",
        "Remember {piece:1} next time.",
        "Count {piece:1} before you move.",
        "Ask what {piece:1} is doing.",
        # Piece synonyms and letters, and relative or demonstrative references (#352).
        "{best} kicks the horse.",
        "{best} lures the monarch away.",
        "{best} chases the Q away.",
        "{capture:best}, who runs away.",
        "{capture:best}. Its escape is cut off.",
        "This one runs away",
        "The latter runs away",
    ],
)
def test_unread_piece_predicate_falls_back(text: str) -> None:
    assert _reason(text) == "unrecognised_claim"


@pytest.mark.parametrize("pronoun", ["it", "he", "she", "they", "him", "her", "them"])
def test_unread_pronoun_to_previously_checked_piece_falls_back(pronoun: str) -> None:
    assert _reason(f"{{capture:best}}. {{best}} lures {pronoun} away.") == "unrecognised_claim"


@pytest.mark.parametrize(
    ("text", "opening"),
    [
        (
            "Look at king safety: {factor:king_safety:best}.",
            "Look at king safety: after your move, your score for king safety is",
        ),
        ("The best move kept your king safety.", "The best move kept your king safety."),
        (
            "Compare the pawn shelter: {factor:pawn_shelter:best}.",
            "Compare the pawn shelter: after your move, your score for pawn cover near the king is",
        ),
        (
            "However, {best} was stronger because it would {capture:best}.",
            "However, Bxg5 was stronger because it would Bxg5 captures the black queen on g5.",
        ),
        ("You played {played} and missed {capture:best}.", "You played Nf3 and missed"),
        ("Look for {best} and {capture:best}.", "Look for Bxg5 and Bxg5 captures"),
        ("Compare {best} and {played}.", "Compare Bxg5 and Nf3."),
    ],
)
def test_factor_names_and_pronouns_in_read_clauses_pass(text: str, opening: str) -> None:
    assert _render(text).startswith(opening)


@pytest.mark.parametrize(
    "text",
    ["Stay calm and don't get distracted.", "Keep pushing forward with your plan."],
)
def test_non_chess_advice_still_passes(text: str) -> None:
    assert _render(text) == text


def test_rendered_claims_keep_their_contract_fields() -> None:
    context, evidence_id = _context()
    explanation = validate_generated_explanation(
        GeneratedExplanation(
            claims=(
                _claim("You played {played}.", evidence_id, ("g1f3",)),
                _claim("{best} was stronger.", evidence_id),
            )
        ),
        context,
    )
    assert explanation.text == "You played Nf3. Bxg5 was stronger."
    assert [claim.text for claim in explanation.claims] == ["You played Nf3.", "Bxg5 was stronger."]
    assert explanation.claims[0].line == ("g1f3",)
    assert explanation.claims[0].evidence_ref == evidence_id


def test_score_only_claim_requires_the_saved_decision_board() -> None:
    context, ref = _context()
    wrong = dataclasses.replace(context, fen=chess.STARTING_FEN)
    claim = GeneratedExplanation(claims=(_claim("The evaluation was {eval_before}.", ref),))
    with pytest.raises(GroundedExplanationValidationError, match="starting position"):
        validate_generated_explanation(claim, wrong)


@pytest.mark.parametrize(
    ("supplied", "expected"),
    [
        ((), ("g1f3", "g5g2")),
        (("g1f3",), ("g1f3", "g5g2")),
        (("g1f3", "g5g2"), ("g1f3", "g5g2")),
        (("g1f3", "g5g2", "h1g1"), ("g1f3", "g5g2", "h1g1")),
        (("g1f3", "g5g6"), ("g1f3", "g5g2")),
    ],
)
def test_citation_reaches_the_explained_reply(
    supplied: tuple[str, ...], expected: tuple[str, ...]
) -> None:
    context, evidence_id = _context()
    claim = _claim("After {move:L2:1}, {capture:L2:2}.", evidence_id, supplied)
    result = validate_generated_explanation(GeneratedExplanation(claims=(claim,)), context)
    assert result.claims[0].line == expected


@pytest.mark.parametrize(
    "text",
    [
        "{nonsense} was the best move.",
        "{best_move} was the best move.",
        "{line:L9} is the line.",
        "{move:L1:9} follows.",
        "{Played} was the mistake.",
        "You played {played.",
        "You played {played}} there.",
        "You played {} there.",
    ],
)
def test_an_unknown_or_malformed_slot_rejects(text: str) -> None:
    assert _reason(text) == "unknown_slot"


def test_a_slot_of_another_evidence_item_rejects() -> None:
    context, evidence_id = _context()
    assert context.slots is not None
    other = dict(context.slots.slots_for(evidence_id))
    foreign = {"material_gain": other.pop("material_gain")}
    slots = SlotCatalogue(by_evidence={evidence_id: other, "ev_other": foreign})
    assert _reason("That left {material_gain}.", dataclasses.replace(context, slots=slots)) == (
        "slot_not_in_evidence"
    )


@pytest.mark.parametrize(
    "text",
    [
        # Raw squares, moves (SAN, UCI, castling), move numbers.
        "Your move left g5 alone.",
        "You played {played}; Bxg5 was better.",
        "You played {played}; c1g5 was better.",
        "Castling with O-O was safer.",
        # Pieces, piece-on-square, colours.
        "Your bishop could have helped.",
        "The queen was loose after {played}.",
        "{best} lets White keep the extra piece.",
        "Black is in trouble after {played}.",
        # Evaluations and mate counts.
        "{played} costs 8.9 pawns.",
        "The position is +150 cp.",
        "{best} leads to mate in 2.",
        # Check, mate, capture, tactic, threat and material words.
        "{best} gives check.",
        "{best} is checkmate.",
        "{best} takes everything.",
        # "captures", "threat" and "attack" are facts of this position (a capture
        # slot, threat slots, a king attack factor) and can pass the vocabulary rule.
        "{best} is a fork.",
        "{best} sets up a pin.",
        "Your piece was hanging.",
        "{best} wins material.",
        "You lose time after {played}.",
        "You were ahead before {played}.",
        "The game is equal after {played}.",
        "Open the f-file next time.",
    ],
)
def test_chess_content_in_the_prose_rejects(text: str) -> None:
    assert _reason(text) == "chess_token_outside_slot"


@pytest.mark.parametrize(
    ("text", "_"),
    [(text, reason) for _, text, reason in ADVERSARIAL]
    + [(text, "correct") for _, text in CORRECT],
)
def test_every_free_prose_grammar_text_is_rejected_on_the_slot_path(text: str, _: str) -> None:
    """The grammar suites written as free prose cannot pass a slot claim."""
    if not CHESS_PROSE.search(text):
        pytest.fail(f"free prose without chess content: {text!r}")
    assert _reason(text) == "chess_token_outside_slot"


# --- Fuzzed positions ----------------------------------------------------------------


class _Provider:
    model_identity = "ollama/fixture"

    def __init__(self, claims: tuple[ExplanationClaim, ...]) -> None:
        self.claims = claims
        self.requests: list[ExplanationRequest] = []

    async def generate(self, request: ExplanationRequest) -> GeneratedExplanation:
        self.requests.append(request)
        return GeneratedExplanation(claims=self.claims)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "texts",
    [
        ("{capture:best}.", "{best} lures it away."),
        ("{capture:best}, luring it out.",),
        ("{best} chases him.",),
        ("{best} drives them back.",),
        ("{best} cuts off its escape.",),
    ],
)
async def test_unread_pronouns_in_separate_claims_use_the_template(
    texts: tuple[str, ...],
    hosted_lesson_options,
) -> None:
    diagnosis, evidence = _missed_capture()
    evidence_id = diagnosis.evidence_refs[0]
    provider = _Provider(tuple(_claim(text, evidence_id) for text in texts))

    explanation, outcome = await resolve_explanation(
        diagnosis, evidence, _FEN, **hosted_lesson_options(provider)
    )

    assert outcome.kind == "rejected"
    assert outcome.reason == "unrecognised_claim"
    assert explanation.text == explanation.deterministic_text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("After {best},\n{threat:L2:2}.", "unsupported_claim"),
        ("After {best}\n{capture:L2:2}.", "unsupported_claim"),
        ("After {best},\nthe evaluation is {eval_after}.", "unsupported_claim"),
        ("In {line:L1},\n{threat:L2:2}.", "unsupported_claim"),
        ("{capture:best}\nwhich now runs away.", "unrecognised_claim"),
    ],
)
async def test_newlines_preserve_claim_context(
    text: str,
    reason: str,
    hosted_lesson_options,
) -> None:
    diagnosis, evidence = _missed_capture()
    provider = _Provider((_claim(text, diagnosis.evidence_refs[0]),))

    explanation, outcome = await resolve_explanation(
        diagnosis, evidence, _FEN, **hosted_lesson_options(provider)
    )

    assert outcome.kind == "rejected"
    assert outcome.reason == reason
    assert explanation.text == explanation.deterministic_text


@pytest.mark.asyncio
async def test_a_new_sentence_after_a_line_break_is_not_a_relative_clause(
    hosted_lesson_options,
) -> None:
    diagnosis, evidence = _missed_capture()
    claim = _claim("{capture:best}\nThat was a {mistake}.", diagnosis.evidence_refs[0])

    explanation, outcome = await resolve_explanation(
        diagnosis, evidence, _FEN, **hosted_lesson_options(_Provider((claim,)))
    )

    assert outcome.kind == "accepted"
    assert explanation.text != explanation.deterministic_text


def _random_line(board: chess.Board, rng: random.Random, plies: int) -> list[str]:
    replay = board.copy(stack=False)
    line = []
    for _ in range(plies):
        moves = list(replay.legal_moves)
        if not moves:
            break
        move = rng.choice(moves)
        line.append(move.uci())
        replay.push(move)
    return line


def _fuzzed_position(rng: random.Random) -> tuple[Diagnosis, Evidence, str] | None:
    board = chess.Board()
    for _ in range(rng.randrange(0, 80)):
        moves = list(board.legal_moves)
        if not moves:
            return None
        board.push(rng.choice(moves))
    moves = list(board.legal_moves)
    if len(moves) < 2:
        return None
    played, best = rng.sample(moves, 2)
    after = board.copy(stack=False)
    after.push(played)
    fast_line = [best.uci(), *_random_line(_pushed(board, best), rng, rng.randrange(0, 10))]
    payload: dict[str, Any] = {
        "played_move": board.san(played),
        "before_fen": board.fen(),
        "after_fen": after.fen(),
        "best_move": best.uci(),
        "fast_line": fast_line,
        "fast_analysis_id": "fast_fuzz",
        "focused_analysis_id": "ea_fuzz",
        "fast_score_cp": rng.randrange(-900, 900),
        "reply_score_cp": rng.randrange(-900, 900),
        "swing_cp": rng.randrange(0, 900),
    }
    focused = _random_line(after, rng, rng.randrange(0, 10))
    if focused:
        payload["focused_multipv"] = [{"pv": focused, "score_mate": rng.choice([-3, 2])}]
    evidence = Evidence(
        evidence_id="ev_fuzz",
        kind="fixture",
        position_id="pos_fuzz",
        engine_analysis_id="ea_fuzz",
        claim="fuzzed evidence",
        payload=payload,
    )
    diagnosis = Diagnosis(
        primary="threat_processing.missed_check", confidence=0.9, evidence_refs=["ev_fuzz"]
    )
    return diagnosis, evidence, board.fen()


def _pushed(board: chess.Board, move: chess.Move) -> chess.Board:
    after = board.copy(stack=False)
    after.push(move)
    return after


def _render_each_slot(
    context: GroundedExplanationContext,
    evidence_id: str,
    slots: Mapping[str, Slot],
    line: tuple[str, ...] = (),
) -> str:
    # Every slot can render, but a single narration may not enumerate a PV.
    by_group_and_ply: dict[tuple[str | None, int], list[str]] = {}
    for name, slot in slots.items():
        ply = int(name.rsplit(":", 1)[1]) if name.startswith("move:") else 1
        by_group_and_ply.setdefault((slot.group, ply), []).append(name)
    rendered = []
    for names in by_group_and_ply.values():
        text = " ".join(f"Consider {{{name}}}." for name in names)
        assert slot_names(text) == names
        generated = GeneratedExplanation(claims=(_claim(text, evidence_id, line),))
        rendered.append(validate_generated_explanation(generated, context).text)
    return " ".join(rendered)


@pytest.mark.asyncio
async def test_slots_render_and_the_template_floor_holds_on_3000_fuzzed_positions(
    hosted_lesson_options,
) -> None:
    rng = random.Random(386)
    checked = 0
    while checked < 3000:
        fuzzed = _fuzzed_position(rng)
        if fuzzed is None:
            continue
        diagnosis, evidence, fen = fuzzed
        facts = build_narrator_facts(diagnosis, [evidence], fen)
        catalogue = lesson_slot_catalogue(fact_sheet_from_lesson(facts))
        slots = catalogue.slots_for("ev_fuzz")
        context = assembly._grounding_context(fact_sheet_from_lesson(facts), [evidence], fen)
        rendered = _render_each_slot(context, "ev_fuzz", slots)
        assert "{" not in rendered and "}" not in rendered
        for slot in slots.values():
            assert slot.value
            assert slot.value.lower() in rendered.lower()
        if True:
            template, _ = await resolve_explanation(diagnosis, [evidence], fen, environment={})
            provider = _Provider((_claim(f"{slots['played'].value} was the mistake.", "ev_fuzz"),))
            explanation, _ = await resolve_explanation(
                diagnosis, [evidence], fen, **hosted_lesson_options(provider)
            )
            assert explanation == template
            assert len(provider.requests) == 1
        checked += 1


# --- Analysis Board ------------------------------------------------------------------


@pytest.mark.parametrize("position", sorted(POSITIONS))
def test_every_board_slot_renders_on_every_recorded_position(position: str) -> None:
    facts = _board_facts(position, 3)
    context = board_slot_grounding(facts)
    assert context.slots is not None
    for evidence_id, slots in context.slots.by_evidence.items():
        rendered = _render_each_slot(context, evidence_id, slots, ())
        assert "{" not in rendered
        for slot in slots.values():
            assert slot.value.lower() in rendered.lower()
    by_line = context.slots.slots_for("line-1")
    assert by_line["label:line-1"].value == "line 1"
    assert by_line["first:line-1"].value == numbered_san(
        chess.Board(facts.position.fen), facts.lines[0].uci[:1]
    )
    assert "line:line-2" not in by_line


@pytest.mark.parametrize("count", [1, 2, 4])
def test_each_candidate_can_use_only_its_own_slots(count: int) -> None:
    facts = _board_facts("king_pawn", count)
    catalogue = board_slot_catalogue(fact_sheet_from_board(facts))
    assert list(catalogue.by_evidence) == [line.line_id for line in facts.lines]
    for line in facts.lines:
        assert all(
            slot.group == line.line_id for slot in catalogue.slots_for(line.line_id).values()
        )
