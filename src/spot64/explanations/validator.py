"""Grounding contract for provider-worded explanations.

Every claim must cite known evidence, stay within the requested certainty and
hint level, and cite only a legal prefix of a verified line. Claim text is
checked on one of two paths:

- Slot path (``context.slots`` set): every slot must name a fact listed
  for the cited evidence item, and the prose outside the slots must hold no
  chess notation, no chess word the position's facts do not contain
  (``slots.chess_words_outside_slots``) and no relational claim (material,
  evaluation, king safety, threats, activity) the facts do not support
  (``claims.unsupported_claim``). The returned claims hold the rendered
  text. The claim grammar below is not used.
- Grammar path (``context.slots`` unset): claim text is read with a small
  explicit grammar (see ``_validate_claim_text``); any chess token the grammar
  cannot place rejects the generation rather than passing unchecked.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from typing import Any, Literal, get_args

import chess
from chess_lesson_spec import Explanation, ExplanationClaim, LessonSpec

from spot64.chess.analysis.models import StoredSentenceProofs
from spot64.chess.variants import STANDARD, VariantName, board_class
from spot64.explanations.citations import LineCitation, joined_claim_text, supports_lesson_replay
from spot64.explanations.claims import ClaimFacts, unrecognised_predicate, unsupported_claim
from spot64.explanations.factor_facts import GROUP_NAMES, TERM_NAMES
from spot64.explanations.facts import (
    PIECE_LIST_FIELDS,
    PIECE_SQUARE_FIELDS,
    SQUARE_FIELDS,
    SQUARE_LIST_FIELDS,
    TACTIC_FIELDS,
    CentipawnEvaluation,
    MateEvaluation,
    StoredEvaluations,
)
from spot64.explanations.lesson_sentence_proofs import sentence_ranges
from spot64.explanations.move_text import SAN_TOKEN as _SAN_TOKEN
from spot64.explanations.move_text import SIDE_MOVE, SQUARE_TOKEN, UCI_TOKEN
from spot64.explanations.score_text import EVALUATION, MATE_IN, centipawns, mate_distance
from spot64.explanations.slots import (
    LEARNER,
    SLOT_TOKEN,
    Slot,
    SlotCatalogue,
    blank_phrases,
    chess_words_outside_slots,
    prose_outside_slots,
    render,
    slot_names,
)
from spot64.learning.evidence.composer import PIECE_VALUES
from spot64.learning.evidence.models import Evidence
from spot64.providers.llm.adapters import LLMExplanationProvider
from spot64.providers.llm.contracts import ExplanationRequest, GeneratedExplanation

RejectionReason = Literal[
    "invalid_hint_level",
    "invalid_fen",
    "invalid_evidence",
    "duplicate_evidence",
    "empty_evidence_ref",
    "unknown_evidence",
    "certainty_exceeded",
    "disclosure_exceeded",
    "malformed_line_move",
    "illegal_line_move",
    "unverified_line",
    "illegal_move",
    "move_not_verified",
    "piece_not_on_square",
    "piece_not_present",
    "square_not_in_evidence",
    "evaluation_not_supported",
    "mate_not_supported",
    "check_not_supported",
    "material_not_supported",
    "move_type_not_supported",
    "tactic_not_supported",
    "threat_not_supported",
    "wrong_side_to_move",
    "unparsed_chess_token",
    "missing_line",
    # Slot path.
    "unknown_slot",
    "slot_not_in_evidence",
    "chess_token_outside_slot",
    # Claim rule: a relational claim outside slots no fact supports.
    "unsupported_claim",
    "negated_claim",
    # Closed world: a chess sentence no construction reads (either path).
    "unrecognised_claim",
]
REJECTION_REASONS: tuple[RejectionReason, ...] = get_args(RejectionReason)

# An evaluation stated in claim text must agree with the recorded perspective.
# A score change is permitted the same tolerance, but is not an absolute score.
EVALUATION_TOLERANCE_CP = 25


class GroundedExplanationValidationError(ValueError):
    """Raised when provider output exceeds verified explanation evidence."""

    def __init__(self, message: str, *, reason: RejectionReason) -> None:
        super().__init__(message)
        self.reason: RejectionReason = reason


@dataclass(frozen=True)
class GroundedExplanationContext:
    """Verified facts and disclosure policy supplied to an explanation provider.

    ``fen`` is the position before the learner's move: its side to move is the
    learner ("your" in claim text). With ``slots`` set, claim text is checked
    and rendered on the slot path (module docstring).
    """

    fen: str
    evidence: tuple[Evidence, ...]
    verified_lines: Mapping[str, tuple[tuple[str, ...], ...]]
    requested_hint_level: int
    maximum_certainty: Literal["observed", "likely", "certain"] = "observed"
    slots: SlotCatalogue | None = None
    citations: Mapping[str, tuple[LineCitation, ...]] = field(default_factory=dict)
    variant: VariantName = STANDARD


_CERTAINTY_RANK = {"observed": 0, "likely": 1, "certain": 2}


def validate_generated_explanation(
    generated: GeneratedExplanation,
    context: GroundedExplanationContext,
    *,
    sentence_proofs: StoredSentenceProofs | None = None,
) -> Explanation:
    """Validate provider claims before constructing a client-visible explanation."""

    if context.requested_hint_level < 1:
        raise GroundedExplanationValidationError(
            "Requested hint level must be at least one", reason="invalid_hint_level"
        )
    try:
        board = board_class(context.variant)(context.fen)
    except ValueError as error:
        raise GroundedExplanationValidationError(
            "Grounding context contains an invalid FEN", reason="invalid_fen"
        ) from error

    evidence_by_id = _evidence_by_id(context.evidence)
    claims: list[ExplanationClaim] = []
    checked_sentences: StoredSentenceProofs = []
    bare_moves: set[tuple[str, ...]] = set()
    for claim in generated.claims:
        if context.slots is not None:
            claim = _unquoted_evidence_ref(claim, evidence_by_id)
        _validate_claim_contract(claim, board, context, evidence_by_id)
        if context.slots is None:
            _validate_claim_text(
                claim.text,
                _ClaimEvidence.build(
                    board,
                    evidence_by_id[claim.evidence_ref],
                    context.verified_lines.get(claim.evidence_ref, ()),
                ),
            )
            claims.append(claim)
        else:
            proofs: list[_RenderedSentence] | None = [] if sentence_proofs is not None else None
            text = render_slot_text(
                claim.text, context.slots, claim.evidence_ref, sentence_proofs=proofs
            )
            slots = context.slots.slots_for(claim.evidence_ref)
            bare_moves.update(_unexplained_moves(claim.text, slots))
            line = slot_citation(
                claim.text,
                context.slots,
                claim.evidence_ref,
                context.verified_lines.get(claim.evidence_ref, ()),
                claim.line,
            )
            claims.append(claim.model_copy(update={"text": text, "line": line}))
            if proofs is not None:
                end = -1
                saved: list[tuple[int, int | Literal["advice"] | None]] = []
                for proof in proofs:
                    end += 1 + len(proof.text)
                    through: int | Literal["advice"] | None = None
                    if proof.prefix == "advice":
                        through = "advice"
                    elif proof.prefix is not None and _is_prefix(proof.prefix, line):
                        through = len(proof.prefix)
                    saved.append((end, through))
                checked_sentences.append(saved)

        cited = claims[-1].line
        evidence = evidence_by_id[claim.evidence_ref]
        if cited or "board_multipv" in evidence.payload:
            sources = context.citations.get(claim.evidence_ref, ())
            if "played_move" in evidence.payload:
                named = _lesson_slot_sources(context, claim, cited, sources)
                supported = supports_lesson_replay(
                    tuple(named) if named is not None else sources, board, evidence, cited
                )
            else:
                supported = any(source.supports(board, evidence, cited) for source in sources)
            if not supported:
                raise _reject(
                    "unverified_line", "cannot tie the cited line to its position and search"
                )

    # One illustrative bare move per variation. A different candidate is
    # fine, and a grounded clause can explain any further ply on the line.
    if any(moves[:ply] in bare_moves for moves in bare_moves for ply in range(1, len(moves))):
        raise _reject("unsupported_claim", "lists moves without explaining them")
    if sentence_proofs is not None:
        sentence_proofs.extend(checked_sentences)
    return Explanation(text=joined_claim_text(claims), claims=claims)


_MOVE_EVENTS = {"capture", "check", "mate", "threat", "promotion", "castle"}
_BOARD_FACTS = _MOVE_EVENTS | {"outcome", "balance", "checks", "end", "factor"}


def _unexplained_moves(text: str, slots: Mapping[str, Slot]) -> set[tuple[str, ...]]:
    """Named moves without a verified event on the same ply in this claim."""
    named = set()
    explained = set()
    for name in slot_names(text):
        kind = name.partition(":")[0]
        slot = slots[name]
        if kind == "line":
            named.add(slot.moves)
        elif kind in {"move", "first", "played", "best"}:
            named.add(slot.citation)
        elif kind in _MOVE_EVENTS:
            explained.add(slot.citation)
    return named - explained


def _lesson_slot_sources(
    context: GroundedExplanationContext,
    claim: ExplanationClaim,
    cited: tuple[str, ...],
    sources: tuple[LineCitation, ...],
) -> set[LineCitation] | None:
    """Resolve the named lesson variation before shortening it to the displayed move."""
    if context.slots is None:
        return None
    slots = context.slots.slots_for(claim.evidence_ref)
    named: set[LineCitation] = set()
    has_source = False
    for match in SLOT_TOKEN.finditer(claim.text):
        slot = slots[match.group("name")]
        if slot.citation != cited or not cited:
            continue
        if slot.group and (line := slots.get(f"line:{slot.group}")):
            has_source = True
            named.update(
                s for s in sources if (s.lead_in + s.pv)[: len(line.citation)] == line.citation
            )
        elif slot.name == "best" or slot.name.endswith(":best"):
            has_source = True
            named.update(s for s in sources if s.analysis_field == "fast_analysis_id")
    return named if has_source else None


def _unquoted_evidence_ref(
    claim: ExplanationClaim, evidence_by_id: Mapping[str, Evidence]
) -> ExplanationClaim:
    """Slot path: the slot list quotes each evidence_ref; drop quotes a model copied."""
    ref = claim.evidence_ref
    inner = ref[1:-1] if len(ref) > 2 and ref[0] == ref[-1] and ref[0] in "\"'" else ref
    if inner != ref and inner in evidence_by_id:
        return claim.model_copy(update={"evidence_ref": inner})
    return claim


def slot_citation(
    text: str,
    catalogue: SlotCatalogue,
    evidence_id: str,
    verified: Iterable[tuple[str, ...]],
    supplied: tuple[str, ...] = (),
) -> tuple[str, ...]:
    """Replay the deepest cited fact on the supplied branch when the claim supports it."""
    slots = catalogue.slots_for(evidence_id)
    lines = tuple(verified)
    cited = [
        slots[name]
        for name in slot_names(text)
        if slots[name].citation and any(_is_prefix(slots[name].citation, line) for line in lines)
    ]
    if not cited:
        return supplied
    proofs = [
        slot.citation
        for slot in cited
        if slot.name.partition(":")[0] in _BOARD_FACTS
        or (slot.name.startswith("move:") and len(slot.citation) > 1)
    ]
    if proofs:
        deepest = max(proofs, key=len)
        if all(_is_prefix(proof, deepest) for proof in proofs):
            cited = [slot for slot in cited if _is_prefix(deepest, slot.citation)]
        else:
            # Lesson evidence can explain both the played and preferred moves.
            cited = [slot for slot in cited if slot.citation in proofs]
    else:
        labels = [slot for slot in cited if slot.name.startswith("label:")]
        cited = [slot for slot in cited if slot.moves] or labels or cited

    def priority(slot: Slot) -> tuple[bool, int]:
        same_branch = _is_prefix(supplied, slot.citation) or _is_prefix(slot.citation, supplied)
        return same_branch, len(slot.citation)

    required = max(cited, key=priority).citation
    return supplied if _is_prefix(required, supplied) else required


# A slot whose value already ends in pawns ("4.05 pawns", "fell by 0.65 pawns
# for you"), followed by the unit again: "{eval_diff} pawns". The unit is
# dropped, so it is neither checked as a chess word nor rendered twice.
_PAWN_UNIT_AFTER_SLOT = re.compile(
    r"(\{\s*(?:eval(?:_before|_after|_diff)?(?::[A-Za-z0-9_-]+)?|diff:[A-Za-z0-9_-]+"
    r"|factor:[A-Za-z0-9_:-]+)\s*\})\s+pawns?\b"
    # "... pawns in material" keeps the word; the claim rule reads every other
    # material wording from the text as written ("{eval_diff} pawns up").
    r"(?!\s+(?:of|in)\s+material\b)",
    re.IGNORECASE,
)


# Keep a temporal lead-in ("After {played}, ...") with its predicate. A
# contrast or new sentence, however, can independently describe another branch.
_CLAUSE_BOUNDARY = re.compile(
    r"[.!?;]+|\b(?:but|whereas|while)\b"
    r"|,\s*(?:and\s+)?(?=(?:after|before|with)\s+\{)"
    r"|\band\s+(?=(?:after|before|with)\s+\{)"
    r"|\band\s+(?=\{(?:played|best|move:[^}]+)\}\s+(?:was|is|would|wins|loses)\b)",
    re.I,
)
_MOVE_ROLE = (
    r"(?:played|chose|made|selected|plays?|chooses?|makes?|selects?|responds? with|replies? with)"
)
_SIDE = r"(?:your opponent|the opponent|opponent|the learner|the side to move|you|they|white|black)"
_POSSESSIVE_SIDE = r"(?:your opponent's|the opponent's|opponent's|your|their|white's|black's)"
_NAMED_BEST = r"(?:the\s+)?(?:best|better|right|stronger|correct)\s+(?:move|one|choice|option)"
# "The best move" names the best move; "the better move" only compares (with
# the played move) and is not a role claim.
_NAMED_TOP = r"(?:the\s+)?(?:best|right|correct)\s+(?:move|one|choice|option)"
_NAMED_PLAYED = r"(?:your\s+(?:actual\s+)?move|the\s+(?:played|actual)\s+move)"
_NAMED_MOMENT = re.compile(
    rf"\b(?P<when>before|after|with|by)\s+(?P<which>{_NAMED_BEST}|{_NAMED_PLAYED})\b",
    re.I,
)
_VAGUE_TIME = re.compile(r"\b(?:later|eventually|in the future|subsequently|will|going to)\b", re.I)
_COMPARED = re.compile(
    r"\b(?:than|versus|compared\s+(?:with|to)|instead\s+of|rather\s+than|unlike"
    r"|(?:over|or)(?=\s+\{))"
    r"\s+(?:(?:after|with)\s+)?"
    r"(?:(?:the\s+)?(?:wrong|played|actual|weaker|worse)\s+move\s+|your\s+move\s+|playing\s+"
    r"|the\s+)?"
    rf"(?:(?:\{{[^}}]*\}}\s*)+|{_NAMED_BEST}|{_NAMED_PLAYED}|yours)",
    re.I,
)
_NEXT_TIME = re.compile(r"\b(?:then|next)\b", re.I)
_NOW = re.compile(r"\b(?:now|afterward|afterwards|following your move)\b", re.I)
_PAST = re.compile(r"\b(?:beforehand|previously|originally|at first)\b", re.I)


def _slot_centipawns(value: str) -> int | None:
    """``+3.00 pawns`` as 300; a mate or an unsigned value has no centipawn score."""
    signed = re.fullmatch(r"([+-]\d+(?:\.\d+)?) pawns", value)
    return round(float(signed[1]) * 100) if signed else None


def _side_for(word: str, learner_color: str | None) -> int:
    word = word.lower().removesuffix("'s")
    if word in ("white", "black"):
        return 0 if learner_color is None else (1 if word == learner_color else -1)
    return -1 if "opponent" in word or word in ("they", "their") else 1


# Slots that name one move: the move itself, or one event of it.
_MOVE_SLOTS = ("move:", "first:", "capture:", "check:", "mate:", "threat:", "promotion:", "castle:")


_Span = tuple[int, int]
_MODAL = r"(?:(?:can|could|will|would|should|may|might|must)\s+(?:have\s+)?|to\s+)"


def _move_roles(
    clause: str, match: re.Match[str], slot: Slot, catalogue: SlotCatalogue, evidence_id: str
) -> list[_Span]:
    """The move itself belongs to one mover and, for lessons, one played/best role.

    Returns the spans of the constructions it read and checked.
    """
    if not (slot.name in ("played", "best") or slot.name.startswith(_MOVE_SLOTS)):
        return []
    spans: list[_Span] = []
    start, end = match.start(), match.end()
    before, after = clause[:start], clause[end:]
    slots = catalogue.slots_for(evidence_id)
    # "You played X", "your opponent can play X", "their move (was) X", "X was played by Black".
    actor = re.search(
        rf"\b({_SIDE})\s+(?:actually\s+)?{_MODAL}?{_MOVE_ROLE}\s*$", before, re.I
    ) or re.search(
        rf"\b({_POSSESSIVE_SIDE})\s+(?:actual\s+)?(?:move|choice|reply)(?:\s+(?:was|is))?\s*$",
        before,
        re.I,
    )
    passive = re.match(rf"\s+(?:was|is)\s+{_MOVE_ROLE}\s+by\s+({_SIDE})\b", after, re.I)
    for found, span in (
        (actor, (actor.start(), end) if actor else None),
        (passive, (start, end + passive.end()) if passive else None),
    ):
        if found is None or span is None or slot.anchor is None:
            continue
        speaker = _side_for(found[1], catalogue.learner_color)
        if speaker and catalogue.mover(evidence_id, slot.anchor) != speaker:
            raise _reject("unsupported_claim", f"states the wrong mover for {match[0]}")
        spans.append(span)

    # Compare prefixes, not names: the first move in a line may be the very
    # same move as a shared lesson slot.
    for role, expression in (("best", _NAMED_TOP), ("played", _NAMED_PLAYED)):
        expected = slots.get(role)
        if expected is None:
            continue
        named_after = re.match(
            rf"\s+(?:was|is|would be|would have been)\s+{expression}\b", after, re.I
        )
        named_before = re.search(rf"\b{expression}\s+(?:was|is)\s*$", before, re.I)
        if role == "played":
            named_before = named_before or re.search(
                r"\byou\s+(?:actually\s+)?played\s*$", before, re.I
            )
        else:
            # "You should have played X", "better off playing X", "Play X": advice
            # names the best move.
            named_before = named_before or re.search(
                rf"(?:\b(?:you\s+)?should\s+have\s+{_MOVE_ROLE}|\bbetter\s+off\s+(?:playing|with)"
                r"|^\s*(?:play|choose|try))\s*$",
                before,
                re.I,
            )
        for named, span in (
            (named_after, (start, end + named_after.end()) if named_after else None),
            (named_before, (named_before.start(), end) if named_before else None),
        ):
            if named is None or span is None:
                continue
            if slot.anchor != expected.anchor:
                raise _reject("unsupported_claim", f"states the wrong move role for {match[0]}")
            spans.append(span)
    return spans


_SLOT_NAME = r"[a-z_]+(?::[A-Za-z0-9_-]+){0,2}"
_NAMED_BEST_MOVE = r"(?:the\s+)?(?:best|right|correct|stronger|better)\s+(?:move|one|choice|option)"
_NAMED_PLAYED_MOVE = rf"(?:{_NAMED_PLAYED}|yours|what\s+you\s+played|your\s+(?:choice|play))"
_MOVE_NOUN = r"(?:\s+(?:move|path|choice|option|idea|plan|continuation|one))?"
# A verb that makes the following move phrase a predicate ("{played} seemed a
# better move"), not a referent ("a better move would have been {best}").
_LINK_VERB = (
    r"(?:was|is|be|been|would\s+(?:have\s+)?be(?:en)?|seems?|seemed|looks?|looked"
    r"|appears?|appeared|becomes?|became|feels?|felt|proved|remains?|remained)"
)
_PREDICATE_BEFORE = re.compile(
    rf"\b{_LINK_VERB}(?:\s+(?:much|far|clearly|slightly|significantly))?(?:\s+(?:a|an|the))?\s*$",
    re.I,
)
_COMPARISON = re.compile(
    rf"(?:\{{\s*(?P<a>{_SLOT_NAME})\s*\}}|(?P<a_best>{_NAMED_BEST_MOVE})"
    rf"|(?P<a_played>{_NAMED_PLAYED_MOVE}))"
    rf"(?:\s+(?:{_LINK_VERB}|scores?|scored)"
    r"(?:\s+(?:a|an))?"
    r"(?:\s+(?:much|far|a\s+lot|clearly|slightly|a\s+bit|significantly))?"
    r"(?:\s+(?:the))?"
    rf"\s+(?:(?P<better>better|stronger)|(?P<worse>worse|weaker)){_MOVE_NOUN}"
    rf"(?:\s+than\s+(?:\{{\s*(?P<b>{_SLOT_NAME})\s*\}}|(?P<b_best>{_NAMED_BEST_MOVE})"
    rf"|(?P<b_played>{_NAMED_PLAYED_MOVE})))?"
    rf"|\s+(?:instead\s+of|rather\s+than)\s+\{{\s*(?P<instead>{_SLOT_NAME})\s*\}})",
    re.I,
)


def _move_score(catalogue: SlotCatalogue, evidence_id: str, slot: Slot) -> int | None:
    """The learner-view score after a move slot's move, when one was recorded."""
    if slot.anchor is None:
        return None
    scores = catalogue.moment_facts(evidence_id, slot.anchor).evaluations
    return next(iter(scores)) if len(scores) == 1 else None


def _comparisons(
    clause: str, catalogue: SlotCatalogue, evidence_id: str, slots: Mapping[str, Slot]
) -> list[_Span]:
    """``{best} was stronger (than {played})``, ``{eval_after} is worse than {eval_before}``.

    The stronger move must score higher for the learner at its moment. Without
    a named comparison the other move is the played move (or the best move,
    when the subject is the played move). ``{played} instead of {best}`` names
    the choice and ranks nothing. Comparisons of other slots (factors, tactics)
    are left to their own rules.
    """
    spans: list[_Span] = []
    for match in _COMPARISON.finditer(clause):
        a_name = match["a"] or ("best" if match["a_best"] else "played")
        other_name = match["b"] or match["instead"]
        if match["b_best"]:
            other_name = "best"
        elif match["b_played"]:
            other_name = "played"
        elif other_name is None:
            other_name = "best" if a_name == "played" else "played"
        subject, other = slots.get(a_name), slots.get(other_name)
        if subject is None or other is None:
            continue
        if match["instead"]:
            spans.append(match.span())
            continue
        better = match["worse"] is None
        if {subject.name, other.name} == {"eval_before", "eval_after"}:
            mine, theirs = _pawns(subject.value), _pawns(other.value)
            if mine is None or theirs is None:
                continue
            holds = mine > theirs if better else mine < theirs
        elif _ranked_move(subject) and _ranked_move(other):
            scores = (
                _move_score(catalogue, evidence_id, subject),
                _move_score(catalogue, evidence_id, other),
            )
            if scores[0] is not None and scores[1] is not None:
                holds = scores[0] > scores[1] if better else scores[0] < scores[1]
            elif {subject.name, other.name} == {"best", "played"}:
                # The lesson ranks its own two moves: the best move beats the played one.
                holds = (subject.name == "best") == better
            else:
                raise _reject("unsupported_claim", f"compares moves no fact ranks: {match[0]!r}")
        else:
            continue
        if not holds:
            raise _reject("unsupported_claim", f"ranks the moves the wrong way: {match[0]!r}")
        spans.append(match.span())
    return spans


def _ranked_move(slot: Slot) -> bool:
    return slot.anchor is not None and not slot.name.startswith(("factor:", "eval"))


# "{played} was a mistake", "{best} is a good move", "the wrong move {played}":
# a judgement of a move. A lesson judges its two moves: the played move is the
# mistake, the best move is good. Severity ("a blunder", "a terrible move"),
# strength ("a strong move") and uniqueness ("the only move") are not
# judgements a lesson's facts support, so those stay unrecognised.
_GOOD_JUDGEMENT = r"good|fine"
_BAD_JUDGEMENT = r"bad|poor|wrong|mistake|error"
_JUDGEMENT = rf"(?:(?P<good>{_GOOD_JUDGEMENT})|(?P<bad>{_BAD_JUDGEMENT}))"
_APPOSITIVE_JUDGEMENT = rf"(?:(?P<good2>{_GOOD_JUDGEMENT})|(?P<bad2>{_BAD_JUDGEMENT}))"
_JUDGEMENT_NOUN = r"(?:move|choice|option|idea|decision|one|play)"
_JUDGED_MOVE = re.compile(
    rf"(?:\{{\s*(?P<slot>{_SLOT_NAME})\s*\}}|(?P<best>{_NAMED_TOP})|(?P<played>{_NAMED_PLAYED}))"
    rf"\s+{_LINK_VERB}(?:\s+(?:a|an|the))?(?:\s+(?:really|truly|clearly|quite|very|real|clear))*"
    rf"\s+{_JUDGEMENT}(?:\s+{_JUDGEMENT_NOUN})?\b"
    rf"|\b(?:a|an|the|your)\s+{_APPOSITIVE_JUDGEMENT}"
    rf"\s+{_JUDGEMENT_NOUN}\s*,?\s+\{{\s*(?P<slot2>{_SLOT_NAME})\s*\}}",
    re.I,
)
# "The mistake", "your mistake", "you made a mistake": the lesson's own mistake,
# which is the played move.
_LESSON_MISTAKE = re.compile(
    r"\b(?:(?:the|your|this|that)\s+|you\s+made\s+(?:a|an|this|that)\s+)"
    r"(?:mistake|error|blunder|inaccuracy)\b",
    re.I,
)


def _move_judgements(clause: str, slots: Mapping[str, Slot]) -> list[_Span]:
    """A good move must be the best move, a bad one the played move."""
    spans: list[_Span] = []
    for match in _JUDGED_MOVE.finditer(clause):
        name = match["slot"] or match["slot2"] or ("best" if match["best"] else "played")
        subject, best, played = slots.get(name), slots.get("best"), slots.get("played")
        # Only a move is judged; "before your move was good" judges a position.
        if (
            subject is None
            or subject.anchor is None
            or not (name in ("played", "best") or name.startswith("move:"))
            or re.search(r"\b(?:before|after)\s*$", clause[: match.start()], re.I)
        ):
            continue
        expected = best if (match["good"] or match["good2"]) else played
        if expected is None or expected.anchor != subject.anchor:
            raise _reject("unsupported_claim", f"judges a move wrongly: {match[0]!r}")
        spans.append(match.span())
    played = slots.get("played")
    if played is not None:
        for match in _LESSON_MISTAKE.finditer(clause):
            # "The mistake was {best}" names the move: it must be the played one.
            named = re.match(
                rf"\s+(?:was|is|came\s+with|with|:)\s+\{{\s*(?P<name>{_SLOT_NAME})\s*\}}",
                clause[match.end() :],
                re.I,
            )
            if named is not None:
                subject = slots.get(named["name"])
                if subject is None or subject.anchor != played.anchor:
                    raise _reject("unsupported_claim", f"names the wrong mistake: {clause!r}")
            spans.append(match.span())
    return spans


_SCORE_UP = (
    r"rose|rises|risen|improved|improves|increased|increases|climbed|went\s+up|(?:is|was)\s+up"
)
_SCORE_DOWN = (
    r"dropped|drops|fell|falls|fallen|worsened|worsens|declined|declines|decreased"
    r"|decreases|sank|went\s+down|(?:is|was)\s+down"
)
_SCORE_CHANGE = re.compile(
    rf"\b(?:(?P<up>{_SCORE_UP})|(?P<down>{_SCORE_DOWN}|dipped|dips)|went|changed|moved|became"
    r"|turned)\b",
    re.I,
)


def _pawns(value: str) -> float | None:
    """A learner-view score in pawns; a forced mate sorts beyond every pawn score."""
    signed = re.match(r"([+-]\d+(?:\.\d+)?) pawns", value)
    if signed:
        return float(signed[1])
    mate = re.match(r"mate in (\d+) for (?P<side>.+)$", value)
    if mate is None:
        return None
    sign = 1 if mate["side"] == LEARNER else -1
    return sign * (1000.0 - int(mate[1]))


# Position words that state a score direction when the clause quotes the scores
# before and after the move: "the position became worse: {eval_before} to {eval_after}".
_POSITION_DIRECTION = re.compile(
    r"\b(?:(?P<up>better|improved|stronger)|(?P<down>worse|dipped|deteriorated|weaker))\b", re.I
)


# "the better path", "a stronger move": the word names a move; it states no change.
_DIRECTION_NAMES_MOVE = re.compile(
    r"^\s+(?:move|path|choice|option|one|line|continuation|alternative|idea|plan)\b", re.I
)
# "better before your move", "before it was much better": the earlier position.
_EARLIER_POSITION_AFTER = re.compile(
    r"^\s+(?:position\s+)?(?:for\s+you\s+)?before\s+(?:your|you|the)\b", re.I
)
_EARLIER_POSITION_BEFORE = re.compile(
    r"\bbefore(?:\s+(?:that|the\s+move|your\s+move|you\s+played))?\s*,?\s*"
    r"(?:it|the\s+position|your\s+position|the\s+evaluation)\s+"
    r"(?:was|had\s+been|looked|seemed|stood)"
    r"(?:\s+(?:much|far|a\s+lot|clearly|slightly|a\s+bit|significantly))?\s*$",
    re.I,
)


def _score_direction(clause: str, slots: Mapping[str, Slot], consumed: list[_Span]) -> list[_Span]:
    """``the evaluation dropped from {eval_before} to {eval_after}``: the direction holds.

    A direction whose subject is the best move or the earlier position runs the
    other way: ``the best move improves your score by {eval_diff}``.
    """
    names = {match["name"] for match in SLOT_TOKEN.finditer(clause)}
    if not names & {"eval_before", "eval_after", "eval_diff"}:
        return []
    before = _pawns(slots["eval_before"].value) if "eval_before" in slots else None
    after = _pawns(slots["eval_after"].value) if "eval_after" in slots else None
    changes = list(_SCORE_CHANGE.finditer(clause))
    if names & {"eval_before", "eval_after"}:
        changes += [
            found
            for found in _POSITION_DIRECTION.finditer(clause)
            if not any(start <= found.start() < end for start, end in consumed)
        ]
    spans: list[_Span] = []
    for change in changes:
        start, end = change.span()
        if _DIRECTION_NAMES_MOVE.match(clause[end:]) and _PREDICATE_BEFORE.search(clause[:start]):
            # "{played} seemed a better move" ranks moves: the comparison rule
            # reads it, or it stays unrecognised.
            continue
        if (change["up"] or change["down"]) and not _DIRECTION_NAMES_MOVE.match(clause[end:]):
            if before is None or after is None:
                raise _reject("unsupported_claim", f"states the wrong score direction: {clause!r}")
            earlier = (
                _versus(clause, start, end) == "best"
                or _EARLIER_POSITION_AFTER.match(clause[end:]) is not None
                or _EARLIER_POSITION_BEFORE.search(clause[:start]) is not None
            )
            rose = before > after if earlier else after > before
            if rose != bool(change["up"]):
                raise _reject("unsupported_claim", f"states the wrong score direction: {clause!r}")
        spans.append(change.span())
    return spans


# Which move a direction word judges. "played": the played move against the
# best ("worse than after the best move"); "best": the best move (against the
# played one); "": the played move's own change.
_BEST_REF = (
    rf"(?:\{{\s*best\s*\}}|{_NAMED_BEST}|\b(?:the\s+|that\s+)?alternative\b"
    r"|\b(?:the\s+)?(?:best|better|stronger|right|correct)\s+(?:play|path|line|continuation))"
)
_PLAYED_REF = (
    r"(?:\{\s*played\s*\}|\byour\s+(?:move|play|choice)\b|\byou\s+played\b|\bwhat\s+you\s+played\b)"
)
_COMPARING = r"(?:compar(?:ed|ing)\s+(?:with|to)|relative\s+to|unlike)"
_NOT_SUBJECT = (
    r"(?<!instead of )(?<!rather than )(?<!unlike )(?<!than )(?<!over )"
    r"(?<!compared to )(?<!compared with )(?<!comparing to )(?<!comparing with )"
    r"(?<!relative to )(?<!than after )"
)
_THAN_BEST = re.compile(
    rf"^(?:(?!\{{).)*?\b(?:than|{_COMPARING})\s+"
    rf"(?:after\s+|with\s+|if\s+you\s+had\s+played\s+)?{_BEST_REF}",
    re.I,
)
_COMPARED_TO_BEST = re.compile(rf"\b{_COMPARING}\s+{_BEST_REF}", re.I)
_AFTER_BEST = re.compile(rf"^\s+(?:for\s+you\s+)?(?:after|with)\s+{_BEST_REF}", re.I)
_THAN_PLAYED = re.compile(
    r"^(?:(?!\{(?!\s*played)).)*?\b(?:than|compared\s+(?:with|to))\s+"
    rf"(?:after\s+|with\s+)?{_PLAYED_REF}",
    re.I,
)
_PLAYING_BEST = re.compile(
    r"^[^.;]*?\b(?:if\s+you\s+had\s+played|had\s+you\s+played|after\s+playing|by\s+playing)"
    r"\s+\{\s*best\s*\}",
    re.I,
)
_BEST_SUBJECT = re.compile(
    rf"{_NOT_SUBJECT}(?:{_BEST_REF}|\bif\s+you\s+had\s+played\b|\bhad\s+you\s+played\b)", re.I
)
_PLAYED_SUBJECT = re.compile(rf"{_NOT_SUBJECT}{_PLAYED_REF}", re.I)


def _versus(clause: str, start: int, end: int) -> str:
    before, after = clause[:start], clause[end:]
    if _THAN_BEST.search(after) or _COMPARED_TO_BEST.search(before):
        return "played"
    if _AFTER_BEST.match(after) or _THAN_PLAYED.search(after) or _PLAYING_BEST.search(after):
        return "best"
    best = [found.end() for found in _BEST_SUBJECT.finditer(before)]
    played = [found.end() for found in _PLAYED_SUBJECT.finditer(before)]
    if best and (not played or best[-1] > played[-1]):
        return "best"
    return ""


# A factor named in prose with a direction: "your king attack was worse",
# "king safety fell", "a drop in pawn shelter". The direction must match the
# factor slot's own change (learner's view).
_FACTOR_UP = (
    r"better|stronger|higher|rose|rise|rises|improved|improves|improvement|increased"
    r"|increases|increase|grew"
)
_FACTOR_DOWN = (
    r"worse|weaker|lower|fell|fall|falls|dropped|drops|drop|decreased|decreases|decrease"
    r"|declined|declines|decline|worsened|suffered|reduced|lost"
)
_FACTOR_LINK = (
    r"(?:'s)?(?:\s+(?:was|is|has|had|been|became|got|went|stayed|would\s+have|would\s+be))*"
    r"(?:\s+(?:much|far|a\s+lot|a\s+bit|slightly|significantly|also))*"
)
_FACTOR_TOKEN = re.compile(
    rf"\{{\s*(?P<slot>factor:[a-z_]+:(?:played|best))\s*\}}{_FACTOR_LINK}"
    rf"\s+(?:(?P<up>{_FACTOR_UP})|(?P<down>{_FACTOR_DOWN}))\b",
    re.I,
)


def _factor_expected(context: str, moved: int | None, versus_best: int | None) -> int | None:
    """The direction a factor word must state, given which move it judges."""
    if context == "played":
        return versus_best
    if context == "best":
        return -versus_best if versus_best is not None else None
    return moved if moved is not None else versus_best


def _factor_judgements(clause: str, slots: Mapping[str, Slot]) -> list[_Span]:
    """``your king attack was worse``, ``{factor:threats:best} was worse``: the
    stated direction matches the measured change for the move it judges."""
    moved: dict[str, int] = {}
    versus_best: dict[str, int] = {}
    for slot in slots.values():
        change = slot.factor_change
        if change is None or not slot.name.endswith((":played", ":best")):
            continue
        directions = moved if change.compared_with == "before" else versus_best
        directions[change.name] = directions[change.display_name] = (
            1 if change.change_pawns > 0 else -1
        )
    judged: list[tuple[re.Match[str], str, int | None, int | None]] = []
    for match in _FACTOR_TOKEN.finditer(clause):
        token = slots.get(match["slot"])
        change = token.factor_change if token is not None else None
        if change is None:
            continue
        factor = change.name
        own = moved.get(factor) if change.compared_with == "before" else None
        judged.append((match, factor, own, versus_best.get(factor)))
    for factor in sorted({*moved, *versus_best}, key=len, reverse=True):
        words = r"\s+".join(re.escape(word) for word in factor.split())
        pattern = re.compile(
            rf"(?:\b(?P<owner>your\s+opponent's|the\s+opponent's|their|your)\s+)?\b{words}"
            rf"{_FACTOR_LINK}\s+(?:(?P<up>{_FACTOR_UP})|(?P<down>{_FACTOR_DOWN}))\b"
            rf"|\b(?:(?P<up2>{_FACTOR_UP})|(?P<down2>{_FACTOR_DOWN}))\s+(?:in|of)\s+"
            rf"(?:(?P<owner2>your\s+opponent's|the\s+opponent's|their|your)\s+)?{words}\b",
            re.I,
        )
        for match in pattern.finditer(clause):
            owner = match["owner"] or match["owner2"]
            if owner and owner.lower() != "your":
                continue
            judged.append((match, factor, moved.get(factor), versus_best.get(factor)))
    spans: list[_Span] = []
    for match, factor, own, versus in judged:
        start, end = match.span()
        if re.match(r"\s+by\s+\{\s*eval_", clause[end:]):
            raise _reject("unsupported_claim", f"credits the score change to {factor}: {clause!r}")
        expected = _factor_expected(_versus(clause, start, end), own, versus)
        if expected is None:
            continue
        stated = 1 if (match["up"] or match.groupdict().get("up2")) else -1
        if stated != expected:
            raise _reject(
                "unsupported_claim", f"states the wrong direction for {factor}: {clause!r}"
            )
        spans.append(match.span())
    return spans


def _evaluation_role(
    clause: str, match: re.Match[str], slot: Slot, catalogue: SlotCatalogue
) -> list[_Span]:
    if not slot.name.startswith("eval"):
        return []
    start, end = match.start(), match.end()
    before, after = clause[:start], clause[end:]
    spans: list[_Span] = []
    # Signed scores are in the learner/root-side's perspective. "For" is a
    # perspective qualifier, not necessarily a statement of who is ahead.
    perspective = re.match(
        rf"\s+(?:pawns?\s+)?(?:for|from the viewpoint of)\s+({_SIDE})\b", after, re.I
    ) or re.search(
        # "your opponent's own evaluation after {played} is {eval_after}"
        rf"\b({_POSSESSIVE_SIDE})\s+(?:own\s+)?(?:evaluation|score)"
        r"(?:\s+(?:after|before)\s+\S+)?\s+(?:is|was|of|stands\s+at|stood\s+at)\s*$",
        before,
        re.I,
    )
    advantage_after = re.match(
        rf"\s+(?:pawns?\s+)?(?:in favou?r of|advantage for|better for)\s+({_SIDE})\b",
        after,
        re.I,
    )
    advantage_before = re.search(rf"\b(?:favou?rs|favou?red)\s+({_SIDE})\s+by\s*$", before, re.I)
    advantage = advantage_after or advantage_before
    if advantage_after:
        spans.append((start, end + advantage_after.end()))
    if advantage_before:
        spans.append((advantage_before.start(), end))
    score = re.match(r"([+-])\d", slot.value)
    if slot.name.startswith("eval_diff"):
        # Lesson difference is best minus played, not a signed position score.
        if perspective and _side_for(perspective[1], catalogue.learner_color) == -1:
            raise _reject("unsupported_claim", f"states the wrong perspective for {match[0]}")
        favour = re.match(
            rf"\s+(?:pawns?\s+)?in\s+favou?r\s+of\s+(?:(?P<best>{_NAMED_BEST}|\{{best\}})"
            rf"|{_NAMED_PLAYED}|\{{played\}})",
            after,
            re.I,
        )
        if favour:
            if not favour["best"]:
                raise _reject("unsupported_claim", f"favours the wrong move: {match[0]}")
            spans.append((start, end + favour.end()))
        direction = re.match(r"\s+(?:pawns?\s+)?(better|worse|higher|lower)\b", after, re.I)
        if direction:
            played = re.search(rf"{_NAMED_PLAYED}|\{{played\}}", before, re.I)
            best = re.search(rf"{_NAMED_BEST}|\{{best\}}", before, re.I)
            positive = direction[1].lower() in ("better", "higher")
            if (played and not best and positive) or (best and not played and not positive):
                raise _reject(
                    "unsupported_claim", f"states the wrong comparison sign for {match[0]}"
                )
            spans.append((start, end + direction.end()))
        return spans
    if score:
        if perspective and _side_for(perspective[1], catalogue.learner_color) == -1:
            raise _reject("unsupported_claim", f"states the wrong perspective for {match[0]}")
        if advantage:
            side = _side_for(advantage[1], catalogue.learner_color)
            if side and ((score[1] == "+") != (side == 1) or slot.value.startswith("+0.00")):
                raise _reject(
                    "unsupported_claim", f"states the wrong evaluation sign for {match[0]}"
                )
    elif advantage:
        raise _reject("unsupported_claim", f"states an advantage for an unsigned score: {match[0]}")
    return spans


_CLAIM_PROSE_TOKEN = re.compile(
    SLOT_TOKEN.pattern + r"|(?i:\b(?P<color>white|black)(?P<owner>'s)?\b)"
)


def _claim_prose(
    text: str, learner_color: str | None = None, *, offsets: list[int] | None = None
) -> str:
    # The claim rule recognizes the named best move for relative factor signs.
    pos = 0

    def replace_token(match: re.Match[str]) -> str:
        nonlocal pos
        if name := match["name"]:
            value = " the best move " if name == "best" else " ~ "
        elif learner_color is None:
            return match[0]
        elif match["owner"]:
            value = "your" if match["color"].lower() == learner_color else "your opponent's"
        else:
            value = "you" if match["color"].lower() == learner_color else "your opponent"
        if offsets is not None:
            offsets.extend(range(pos, match.start()))
            offsets.extend([match.start()] * len(value))
            pos = match.end()
        return value

    prose = _CLAIM_PROSE_TOKEN.sub(replace_token, text)
    if offsets is not None:
        offsets.extend(range(pos, len(text) + 1))
    return prose


def _clauses(written: str) -> Iterator[tuple[int, str]]:
    start = 0
    for delimiter in _CLAUSE_BOUNDARY.finditer(written):
        yield start, written[start : delimiter.start()]
        start = delimiter.end()
    yield start, written[start:]


def _validate_slot_clauses(
    written: str,
    catalogue: SlotCatalogue,
    evidence_id: str,
    slots: Mapping[str, Slot],
    anchors: list[tuple[int, tuple[str, ...]]] | None = None,
) -> None:
    """Ground relational predicates at a single board moment, never the union of a line."""
    if catalogue.moments is None:
        # Legacy hand-built catalogues may only provide the old relational facts.
        read: list[_Span] = []
        _check_slot_claim(written, None, catalogue.claim_facts(evidence_id), read)
        for offset, clause in _clauses(written):
            pieces, predicates = _check_recognised(clause, [], catalogue, evidence_id, slots)
            predicates.extend(
                (start - offset, end - offset)
                for start, end in read
                if offset <= start and end <= offset + len(clause)
            )
            if unread := _unread_piece_reference(clause, pieces, predicates):
                raise _reject("unrecognised_claim", unread)
        return
    previous: tuple[str, ...] | None = None
    references: list[tuple[str, list[_Span], list[_Span]]] = []
    played = slots.get("played")
    best = slots.get("best")
    for offset, clause in _clauses(written):
        # Each anchored phrase (a move slot, "after the best move") starts the part
        # of the clause that speaks about its position: (offset, anchor, slot name).
        events: list[tuple[int, tuple[str, ...], str]] = []
        scores: list[tuple[int, tuple[str, ...], str]] = []
        # The object of a comparison ("than {played}", "instead of the wrong move
        # {played}", "{best} over {played}") is the reference, not the board on
        # which the claim is made.
        compared = [match.span() for match in _COMPARED.finditer(clause)]
        primary = "".join(
            " " if any(start <= index < end for start, end in compared) else char
            for index, char in enumerate(clause)
        )
        names = {match.group("name") for match in SLOT_TOKEN.finditer(clause)}
        # "{eval_before} changed to {eval_after}": a transition names both moments.
        transition = {"eval_before", "eval_after"} <= names
        consumed = _comparisons(clause, catalogue, evidence_id, slots)
        consumed += _score_direction(clause, slots, consumed)
        consumed += _factor_judgements(clause, slots)
        consumed += _move_judgements(clause, slots)
        for match in SLOT_TOKEN.finditer(clause):
            slot = slots[match.group("name")]
            consumed += _move_roles(clause, match, slot, catalogue, evidence_id)
            consumed += _evaluation_role(clause, match, slot, catalogue)
        for match in SLOT_TOKEN.finditer(clause):
            slot = slots[match.group("name")]
            if slot.anchor is None or any(start <= match.start() < end for start, end in compared):
                continue
            # A swing is a comparison; it states no single position.
            if slot.name.startswith("eval_diff"):
                continue
            anchor = slot.anchor
            # The line slot displays its first move; only explicitly naming
            # the end of the line licenses the full terminal board.
            if slot.name.startswith("line:") and re.search(
                r"\b(?:the end of|at the end of|at the conclusion of)\s*$",
                clause[: match.start()],
                re.I,
            ):
                anchor = slot.citation
            if re.search(r"\bbefore\s*$", clause[: match.start()], re.I):
                anchor = anchor[:-1]
            if slot.name.startswith("eval"):
                scores.append((match.start(), anchor, slot.value))
            else:
                events.append((match.start(), anchor, slot.name))
        for moment in _NAMED_MOMENT.finditer(primary):
            target = best if re.search(_NAMED_BEST, moment["which"], re.I) else played
            if target is not None and target.anchor is not None:
                moment_anchor = target.anchor
                when = moment["when"].lower()
                events.append(
                    (moment.start(), moment_anchor[:-1] if when == "before" else moment_anchor, "")
                )
        for named, slot_ in ((_NAMED_BEST, best), (_NAMED_PLAYED, played)):
            lead = re.match(rf"\s*{named}\b", primary, re.I)
            if lead and slot_ is not None and slot_.anchor is not None:
                events.append((lead.start(), slot_.anchor, ""))
        events.sort()
        # "At first" or "previously" moves a board claim to an earlier, unnamed
        # moment; a clause that states no claim ("At first, {played} looks
        # natural") stays acceptable.
        if (
            _PAST.search(clause)
            and any(anchor for _, anchor, _ in events + scores)
            and unsupported_claim(_claim_prose(clause, catalogue.learner_color), ClaimFacts())
            is not None
        ):
            raise _reject("unsupported_claim", f"mixes past and later moments: {clause.strip()!r}")

        pieces, predicates = _check_recognised(clause, consumed, catalogue, evidence_id, slots)
        read_spans = predicates if pieces or _PIECE_PRONOUN.search(clause) else None
        if read_spans is not None:
            references.append((clause, pieces, read_spans))
        if not events and scores:
            # A score alone ("the evaluation is {eval_after}") is its own moment.
            events = [(0, scores[0][1], "")]
        if not events:
            if _VAGUE_TIME.search(clause) or _NEXT_TIME.search(clause):
                # No verified next/future position has been bound by this clause.
                # Reject relational predicates rather than guessing a later ply.
                _check_slot_claim(clause, catalogue.learner_color, ClaimFacts(), read_spans)
                continue
            if _NOW.search(clause) and played is not None and played.anchor is not None:
                anchor = played.anchor
            elif previous is not None and re.search(
                r"\b(?:there|that position|this position)\b", clause, re.I
            ):
                anchor = previous
            else:
                anchor = ()
            free = not _PAST.search(clause)
            _check_segment(
                clause,
                anchor,
                catalogue,
                evidence_id,
                slots,
                free_factor=free,
                read_spans=read_spans,
            )
            if anchors is not None and anchor and clause.strip():
                anchors.append((offset, anchor))
            continue

        _check_sequence(clause, events)
        # Each part of the clause is checked at the position its phrase names; text
        # before the first anchored phrase belongs to that phrase.
        bounds = [0, *(offset for offset, _, _ in events[1:]), len(clause)]
        for (_, anchor, _), start, end in zip(events, bounds[:-1], bounds[1:], strict=True):
            _check_segment(
                clause[start:end],
                anchor,
                catalogue,
                evidence_id,
                slots,
                read_spans=read_spans,
                offset=start,
            )
            for offset, score_anchor, value in scores:
                if not start <= offset < end or score_anchor == anchor or transition:
                    continue
                # A score of an earlier moment on the same line ("you played {played}
                # with {eval_before}") states its own moment, unless a verb makes it
                # the result ("{played} led to {eval_before}"). Otherwise the quoted
                # score must be recorded at the position this part is about.
                stated = _SCORE_RESULT.search(clause[start:offset]) is not None
                if _is_prefix(score_anchor, anchor) and not stated:
                    continue
                cp = _slot_centipawns(value)
                known = set(catalogue.moment_facts(evidence_id, anchor).evaluations)
                if best is not None and anchor == best.anchor:
                    # The engine's score before the move is its best move's score.
                    known |= catalogue.moment_facts(evidence_id, ()).evaluations
                if cp is None or not any(abs(cp - k) <= EVALUATION_TOLERANCE_CP for k in known):
                    raise _reject(
                        "unsupported_claim", f"mixes evaluation moments: {clause.strip()!r}"
                    )
        previous = max((anchor for _, anchor, _ in events), key=len)
        if anchors is not None:
            anchors.extend(
                (offset + start, anchor) for start, anchor, _ in events + scores if anchor
            )
    # Prefer a concrete contradiction (including from a later clause) to an
    # unread reference when the same claim fails both checks.
    for clause, pieces, predicates in references:
        if unread := _unread_piece_reference(clause, pieces, predicates):
            raise _reject("unrecognised_claim", unread)


# "After {A}, ... {B}", "In {line}, ... {B}", "{A} leads to / allows / then {B}": B
# happens after A on the same line.
_AFTER_SLOT = re.compile(r"\b(?:after|following)\s*$", re.I)
_IN_LINE = re.compile(r"\b(?:in|as\s+(?:seen|shown)\s+in|along)\s*$", re.I)
_LEADS_TO = re.compile(
    r"(?:^|,|\bwhich|\band|\bthat)\s*(?:then|leads?\s+to|led\s+to|results?\s+in|resulted\s+in"
    r"|resulting\s+in|allows?|allowed)\s+(?:(?:a|an|the)\s+)?$",
    re.I,
)

# "{played} led to {eval_after}": the score is the result of the move before it.
_SCORE_RESULT = re.compile(
    r"\b(?:leads?\s+to|led\s+to|results?\s+in|resulted\s+in|resulting\s+in|gives?|gave"
    r"|reach(?:es|ed)?|became|becomes|would\s+(?:have\s+)?(?:led|resulted|given|reached))"
    r"(?:\s+(?:to|in))?\s+(?:(?:a|an|the)\s+)?(?:evaluation\s+of\s+)?$",
    re.I,
)


def _check_sequence(clause: str, events: list[tuple[int, tuple[str, ...], str]]) -> None:
    """A phrase that orders two moves must name a continuation of the first."""
    for index, (offset, anchor, name) in enumerate(events):
        if not name:
            continue
        after = _AFTER_SLOT.search(clause[:offset]) is not None
        if name.startswith("line:") and _IN_LINE.search(clause[:offset]):
            # "In {line:L5}, your opponent plays {capture:L1:2}": the whole line.
            after, anchor = True, anchor[:1]
        end = clause.index("}", offset) + 1
        for later, later_anchor, later_name in events[index + 1 :]:
            # "{A} leads to {B}" links only the slot the verb governs.
            linked = after or _LEADS_TO.search(clause[end:later]) is not None
            same_line = later_name.startswith("line:") and _is_prefix(later_anchor, anchor)
            if linked and later_name and not (_is_prefix(anchor, later_anchor) or same_line):
                raise _reject("unsupported_claim", f"mixes unrelated positions: {clause.strip()!r}")
            end = clause.index("}", later) + 1 if later_name else end
        # "as seen in {line}" ties every earlier phrase to that line.
        if name.startswith("line:") and re.search(
            r"\bas\s+(?:seen|shown)\s+(?:in|by)\s*$", clause[:offset], re.I
        ):
            for _, earlier_anchor, _ in events[:index]:
                if not (
                    _is_prefix(earlier_anchor, anchor[:1]) or _is_prefix(anchor[:1], earlier_anchor)
                ):
                    raise _reject(
                        "unsupported_claim", f"mixes unrelated positions: {clause.strip()!r}"
                    )


def _check_segment(
    text: str,
    anchor: tuple[str, ...],
    catalogue: SlotCatalogue,
    evidence_id: str,
    slots: Mapping[str, Slot],
    *,
    free_factor: bool = False,
    read_spans: list[_Span] | None = None,
    offset: int = 0,
) -> None:
    """Check the relational claims of ``text`` against the facts at ``anchor``."""
    facts = catalogue.moment_facts(evidence_id, anchor)
    # Factor changes have their own measured comparison point (sometimes a
    # deeper prefix than the first move), never the line-wide union. An
    # unanchored present-tense clause speaks about the played move's change.
    played, best = slots.get("played"), slots.get("best")
    factor_points = catalogue.factor_points.get(evidence_id, {})
    factor_role = None
    if anchor == factor_points.get("played") or (played is not None and anchor == played.anchor):
        factor_role = "played"
    elif anchor == factor_points.get("best") or (best is not None and anchor == best.anchor):
        factor_role = "best"
    elif free_factor and anchor == ():
        factor_role = "played"
    if factor_role is not None and factor_role in factor_points:
        factor_facts = catalogue.moment_facts(evidence_id, factor_points[factor_role])
        facts = replace(facts, factors=factor_facts.factors)
    _check_slot_claim(text, catalogue.learner_color, facts, read_spans, offset=offset)


_NAMED_REFERENT = re.compile(rf"\b(?:{_NAMED_BEST}|{_NAMED_PLAYED})\b", re.I)
# Advice a lesson gives when its line holds a capture.
_CAPTURE_ADVICE = re.compile(r"\bcheck\s+the\s+opponent's\s+captures\s+before\s+moving\b", re.I)
_TARGET_PREDICATE = re.compile(
    r"\{\s*(?P<name>piece:\d+)\s*\}\s+(?:is|was)\s+(?:a|the)\s+target(?=\s*(?:[.;:!?]|$))",
    re.I,
)
_TARGET_ROLES = frozenset({"targets", "defended targets", "target piece"})
# Piece names, with the synonyms a model uses for them ("the horse", "the monarch").
_PIECE_WORD = r"(?:(?:king|queen|rook|bishop|knight|pawn|piece|horse|steed|monarch)s?|majesty)"
_PIECE_MENTION = re.compile(rf"\b{_PIECE_WORD}\b", re.I)
# In prose, a capital piece letter on its own also names a piece ("chases the Q"),
# but never a move's promotion suffix ("e8=Q"), a SAN move ("Qb2") or the name
# of a plan ("Plan B").
_PROSE_PIECE = re.compile(
    rf"\b{_PIECE_WORD}\b|(?<![=\w])(?<!\bplan\s)(?-i:[KQRBN])(?![\w=+#-])", re.I
)
# Words that can refer back to a piece, including relative and demonstrative ones.
_PRONOUN_WORD = (
    r"(?:it|he|she|they|him|her|them|its|his|their|who|whom|whose"
    r"|(?:this|that|the\s+other)\s+one|the\s+(?:latter|former))"
)
_PIECE_PRONOUN = re.compile(rf"\b{_PRONOUN_WORD}\b", re.I)
# Reference words that cannot mean a piece here: "who" after people ("players
# who rush") or in a question about which side gains ("ask who benefits"), and
# "this one" or "that one" compared with a move's quality ("{best} is better
# than that one"). A piece named in the comparison is still read on its own, and
# so is a clause attached to the reference ("that one, which runs away").
_NOT_PIECE_REFERENCE = re.compile(
    r"(?:\b(?:players?|people|person|some(?:one|body)|any(?:one|body)|every(?:one|body)"
    r"|those)\s+)(?=who\b)"
    r"|\b(?:ask|asks|asking|wonder)\s+(?=who\s+(?:benefits|gains|profits)\b)"
    r"|\b(?:better|worse)\s+than\s+(?=(?:this|that)\s+one\b)",
    re.I,
)
# One sentence of a claim, for tone frames inside longer text.
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]*")
# Only the original factor vocabulary is excluded from literal piece mentions.
# Display labels are safe in factor slots, not a general exemption for prose.
_FACTOR_NAMES = frozenset((*GROUP_NAMES.values(), *TERM_NAMES.values()))
_PIECE_RELATIVE = re.compile(
    rf"(?:\s+(?:on|from)\s+(?:{SQUARE_TOKEN}|\{{\s*square:[^}}]+\}}))?"
    # A capitalised "That" opening a new line starts a sentence, not a relative clause.
    r"(?:[^\w.!?;{}\n]*\n[^\w.!?;{}]*(?!(?-i:That)\b)|[^\w.!?;{}\n]+)(which|that)\b",
    re.I,
)
# Dummy "it" introducing a complement, or complete tone about human experience,
# preparation or a mistake ("that one stings"). Recognise only the pronoun so the
# frame reads no chess claim.
_TONE_PRONOUN = re.compile(
    r"^\s*(?=(it|they|(?:this|that)\s+one)\b)(?:it\s+(?:looks|sounds)\s+like\b"
    r"|(?:it\s+happens\s+to\s+(?:everyone|us\s+all|you)"
    r"|they\s+are\s+(?:well|better)\s+prepared(?:\s+than\s+(?:you|we)\s+(?:think|expect))?"
    r"|(?:this|that)\s+one\s+(?:stings|hurts))"
    r"\s*[,.!?]?\s*$)",
    re.I,
)
_SUBJECT_PRONOUNS = frozenset(
    {
        "it",
        "he",
        "she",
        "they",
        "which",
        "that",
        "who",
        "this one",
        "that one",
        "the other one",
        "the latter",
        "the former",
    }
)
_SUBJECT_GAP = re.compile(
    r"\s+(?:(?:would|could|will|can|should|might|may|must|shall|"
    r"do|does|did|have|has|had|am|is|are|was|were|be|been|being)\s+)*",
    re.I,
)


def _unread_piece_reference(
    prose: str,
    pieces: list[_Span],
    predicates: list[_Span],
    *,
    may_refer_to_piece: bool = True,
) -> str | None:
    """A recognised predicate reads only its text and its arguments."""
    # A pronoun may refer to a piece even if no piece word appears in this claim.
    # A tone frame is a whole sentence ("The swing is 8.50 pawns. That one stings.").
    not_pieces = {
        sentence.start() + tone.start(1)
        for sentence in _SENTENCE.finditer(prose)
        if (tone := _TONE_PRONOUN.match(sentence[0]))
    }
    not_pieces.update(match.end() for match in _NOT_PIECE_REFERENCE.finditer(prose))
    references: list[_Span] = []
    for match in _PIECE_PRONOUN.finditer(prose):
        if match.start() in not_pieces:
            # The reference names no piece, but a relative clause on it still
            # states something to read ("that one, which runs away").
            if relative := _PIECE_RELATIVE.match(prose, match.end()):
                references.append(relative.span(1))
        elif may_refer_to_piece or match[0].lower() not in {"it", "its"}:
            references.append(match.span())
    for _, end in pieces:
        if relative := _PIECE_RELATIVE.match(prose, end):
            references.append(relative.span(1))
    for start, end in (*pieces, *references):
        if any(left <= start and end <= right for left, right in predicates):
            continue  # Recognised rules include the objects they check.
        if " ".join(prose[start:end].lower().split()) in _SUBJECT_PRONOUNS and any(
            end < left and _SUBJECT_GAP.fullmatch(prose, end, left) for left, _ in predicates
        ):
            continue
        return f"states a chess claim no rule reads at {prose[start:end]!r} in {prose!r}"
    return None


def _check_recognised(
    clause: str,
    consumed: list[_Span],
    catalogue: SlotCatalogue,
    evidence_id: str,
    slots: Mapping[str, Slot],
) -> tuple[list[_Span], list[_Span]]:
    """Check vocabulary and collect the local spans that read piece references.

    Recognised: the constructions above (move roles, comparisons, score direction
    and perspective), the claim rules (``claims.CLAIM_RULES``) and the item's own
    fact names (its mistake class, tactic and factor names), which code chose.
    """
    chars = list(clause)
    units = [(m.end(1), m.end()) for m in _PAWN_UNIT_AFTER_SLOT.finditer(clause)]
    for start, end in [*consumed, *units]:
        chars[start:end] = " " * (end - start)
    residue = "".join(chars).replace("’", "'").replace("‘", "'")
    # A named move as a referent ("the best move keeps ...", "after your move"):
    # the claim it introduces is read and checked at that move. As a predicate
    # ("... was the best move") it is a move-role claim and stays.
    residue = _NAMED_REFERENT.sub(
        lambda match: (
            match[0]
            if _PREDICATE_BEFORE.search(match.string[: match.start()])
            else " " * len(match[0])
        ),
        residue,
    )
    predicates = list(consumed)

    def capture_advice(match: re.Match[str]) -> str:
        if not any(name.startswith("capture:") for name in slots):
            raise _reject("unsupported_claim", f"advises on captures there are none of: {clause!r}")
        predicates.append(match.span())
        return " " * len(match[0])

    def target(match: re.Match[str]) -> str:
        if slots[match["name"]].meaning in _TARGET_ROLES:
            predicates.append(match.span())
            return " " * len(match[0])
        return match[0]

    residue = _TARGET_PREDICATE.sub(target, _CAPTURE_ADVICE.sub(capture_advice, residue))
    pieces: list[_Span] = []
    for match in SLOT_TOKEN.finditer(clause):
        name = match["name"]
        if (
            name.partition(":")[0] in _BOARD_FACTS
            or name.startswith(("eval", "diff:"))
            or name in {"mate_in", "material_gain"}
        ):
            predicates.append(match.span())
        if name in ("mistake", "tactic") or name.startswith(
            ("eval", "diff:", "factor:", "label:", "material_")
        ):
            continue  # A score unit, factor or diagnosis label is not a piece referent.
        if _PIECE_MENTION.search(slots[name].value):
            pieces.append(match.span())
    literal = _PAWN_UNIT_AFTER_SLOT.sub(
        lambda match: match[1] + " " * (match.end() - match.end(1)), clause
    )
    literal = SLOT_TOKEN.sub(lambda match: " " * len(match[0]), literal)
    names = (*catalogue.terms.get(evidence_id, ()), *catalogue.phrases.get(evidence_id, ()))
    if _PROSE_PIECE.search(literal):
        literal = blank_phrases(literal, (name for name in names if name in _FACTOR_NAMES))
        pieces.extend(match.span() for match in _PROSE_PIECE.finditer(literal))
    prose = _claim_prose(prose_outside_slots(residue), catalogue.learner_color)
    _check_vocabulary(prose, clause, names)
    return pieces, predicates


def _check_vocabulary(residue: str, prose: str, names: Iterable[str] = ()) -> None:
    if word := unrecognised_predicate(residue, names):
        raise _reject(
            "unrecognised_claim", f"states a chess claim no rule can check: {word!r} in {prose!r}"
        )


def _check_slot_claim(
    text: str,
    color: str | None,
    facts: ClaimFacts,
    read_spans: list[_Span] | None,
    *,
    offset: int = 0,
) -> None:
    if read_spans is None:
        _check_claim(_claim_prose(text, color), facts)
        return
    offsets: list[int] = []
    checked: list[_Span] = []
    _check_claim(_claim_prose(text, color, offsets=offsets), facts, checked)
    read_spans.extend((offset + offsets[start], offset + offsets[end]) for start, end in checked)


def _check_claim(prose: str, facts: ClaimFacts, read_spans: list[_Span] | None = None) -> None:
    claim = unsupported_claim(prose, facts, read_spans=read_spans)
    if claim is not None:
        if claim.negated:
            raise _reject("negated_claim", f"states a negated chess claim: {claim.text!r}")
        raise _reject("unsupported_claim", f"states a chess claim no fact supports: {claim.text!r}")


@dataclass(frozen=True)
class _RenderedSentence:
    text: str
    prefix: tuple[str, ...] | Literal["advice"] | None


def render_slot_text(
    text: str,
    catalogue: SlotCatalogue,
    evidence_id: str,
    *,
    sentence_proofs: list[_RenderedSentence] | None = None,
) -> str:
    """Check one slot claim's text (slot path) and return it with every slot filled."""
    slots = catalogue.slots_for(evidence_id)
    # The claim rule reads the text as written ("{eval_diff} pawns up in material").
    original = text
    written = text.replace("’", "'").replace("‘", "'")
    text = _PAWN_UNIT_AFTER_SLOT.sub(r"\1", text)
    for match in SLOT_TOKEN.finditer(text):
        name = match.group("name")
        if name in slots:
            continue
        if name in catalogue.names():
            raise _reject(
                "slot_not_in_evidence", f"uses a slot of another evidence item: {match[0]!r}"
            )
        raise _reject("unknown_slot", f"uses an unknown slot: {match[0]!r}")
    prose = prose_outside_slots(text.replace("’", "'").replace("‘", "'"))
    if "{" in prose or "}" in prose:
        raise _reject("unknown_slot", f"contains a malformed slot: {text!r}")
    residue = chess_words_outside_slots(
        prose, catalogue.vocabulary(evidence_id), catalogue.phrases.get(evidence_id, ())
    )
    if residue is not None:
        raise _reject(
            "chess_token_outside_slot",
            f"states chess content outside a slot: {residue!r}",
        )
    # After the slot-token rule, so these reasons count only what the claim
    # rule adds.
    anchors: list[tuple[int, tuple[str, ...]]] | None = [] if sentence_proofs is not None else None
    _validate_slot_clauses(written, catalogue, evidence_id, slots, anchors)
    rendered_text = render(text, slots)
    if sentence_proofs is None or anchors is None:
        return rendered_text
    for start, end in sentence_ranges(written):
        sentence = written[start:end]
        named = [slots[name] for name in slot_names(sentence)]
        prefixes = [anchor for offset, anchor in anchors if max(0, start - 1) <= offset < end]
        prefixes.extend(
            (slot.anchor or ()) if slot.name.startswith("line:") else slot.citation
            for slot in named
        )
        deepest = max(prefixes, key=len, default=())
        prose = prose_outside_slots(sentence)
        prefix: tuple[str, ...] | Literal["advice"] | None
        if not all(_is_prefix(item, deepest) for item in prefixes):
            prefix = None
        elif (
            deepest
            or named
            or (
                not _CAPTURE_ADVICE.fullmatch(prose.strip(" .!?"))
                and chess_words_outside_slots(prose, frozenset()) is not None
            )
        ):
            prefix = deepest
        else:
            prefix = "advice"
        rendered = render(_PAWN_UNIT_AFTER_SLOT.sub(r"\1", original[start:end]), slots)
        sentence_proofs.append(_RenderedSentence(rendered, prefix))
    if " ".join(proof.text for proof in sentence_proofs) != rendered_text:
        sentence_proofs.clear()
    return rendered_text


async def attach_validated_explanation(
    lesson: LessonSpec,
    provider: LLMExplanationProvider,
    request: ExplanationRequest,
    context: GroundedExplanationContext,
) -> None:
    """Attach provider output only after the full grounded-claim contract passes."""

    if lesson.source.fen != context.fen:
        raise GroundedExplanationValidationError(
            "Lesson source FEN and explanation grounding context must match",
            reason="invalid_fen",
        )
    generated = await provider.generate(request)
    lesson.explanation = validate_generated_explanation(generated, context)


def _evidence_by_id(evidence: tuple[Evidence, ...]) -> dict[str, Evidence]:
    by_id = {item.evidence_id: item for item in evidence}
    if len(by_id) != len(evidence):
        raise GroundedExplanationValidationError(
            "Grounding context contains duplicate evidence IDs", reason="duplicate_evidence"
        )
    return by_id


def _validate_claim_contract(
    claim: ExplanationClaim,
    board: chess.Board,
    context: GroundedExplanationContext,
    evidence_by_id: Mapping[str, Evidence],
) -> None:
    if not claim.evidence_ref.strip():
        raise GroundedExplanationValidationError(
            "Explanation claims require a non-empty evidence_ref", reason="empty_evidence_ref"
        )
    evidence = evidence_by_id.get(claim.evidence_ref)
    if evidence is None:
        raise GroundedExplanationValidationError(
            f"Explanation claim references unknown evidence {claim.evidence_ref!r}",
            reason="unknown_evidence",
        )
    # A score-only sentence can have no replay moves. Its saved decision
    # position must still be the one the player is looking at.
    if evidence.payload.get("before_fen", board.fen()) != board.fen():
        raise _reject("unverified_line", "cannot tie the claim to its starting position")
    if _CERTAINTY_RANK[claim.certainty] > _CERTAINTY_RANK[context.maximum_certainty]:
        raise GroundedExplanationValidationError(
            "Explanation claim exceeds supported certainty", reason="certainty_exceeded"
        )
    if claim.disclosure_level > context.requested_hint_level:
        raise GroundedExplanationValidationError(
            "Explanation claim exceeds the requested hint level", reason="disclosure_exceeded"
        )
    _validate_line(claim.line, board, context.verified_lines.get(claim.evidence_ref, ()))


def _validate_line(
    line: tuple[str, ...],
    board: chess.Board,
    verified_lines: tuple[tuple[str, ...], ...],
) -> None:
    if not line:
        return
    candidate = board.copy(stack=False)
    for move_uci in line:
        try:
            move = chess.Move.from_uci(move_uci)
        except ValueError as error:
            raise GroundedExplanationValidationError(
                f"Explanation claim contains malformed UCI move {move_uci!r}",
                reason="malformed_line_move",
            ) from error
        if move not in candidate.legal_moves:
            raise GroundedExplanationValidationError(
                f"Explanation claim contains illegal move {move_uci!r}",
                reason="illegal_line_move",
            )
        candidate.push(move)
    if not any(_is_prefix(line, verified_line) for verified_line in verified_lines):
        raise GroundedExplanationValidationError(
            "Explanation claim line does not match a verified variation",
            reason="unverified_line",
        )


def _is_prefix(line: tuple[str, ...], verified_line: tuple[str, ...]) -> bool:
    return len(line) <= len(verified_line) and verified_line[: len(line)] == line


# --- Claim-text evidence ---------------------------------------------------

# Payload line fields replayed from the position before the learner's move
# (the context FEN) or after it (payload ``after_fen``); see composer.py.
_BEFORE_LINE_FIELDS = ("fast_line",)
_AFTER_LINE_FIELDS = ("proving_line", "mating_line", "focused_line")
_BEFORE_MOVE_FIELDS = ("best_move", "pinning_move", "played_move")
_AFTER_MOVE_FIELDS = ("threat_move", "incoming_threat")
# ``board_multipv``: Analysis Board engine lines (``explanations/board_lines.py``).
_BEFORE_MULTIPV_FIELDS = ("mate_source_multipv", "board_multipv")
_AFTER_MULTIPV_FIELDS = ("focused_multipv",)
_CENTIPAWN_FIELDS = ("before_score_cp",)
_MATE_FIELDS = ("mate_in", "before_score_mate", "after_score_mate", "source_score_mate")


@dataclass(frozen=True)
class _MoveFact:
    board: chess.Board
    move: chess.Move
    piece: chess.Piece
    victim: chess.Piece | None
    gives_check: bool
    gives_mate: bool
    prefix: tuple[str, ...]


@dataclass
class _ClaimEvidence:
    """Every chess fact a claim citing one evidence item may state."""

    learner: chess.Color
    moves: list[_MoveFact] = field(default_factory=list)
    boards: list[chess.Board] = field(default_factory=list)
    pieces: set[tuple[chess.Square, chess.Piece]] = field(default_factory=set)
    squares: set[chess.Square] = field(default_factory=set)
    centipawns: set[int] = field(default_factory=set)
    mates: set[int] = field(default_factory=set)
    tactics: set[str] = field(default_factory=set)
    rank_one: bool = False
    board_scores: set[int] = field(default_factory=set)
    differences: set[int] = field(default_factory=set)
    played_move: chess.Move | None = None
    best_move: chess.Move | None = None
    text: str = ""
    piece_arguments: list[_Span] = field(default_factory=list)
    hanging: tuple[chess.Square, chess.Piece] | None = None
    positions: dict[tuple[str, ...], chess.Board] = field(default_factory=dict)

    @classmethod
    def build(
        cls,
        board: chess.Board,
        evidence: Evidence,
        verified_lines: Iterable[tuple[str, ...]],
    ) -> _ClaimEvidence:
        payload: Mapping[str, Any] = evidence.payload
        facts = cls(learner=board.turn, boards=[board])
        facts.positions[()] = board
        played_token = payload.get("played_move")
        if isinstance(played_token, str):
            facts.played_move = _parse_move(board, played_token)
        best_token = payload.get("best_move")
        if isinstance(best_token, str):
            facts.best_move = _parse_move(board, best_token)
        elif fast := _payload_lines(payload, _BEFORE_LINE_FIELDS):
            if fast[0]:
                facts.best_move = _parse_move(board, fast[0][0])
        facts.rank_one = evidence.kind == "engine_line" and evidence.claim == "Engine line 1"
        entries = payload.get("board_multipv")
        if isinstance(entries, list):
            for entry in entries:
                if isinstance(entry, Mapping) and type(entry.get("score_cp")) is int:
                    facts.board_scores.add(entry["score_cp"])
        board_lines = _payload_multipv(payload, ("board_multipv",))
        if facts.rank_one and board_lines and board_lines[0]:
            facts.best_move = _parse_move(board, board_lines[0][0])
        differences = payload.get("best_differences_cp")
        if isinstance(differences, list):
            facts.differences.update(value for value in differences if type(value) is int)
        after = _payload_board(payload, board)
        lines: list[tuple[chess.Board, list[str]]] = [
            (board, list(line)) for line in verified_lines
        ]
        lines += [(board, line) for line in _payload_lines(payload, _BEFORE_LINE_FIELDS)]
        lines += [(board, line) for line in _payload_multipv(payload, _BEFORE_MULTIPV_FIELDS)]
        lines += [(board, [move]) for move in _payload_moves(payload, _BEFORE_MOVE_FIELDS)]
        if after is not None:
            facts.boards.append(after)
            lines += [(after, line) for line in _payload_lines(payload, _AFTER_LINE_FIELDS)]
            lines += [(after, line) for line in _payload_multipv(payload, _AFTER_MULTIPV_FIELDS)]
            lines += [(after, [move]) for move in _payload_moves(payload, _AFTER_MOVE_FIELDS)]
        for start, line in lines:
            initial = (
                (facts.played_move.uci(),)
                if start is after and facts.played_move is not None
                else ()
            )
            facts._add_line(start, line, initial)
        facts._add_payload(payload)
        facts._add_stored_evaluations(board, payload)
        return facts

    def _add_stored_evaluations(self, board: chess.Board, payload: Mapping[str, Any]) -> None:
        """Evaluations the narrator facts state (``explanations/facts.py``) may be quoted."""
        stored = StoredEvaluations.from_payload(board, payload, self.played_move)
        for evaluation in (stored.before, stored.after_played, *stored.by_position.values()):
            if isinstance(evaluation, CentipawnEvaluation):
                self.centipawns.add(evaluation.centipawns)
            elif isinstance(evaluation, MateEvaluation):
                self.mates.add(abs(evaluation.mate_in))
        if (difference := stored.difference_cp()) is not None:
            self.differences.add(abs(difference))

    def _add_line(self, start: chess.Board, line: list[str], initial: tuple[str, ...]) -> None:
        replay = start.copy(stack=False)
        played: list[str] = []
        for token in line:
            move = _parse_move(replay, token)
            if move is None:
                break
            piece = replay.piece_at(move.from_square)
            if piece is None:
                break
            if replay.is_en_passant(move):
                victim: chess.Piece | None = chess.Piece(chess.PAWN, not replay.turn)
            elif replay.is_capture(move):
                victim = replay.piece_at(move.to_square)
            else:
                victim = None
            gives_check = replay.gives_check(move)
            before = replay.copy(stack=False)
            replay.push(move)
            played.append(move.uci())
            self.moves.append(
                _MoveFact(
                    before,
                    move,
                    piece,
                    victim,
                    gives_check,
                    replay.is_checkmate(),
                    (*initial, *played),
                )
            )
            self.boards.append(replay.copy(stack=False))
            self.positions[(*initial, *played)] = self.boards[-1]
            self.squares.update((move.from_square, move.to_square))
            if replay.is_checkmate() and replay.turn != start.turn:
                self.mates.add(len(played) // 2 + 1)

    def _add_payload(self, payload: Mapping[str, Any]) -> None:
        for square_field, piece_field in PIECE_SQUARE_FIELDS:
            self._add_piece(payload.get(square_field), payload.get(piece_field))
        for list_field in PIECE_LIST_FIELDS:
            entries = payload.get(list_field)
            if isinstance(entries, list):
                for entry in entries:
                    if isinstance(entry, Mapping):
                        self._add_piece(entry.get("square"), entry.get("piece"))
        for square_field in SQUARE_FIELDS:
            self._add_square(payload.get(square_field))
        for list_field in SQUARE_LIST_FIELDS:
            entries = payload.get(list_field)
            if isinstance(entries, list):
                for entry in entries:
                    self._add_square(entry)
        for cp_field in _CENTIPAWN_FIELDS:
            if type(value := payload.get(cp_field)) is int:
                self.centipawns.add(value)
        _add_int(self.differences, payload.get("swing_cp"))
        square = _square_from_name(payload.get("hanging_square"))
        piece = _piece_from_symbol(payload.get("hanging_piece"))
        if square is not None and piece is not None:
            self.hanging = (square, piece)
        for mate_field in _MATE_FIELDS:
            _add_int(self.mates, payload.get(mate_field))
        for multipv_field in (*_BEFORE_MULTIPV_FIELDS, *_AFTER_MULTIPV_FIELDS):
            entries = payload.get(multipv_field)
            if isinstance(entries, list):
                for entry in entries:
                    if isinstance(entry, Mapping):
                        if type(value := entry.get("score_cp")) is int:
                            self.centipawns.add(
                                value if multipv_field in _BEFORE_MULTIPV_FIELDS else -value
                            )
                        _add_int(self.mates, entry.get("score_mate"))
        for tactic_field in TACTIC_FIELDS:
            value = payload.get(tactic_field)
            if isinstance(value, str):
                self.tactics.add(value)

    def _add_piece(self, square_name: object, symbol: object) -> None:
        square = _square_from_name(square_name)
        piece = _piece_from_symbol(symbol)
        if square is None:
            return
        self.squares.add(square)
        if piece is not None:
            self.pieces.add((square, piece))

    def _add_square(self, square_name: object) -> None:
        square = _square_from_name(square_name)
        if square is not None:
            self.squares.add(square)


def _payload_board(payload: Mapping[str, Any], before: chess.Board) -> chess.Board | None:
    fen = payload.get("after_fen")
    if fen is None:
        return None
    if not isinstance(fen, str):
        raise GroundedExplanationValidationError(
            "Evidence after_fen is not a FEN string", reason="invalid_evidence"
        )
    try:
        return type(before)(fen)
    except ValueError as error:
        raise GroundedExplanationValidationError(
            "Evidence contains an invalid after_fen", reason="invalid_evidence"
        ) from error


def _payload_lines(payload: Mapping[str, Any], fields: Iterable[str]) -> list[list[str]]:
    lines = []
    for name in fields:
        line = payload.get(name)
        if isinstance(line, list) and all(isinstance(move, str) for move in line):
            lines.append(list(line))
    return lines


def _payload_multipv(payload: Mapping[str, Any], fields: Iterable[str]) -> list[list[str]]:
    lines = []
    for name in fields:
        entries = payload.get(name)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            pv = entry.get("pv") if isinstance(entry, Mapping) else None
            if isinstance(pv, list) and all(isinstance(move, str) for move in pv):
                lines.append(list(pv))
    return lines


def _payload_moves(payload: Mapping[str, Any], fields: Iterable[str]) -> list[str]:
    return [move for name in fields if isinstance(move := payload.get(name), str) and move]


def _parse_move(board: chess.Board, token: str) -> chess.Move | None:
    """Read one payload move: UCI, or SAN for ``played_move``. Illegal moves prove nothing."""
    try:
        move = chess.Move.from_uci(token)
    except ValueError:
        try:
            return board.parse_san(token)
        except ValueError:
            return None
    return move if move in board.legal_moves else None


def _add_int(target: set[int], value: object) -> None:
    if isinstance(value, int) and not isinstance(value, bool):
        target.add(abs(value))


def _square_from_name(name: object) -> chess.Square | None:
    if not isinstance(name, str) or name not in chess.SQUARE_NAMES:
        return None
    return chess.parse_square(name)


def _piece_from_symbol(symbol: object) -> chess.Piece | None:
    if not isinstance(symbol, str) or len(symbol) != 1 or symbol not in "pnbrqkPNBRQK":
        return None
    return chess.Piece.from_symbol(symbol)


# --- Claim-text grammar ----------------------------------------------------
#
# Rules run in order over the text; each match is checked, then blanked so a
# later rule never re-reads it. Whatever chess-looking token survives every
# rule rejects the claim as unparsed.

_PIECE_TYPES = {
    "king": chess.KING,
    "queen": chess.QUEEN,
    "rook": chess.ROOK,
    "bishop": chess.BISHOP,
    "knight": chess.KNIGHT,
    "pawn": chess.PAWN,
}
_NUMBER_WORDS = {
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
}
# Squares stay lowercase inside case-insensitive rules: "G5" must reach the
# unparsed-token rejection, not chess.parse_square (which raises ValueError).
_SQ = SQUARE_TOKEN
_PIECE = r"(?P<piece>king|queen|rook|bishop|knight|pawn)s?"
# "the learner" and "the side to move" are the names BOARD_NARRATOR_SYSTEM_PROMPT
# asks for and saved lesson prose used; both mean the side to move in ``fen``.
_COLOUR = (
    r"(?:(?P<colour>your\s+opponent's|the\s+opponent's|opponent's|white's|black's"
    r"|the\s+learner's|learner's|the\s+side\s+to\s+move's"
    r"|white|black|your)\s+)?"
)
_LEARNER_WORDS = frozenset(
    {
        "you",
        "your",
        "the learner",
        "the learner's",
        "learner's",
        "the side to move",
        "the side to move's",
    }
)
_COUNT = r"(?:(?P<count>the|a|an|one|two|three|four|five|six|seven|eight|\d+)\s+)?"
_VERB_OBJECT_WORDS = (
    "the|for|whether|your|each|all|that|every|which|if|its|their|what|how|before|first"
    "|carefully|again|captures|threats|this|these|those|any"
)
_TACTIC_WORDS: dict[str, frozenset[str]] = {
    "fork": frozenset({"knight_fork"}),
    "pin": frozenset({"pin"}),
    "skewer": frozenset({"skewer"}),
    "discovered": frozenset({"discovered_attack"}),
    "back rank": frozenset({"back_rank"}),
    "overload": frozenset({"overloaded_defender"}),
}

_Handler = Callable[[re.Match[str], _ClaimEvidence], None]


def _reject(reason: RejectionReason, message: str) -> GroundedExplanationValidationError:
    return GroundedExplanationValidationError(f"Explanation claim text {message}", reason=reason)


def _colour(match: re.Match[str], facts: _ClaimEvidence) -> chess.Color | None:
    word = match.groupdict().get("colour")
    if word is None:
        return None
    word = " ".join(word.lower().split())
    if word in ("white", "white's"):
        return chess.WHITE
    if word in ("black", "black's"):
        return chess.BLACK
    if word in _LEARNER_WORDS:
        return facts.learner
    return not facts.learner


def _piece_matches(piece: chess.Piece, piece_type: int, colour: chess.Color | None) -> bool:
    return piece.piece_type == piece_type and (colour is None or piece.color == colour)


def _check_piece(
    facts: _ClaimEvidence,
    piece_type: int,
    colour: chess.Color | None,
    square: chess.Square | None,
    text: str,
    match: re.Match[str],
) -> None:
    moments, anchored = _piece_moments(match, facts)
    payload_pieces = () if anchored else facts.pieces
    if square is None:
        present = any(
            _piece_matches(piece, piece_type, colour)
            for board in moments
            for piece in board.piece_map().values()
        ) or any(_piece_matches(piece, piece_type, colour) for _, piece in payload_pieces)
        if not present:
            raise _reject("piece_not_present", f"names a piece absent from evidence: {text!r}")
        return
    on_square = any(
        (piece := board.piece_at(square)) is not None and _piece_matches(piece, piece_type, colour)
        for board in moments
    ) or any(
        payload_square == square and _piece_matches(piece, piece_type, colour)
        for payload_square, piece in payload_pieces
    )
    if not on_square:
        raise _reject("piece_not_on_square", f"places a piece on the wrong square: {text!r}")


def _side_to_move(match: re.Match[str], facts: _ClaimEvidence) -> None:
    side = match.group("side") or match.group("side2")
    colour = chess.WHITE if side.lower() == "white" else chess.BLACK
    if colour != facts.boards[0].turn:
        raise _reject("wrong_side_to_move", f"states the wrong side to move: {match.group(0)!r}")


def _legal_anywhere(facts: _ClaimEvidence, predicate: Callable[[chess.Board], bool]) -> bool:
    return any(predicate(board) for board in facts.boards)


def _uci_facts(match: re.Match[str], facts: _ClaimEvidence) -> list[_MoveFact]:
    promotion = (match.group("promotion") or "").lower()
    uci = f"{match.group('origin')}{match.group('target')}{promotion}"
    matched = [fact for fact in facts.moves if fact.move.uci() == uci]
    if matched:
        return matched
    try:
        move = chess.Move.from_uci(uci)
    except ValueError as error:  # e.g. "e4e4": python-chess rejects it as a move
        raise _reject("illegal_move", f"names an illegal move: {uci!r}") from error
    if _legal_anywhere(facts, lambda board: move in board.legal_moves):
        raise _reject("move_not_verified", f"names a move outside verified lines: {uci!r}")
    raise _reject("illegal_move", f"names an illegal move: {uci!r}")


def _parse_san(board: chess.Board, san: str) -> chess.Move | None:
    try:
        return board.parse_san(san)
    except ValueError:
        return None


def _san_facts(match: re.Match[str], facts: _ClaimEvidence) -> list[_MoveFact]:
    san = match.group("san")
    suffix = match.group("suffix")
    matched = [fact for fact in facts.moves if _parse_san(fact.board, san) == fact.move]
    if not matched:
        if _legal_anywhere(facts, lambda board: _parse_san(board, san) is not None):
            raise _reject("move_not_verified", f"names a move outside verified lines: {san!r}")
        raise _reject("illegal_move", f"names an illegal move: {san!r}")
    if suffix == "#":
        matched = [fact for fact in matched if fact.gives_mate]
    elif suffix == "+":
        matched = [fact for fact in matched if fact.gives_check]
    if not matched:
        raise _reject("check_not_supported", f"marks a move as check wrongly: {match[0]!r}")
    return matched


def _uci_move(match: re.Match[str], facts: _ClaimEvidence) -> None:
    _check_move_anchor(match, facts, _uci_facts(match, facts))


def _san_move(match: re.Match[str], facts: _ClaimEvidence) -> None:
    _check_move_anchor(match, facts, _san_facts(match, facts))


def _side_move(match: re.Match[str], facts: _ClaimEvidence) -> None:
    """``White plays e2e4`` / ``Black replies Qh4#``: the named side must make that move."""
    colour = chess.WHITE if match.group("side").lower() == "white" else chess.BLACK
    matched = _uci_facts(match, facts) if match.group("origin") else _san_facts(match, facts)
    if not any(fact.board.turn == colour for fact in matched):
        raise _reject("wrong_side_to_move", f"gives a move to the wrong side: {match[0]!r}")
    anchors = _explicit_anchor(match, facts)
    if (
        colour == facts.learner
        and facts.played_move is not None
        and not anchors
        and re.search(r"\b(?:played|chose)\b", match[0], re.I)
        and not any(fact.move == facts.played_move and len(fact.prefix) == 1 for fact in matched)
    ):
        raise _reject("move_not_verified", f"states the wrong played move: {match[0]!r}")
    if anchors and not any(
        fact.board.turn == colour and any(fact.prefix[:-1] == anchor for anchor in anchors)
        for fact in matched
    ):
        # The later mating move can be several plies beyond the first move,
        # but a reply must be an immediate continuation of its named anchor.
        is_reply = bool(re.search(r"\brepl(?:y|ies|ied)\b", match[0], re.I))
        if is_reply or not any(
            fact.board.turn == colour
            and any(
                len(fact.prefix) > len(anchor) and _is_prefix(anchor, fact.prefix)
                for anchor in anchors
            )
            for fact in matched
        ):
            raise _reject("move_not_verified", f"states the wrong reply: {match[0]!r}")


def _mate_in(match: re.Match[str], facts: _ClaimEvidence) -> None:
    if mate_distance(match) not in facts.mates:
        raise _reject("mate_not_supported", f"states an unproved mate: {match[0]!r}")


_WORTH_SUBJECT = re.compile(
    rf"\b{_COLOUR}(?:queen|rook|bishop|knight|pawn)\b(?:\s+on\s+{_SQ}\b)?"
    r"(?:\s*,?\s*(?:which|that)\b)?\s+(?:is\s+)?worth\s*$",
    re.I,
)


def _evaluation(match: re.Match[str], facts: _ClaimEvidence) -> None:
    value = centipawns(match)
    before = _clause_prefix(match, facts)
    if re.search(r"\bworth\s*$", before, re.I):
        pieces = list(re.finditer(r"\b(queen|rook|bishop|knight|pawn)\b", before, re.I))
        if pieces:
            if value == PIECE_VALUES[_PIECE_TYPES[pieces[-1][0].lower()]] * 100:
                if subject := _WORTH_SUBJECT.search(before):
                    _read_prefix_argument(match, facts, before, subject)
                return
            raise _reject(
                "material_not_supported", f"states an incorrect piece value: {match[0]!r}"
            )
    if re.search(r"\b(?:swing|difference|cost(?:s|ing)?|drops? by|fell by)\b", before, re.I):
        if any(
            abs(abs(value) - abs(score)) <= EVALUATION_TOLERANCE_CP for score in facts.differences
        ):
            return
    else:
        groups = match.groupdict()
        favour = groups.get("favour_side")
        side = (
            groups.get("score_side")
            or groups.get("for_side")
            or (favour.removesuffix("'s") if favour else None)
        )
        direction = groups.get("score_direction")
        if direction:
            if value < 0:
                raise _reject(
                    "evaluation_not_supported",
                    f"states a negative directional amount: {match[0]!r}",
                )
            value *= -1 if direction.lower() in ("worse", "behind") else 1
        if side is not None and _side_colour(side, facts) != facts.learner:
            value = -value
        if any(
            abs(value - score) <= EVALUATION_TOLERANCE_CP
            and (value * score >= 0 or abs(score) <= EVALUATION_TOLERANCE_CP)
            for score in facts.centipawns
        ):
            return
    raise _reject("evaluation_not_supported", f"states an unrecorded evaluation: {match[0]!r}")


def _material(match: re.Match[str], facts: _ClaimEvidence) -> None:
    obj = match["object"].lower()
    raw_count = (match["count"] or "the").lower()
    subject = match["subject"]
    mover = _side_colour(subject, facts) if subject else None
    loss = match["material_verb"].lower() in (
        "lose",
        "loses",
        "losing",
        "lost",
        "drop",
        "drops",
        "dropping",
        "dropped",
        "hang",
        "hangs",
        "hanging",
        "hung",
        "sacrifice",
        "sacrifices",
        "sacrificing",
        "sacrificed",
    )
    if loss and mover is not None:
        mover = not mover
    preceding = _preceding_named_moves(match, facts)
    anchors = _explicit_anchor(match, facts)
    if loss and preceding:
        # "Ba6 loses the bishop": the named move loses only what the opponent
        # takes from its mover afterwards. A named move nobody answers with
        # such a capture loses nothing, so no other move may stand in for it.
        candidates = [
            fact
            for fact in facts.moves
            if fact.victim is not None
            and any(
                _is_prefix(named.prefix, fact.prefix[:-1])
                and fact.piece.color != named.piece.color
                and fact.victim.color == named.piece.color
                for named in preceding
            )
        ]
    else:
        candidates = preceding or [
            fact
            for fact in facts.moves
            if not anchors or any(_is_prefix(anchor, fact.prefix[:-1]) for anchor in anchors)
        ]
    if (
        preceding
        and anchors
        and not any(
            any(_is_prefix(anchor, fact.prefix[:-1]) for anchor in anchors) for fact in preceding
        )
    ):
        raise _reject("move_not_verified", f"names a capture on the wrong branch: {match[0]!r}")
    before = _clause_prefix(match, facts)
    actor = _PIECE_ACTOR.search(before)
    if actor is not None and not loss:
        _read_prefix_argument(match, facts, before, actor)
        actor_colour = _colour(actor, facts)
        actor_type = _PIECE_TYPES[actor["piece"].lower()]
        origin = chess.parse_square(actor["origin"]) if actor["origin"] else None
        destination = chess.parse_square(actor["destination"]) if actor["destination"] else None
        if origin is not None:
            _check_piece(facts, actor_type, actor_colour, origin, actor[0], match)
        candidates = [
            fact
            for fact in candidates
            if _piece_matches(fact.piece, actor_type, actor_colour)
            and origin in (None, fact.move.from_square)
            and destination in (None, fact.move.to_square)
        ]
    if mover is not None:
        candidates = [fact for fact in candidates if fact.piece.color == mover]
    if obj == "exchange":
        if any(_wins_exchange(fact, facts, anchors) for fact in candidates):
            return
        raise _reject("material_not_supported", f"states an unproved gain: {match[0]!r}")
    if obj == "material":
        if any(_line_gain(fact, facts, anchors) > 0 for fact in candidates):
            return
        raise _reject("material_not_supported", f"states an unproved gain: {match[0]!r}")
    piece_type = _PIECE_TYPES[obj.removesuffix("s")]
    colour = _colour(match, facts)
    square = chess.parse_square(match["square"]) if match["square"] else None
    count = 1 if raw_count == "the" else _NUMBER_WORDS.get(raw_count) or int(raw_count)
    # Winning or losing a piece means the material stays won: an equal trade
    # wins nothing. A capture is a fact of the move, even in a trade.
    kept = not re.match(r"captur|take|took", match["material_verb"], re.I)
    captures = {
        fact.prefix
        for fact in candidates
        if fact.victim is not None
        and _piece_matches(fact.victim, piece_type, colour)
        and (square is None or square == _victim_square(fact))
        and (not kept or _line_gain(fact, facts, anchors) > 0)
    }
    if not any(
        sum(_is_prefix(other, prefix) for other in captures) >= count for prefix in captures
    ):
        raise _reject("material_not_supported", f"states an unproved win: {match[0]!r}")


def _line_boards(
    fact: _MoveFact, facts: _ClaimEvidence, anchors: set[tuple[str, ...]]
) -> tuple[chess.Board, list[chess.Board]]:
    """The board the clause names (or the start) and the end of every evidence
    line through ``fact``."""
    start = max(
        (anchor for anchor in anchors if _is_prefix(anchor, fact.prefix[:-1])), key=len, default=()
    )
    after = [prefix for prefix in facts.positions if _is_prefix(fact.prefix, prefix)]
    ends = [
        prefix
        for prefix in after
        if not any(len(other) > len(prefix) and _is_prefix(prefix, other) for other in after)
    ] or [fact.prefix]
    return facts.positions.get(start, facts.boards[0]), [
        facts.positions.get(end, _result_board(fact)) for end in ends
    ]


def _line_gain(fact: _MoveFact, facts: _ClaimEvidence, anchors: set[tuple[str, ...]]) -> int:
    """What the mover of ``fact`` nets over every evidence line through it."""
    start, ends = _line_boards(fact, facts, anchors)
    before = _advantage(start, fact.piece.color)
    return min(_advantage(end, fact.piece.color) - before for end in ends)


def _wins_exchange(fact: _MoveFact, facts: _ClaimEvidence, anchors: set[tuple[str, ...]]) -> bool:
    """Every line through ``fact`` ends with the mover a rook up for a minor
    piece, queens even. Pawns may change hands."""
    start, ends = _line_boards(fact, facts, anchors)
    side = fact.piece.color

    def lost(end: chess.Board, colour: chess.Color, *types: chess.PieceType) -> int:
        return sum(len(start.pieces(t, colour)) - len(end.pieces(t, colour)) for t in types)

    return all(
        lost(end, not side, chess.ROOK) - lost(end, side, chess.ROOK) == 1
        and lost(end, side, chess.KNIGHT, chess.BISHOP)
        - lost(end, not side, chess.KNIGHT, chess.BISHOP)
        == 1
        and lost(end, side, chess.QUEEN) == lost(end, not side, chess.QUEEN)
        for end in ends
    )


def _undefended(board: chess.Board, square: chess.Square, piece: chess.Piece) -> bool:
    return board.is_attacked_by(not piece.color, square) and not board.is_attacked_by(
        piece.color, square
    )


def _hanging(match: re.Match[str], facts: _ClaimEvidence) -> None:
    """The named piece is attacked and undefended at its claimed moment."""
    piece_type = _PIECE_TYPES[match["piece"].lower()]
    colour = _colour(match, facts)
    square = chess.parse_square(match["square"]) if match["square"] else None
    _check_piece(facts, piece_type, colour, square, match[0], match)
    moments, anchored = _piece_moments(match, facts)
    if any(
        _piece_matches(piece, piece_type, colour)
        and square in (None, target)
        and _undefended(board, target, piece)
        for board in moments
        for target, piece in board.piece_map().items()
    ):
        return
    # A diagnosis can prove a loss despite geometric defence (e.g. a pinned
    # defender). Its payload identifies the exact piece after the played move.
    played = (facts.played_move.uci(),) if facts.played_move else ()
    if (not anchored or played in _explicit_anchor(match, facts)) and facts.hanging is not None:
        target, piece = facts.hanging
        if square in (None, target) and _piece_matches(piece, piece_type, colour):
            return
    raise _reject("material_not_supported", f"states an unproved loss: {match[0]!r}")


_MATERIAL_UNITS = {
    "pawn": 1,
    "point": 1,
    "exchange": 2,
    **{chess.piece_name(piece_type): value for piece_type, value in PIECE_VALUES.items()},
}


def _side_colour(word: str, facts: _ClaimEvidence) -> chess.Color:
    word = " ".join(word.lower().split())
    if word == "white":
        return chess.WHITE
    if word == "black":
        return chess.BLACK
    return facts.learner if word in _LEARNER_WORDS else not facts.learner


def _advantage(board: chess.Board, colour: chess.Color) -> int:
    totals = {chess.WHITE: 0, chess.BLACK: 0}
    for piece in board.piece_map().values():
        totals[piece.color] += PIECE_VALUES.get(piece.piece_type, 0)
    return totals[colour] - totals[not colour]


def _material_balance(match: re.Match[str], facts: _ClaimEvidence) -> None:
    """A balance claim must hold at the board moment named by the clause."""
    boards, _ = _piece_moments(match, facts)
    if match.group("equal") is not None:
        if not any(_advantage(board, chess.WHITE) == 0 for board in boards):
            raise _reject("material_not_supported", f"states an unproved balance: {match[0]!r}")
        return
    colour = _side_colour(match.group("who"), facts)
    sign = 1 if match.group("direction").lower() in ("up", "ahead") else -1
    unit = match.group("unit")
    advantages = [_advantage(board, colour) for board in boards]
    if unit is None:
        supported = any(sign * advantage > 0 for advantage in advantages)
    else:
        raw_count = (match.group("count") or "a").lower()
        count = int(raw_count) if raw_count.isdigit() else _NUMBER_WORDS.get(raw_count, 1)
        total = count * _MATERIAL_UNITS[unit.lower().removesuffix("s")]
        # "down a queen and a knight": the units add up.
        for more in _MORE_UNITS.finditer(match.group("more") or ""):
            word = more.group("count").lower()
            extra = int(word) if word.isdigit() else _NUMBER_WORDS.get(word, 1)
            total += extra * _MATERIAL_UNITS[more.group("unit").lower().removesuffix("s")]
        supported = sign * total in advantages
    if not supported:
        raise _reject("material_not_supported", f"states an unproved balance: {match[0]!r}")


_MORE_UNITS = re.compile(
    r"\band\s+(?P<count>a|an|one|two|three|\d+)\s+(?P<unit>pawns?|knights?|bishops?|rooks?|queens?)",
    re.I,
)


def _attack(match: re.Match[str], facts: _ClaimEvidence) -> None:
    """``attacks the queen on g5``: a fact board has that piece attacked (and undefended)."""
    piece_type = _PIECE_TYPES[match.group("piece").lower()]
    colour = _colour(match, facts)
    square_name = match.group("square")
    target = chess.parse_square(square_name) if square_name is not None else None
    undefended = match.group("undefended") is not None
    named = _preceding_named_moves(match, facts)
    boards = (
        [(_result_board(fact), fact.piece.color) for fact in named]
        if named
        else [(board, None) for board in _piece_moments(match, facts)[0]]
    )
    before = _clause_prefix(match, facts)
    actor = _PIECE_ACTOR.search(before)
    if actor is not None:
        _read_prefix_argument(match, facts, before, actor)
    for board, mover in boards:
        for square, piece in board.piece_map().items():
            if (
                not _piece_matches(piece, piece_type, colour)
                or target not in (None, square)
                or mover == piece.color
            ):
                continue
            if undefended and not _undefended(board, square, piece):
                continue
            for origin in board.attackers(not piece.color, square):
                if actor is None:
                    return
                attacker = board.piece_at(origin)
                if (
                    attacker is not None
                    and _piece_matches(
                        attacker, _PIECE_TYPES[actor["piece"].lower()], _colour(actor, facts)
                    )
                    and (actor["origin"] is None or origin == chess.parse_square(actor["origin"]))
                ):
                    return
    raise _reject("threat_not_supported", f"states an unproved attack: {match[0]!r}")


def _piece_to(match: re.Match[str], facts: _ClaimEvidence) -> None:
    piece_type = _PIECE_TYPES[match.group("piece").lower()]
    colour = _colour(match, facts)
    target = chess.parse_square(match.group("target"))
    origin = match.group("origin")
    origin_square = chess.parse_square(origin) if origin is not None else None
    if not any(
        _piece_matches(fact.piece, piece_type, colour)
        and fact.move.to_square == target
        and (origin_square is None or fact.move.from_square == origin_square)
        for fact in facts.moves
    ):
        raise _reject("move_not_verified", f"describes a move outside evidence: {match[0]!r}")


def _piece_captures(match: re.Match[str], facts: _ClaimEvidence) -> None:
    origin = chess.parse_square(match["origin"])
    target = chess.parse_square(match["target"])
    piece_type = _PIECE_TYPES[match["piece"].lower()]
    matching = [
        fact
        for fact in facts.moves
        if fact.move.from_square == origin
        and fact.move.to_square == target
        and fact.piece.piece_type == piece_type
        and fact.board.is_capture(fact.move)
    ]
    _check_piece(facts, piece_type, None, origin, match[0], match)
    if not matching:
        raise _reject("move_not_verified", f"describes a capture outside evidence: {match[0]!r}")
    _check_move_anchor(match, facts, matching)


def _square_piece(match: re.Match[str], facts: _ClaimEvidence) -> None:
    square = chess.parse_square(match.group("square"))
    _check_piece(facts, _PIECE_TYPES[match.group("piece").lower()], None, square, match[0], match)


def _piece(match: re.Match[str], facts: _ClaimEvidence) -> None:
    square = match.group("square")
    colour = _colour(match, facts)
    if owner := match.groupdict().get("owner"):
        owner_colour = _side_colour(owner, facts)
        if colour is not None and colour != owner_colour:
            raise _reject(
                "piece_not_on_square", f"names inconsistent piece ownership: {match[0]!r}"
            )
        colour = owner_colour
    _check_piece(
        facts,
        _PIECE_TYPES[match.group("piece").lower()],
        colour,
        chess.parse_square(square) if square is not None else None,
        match[0],
        match,
    )


def _mated_king(match: re.Match[str], facts: _ClaimEvidence) -> None:
    square = chess.parse_square(match["square"])
    piece_type = _PIECE_TYPES[match["mating_piece"].lower()]
    if not any(
        fact.gives_mate
        and fact.board.king(not fact.piece.color) == square
        and fact.piece.piece_type == piece_type
        for fact in facts.moves
    ):
        raise _reject("mate_not_supported", f"states an unproved mate: {match[0]!r}")


def _mate_word(match: re.Match[str], facts: _ClaimEvidence) -> None:
    if not facts.mates and not any(fact.gives_mate for fact in facts.moves):
        raise _reject("mate_not_supported", f"states an unproved mate: {match[0]!r}")


def _stalemate(match: re.Match[str], facts: _ClaimEvidence) -> None:
    if not any(board.is_stalemate() for board in facts.boards):
        raise _reject("move_type_not_supported", f"states an unproved stalemate: {match[0]!r}")


def _check_word(match: re.Match[str], facts: _ClaimEvidence) -> None:
    if not any(fact.gives_check for fact in facts.moves) and not any(
        board.is_check() for board in facts.boards
    ):
        raise _reject("check_not_supported", f"states an unproved check: {match[0]!r}")


def _move_kind(predicate: Callable[[_MoveFact], bool], label: str) -> _Handler:
    def handler(match: re.Match[str], facts: _ClaimEvidence) -> None:
        if not any(predicate(fact) for fact in facts.moves):
            raise _reject("move_type_not_supported", f"states an unproved {label}: {match[0]!r}")

    return handler


# The bare word checks only that some capture exists, not the sentence's relation
# to the piece (for example, "takes aim at the queen" is not a capture claim).
_capture_kind = _move_kind(lambda fact: fact.board.is_capture(fact.move), "capture")


def _tactic(match: re.Match[str], facts: _ClaimEvidence) -> None:
    word = " ".join(match.group("tactic").lower().replace("-", " ").split())
    stem = next(key for key in _TACTIC_WORDS if word.startswith(key))
    if not _TACTIC_WORDS[stem] & facts.tactics:
        raise _reject("tactic_not_supported", f"names a tactic absent from evidence: {match[0]!r}")


def _square(match: re.Match[str], facts: _ClaimEvidence) -> None:
    if chess.parse_square(match[0]) not in facts.squares:
        raise _reject("square_not_in_evidence", f"names a square outside evidence: {match[0]!r}")


# A named move's predicates must hold on the board immediately after that
# move, rather than any position in the principal variation.
_NAMED_MOVE = (
    r"(?P<named>(?:O-O-O|O-O|0-0-0|0-0|[a-h][1-8][a-h][1-8][qrbn]?"
    r"|[KQRBN]?[a-h1-8]?x?[a-h][1-8](?:=?[QRBN])?)[+#]?)"
)
_TEMPLATE_MOVE = rf"(?<!\w)(?:\d+\.(?:\.\.)?)?{_NAMED_MOVE}"
_CENTRE = chess.SquareSet((chess.D4, chess.E4, chess.D5, chess.E5))


def _named_moves(match: re.Match[str], facts: _ClaimEvidence) -> list[_MoveFact]:
    token = match["named"]
    matches = [fact for fact in facts.moves if _parse_move(fact.board, token) == fact.move]
    if not matches:
        reason: RejectionReason = (
            "move_not_verified"
            if _legal_anywhere(facts, lambda board: _parse_move(board, token) is not None)
            else "illegal_move"
        )
        raise _reject(reason, f"names a move outside the evidence: {token!r}")
    if token.endswith("#") and not any(fact.gives_mate for fact in matches):
        raise _reject("check_not_supported", f"marks a move as mate wrongly: {token!r}")
    if token.endswith("+") and not any(fact.gives_check for fact in matches):
        raise _reject("check_not_supported", f"marks a move as check wrongly: {token!r}")
    return matches


def _named_role(match: re.Match[str], facts: _ClaimEvidence) -> None:
    moves = _named_moves(match, facts)
    subject = match.groupdict().get("actor")
    verb = match.groupdict().get("role")
    if subject is None:
        if any(fact.move == facts.best_move and len(fact.prefix) == 1 for fact in moves):
            return
    else:
        side = _side_colour(subject, facts)
        if not any(fact.piece.color == side for fact in moves):
            raise _reject("wrong_side_to_move", f"gives a move to the wrong side: {match[0]!r}")
        if verb and verb.lower() in ("played", "chose") and side == facts.learner:
            if any(fact.move == facts.played_move and len(fact.prefix) == 1 for fact in moves):
                return
        elif any(fact.piece.color == side for fact in moves):
            return
    raise _reject("move_not_verified", f"states the wrong move role: {match[0]!r}")


_CLAUSE_END = re.compile(r"[.!?;:](?=\s|$)|\bbut\b", re.I)
_ANCHOR = re.compile(rf"\b(?P<when>after|before)\s+{_TEMPLATE_MOVE}(?!\w)", re.I)
_BEFORE_PREDICATE = re.compile(rf"{_TEMPLATE_MOVE}\s*,?\s*$")
_GRAMMAR_SIDE = (
    r"(?:your opponent|the opponent|opponent|the learner|the side to move|you|white|black)"
)
_PIECE_ACTOR = re.compile(
    r"\b" + _COLOUR + _PIECE + rf"(?:\s+(?:on|from)\s+(?P<origin>{_SQ}))?"
    rf"(?:\s+to\s+(?P<destination>{_SQ}))?\s*$",
    re.I,
)


def _clause_prefix(match: re.Match[str], facts: _ClaimEvidence) -> str:
    before = facts.text[: match.start()]
    boundaries = list(_CLAUSE_END.finditer(before))
    return before[boundaries[-1].end() :] if boundaries else before


def _read_prefix_argument(
    predicate: re.Match[str], facts: _ClaimEvidence, prefix: str, argument: re.Match[str]
) -> None:
    offset = predicate.start() - len(prefix)
    facts.piece_arguments.append((offset + argument.start(), offset + argument.end()))


# "the queen takes on g2 and attacks ...": a narrated move advances the moment
# along an evidence line that plays it.
_ADVANCE = re.compile(
    rf"\b(?:takes|captures|goes|moves|jumps|comes|lands)\s+(?:on\s+|to\s+|onto\s+)?"
    rf"(?P<square>{_SQ})\b",
    re.I,
)
_NEXT_MOVE = re.compile(rf"\s+{_TEMPLATE_MOVE}(?!\w)")


def _sequence_anchor(
    text: str, ending: re.Match[str], facts: _ClaimEvidence
) -> set[tuple[str, ...]]:
    """The positions ``after X Y Z`` (or ``before X``) names, advanced by narrated moves."""
    prefixes = {fact.prefix for fact in _named_moves(ending, facts)}
    if ending["when"].lower() == "before":
        return {prefix[:-1] for prefix in prefixes}
    rest = text[ending.end() :]
    while (more := _NEXT_MOVE.match(rest)) is not None:
        following = {
            fact.prefix
            for fact in facts.moves
            if fact.prefix[:-1] in prefixes and _parse_move(fact.board, more["named"]) == fact.move
        }
        if not following:
            break
        prefixes, rest = following, rest[more.end() :]
    for step in _ADVANCE.finditer(rest):
        square = chess.parse_square(step["square"].lower())
        following = {
            fact.prefix
            for fact in facts.moves
            if fact.prefix[:-1] in prefixes and fact.move.to_square == square
        }
        if following:
            prefixes = following
    return prefixes


def _explicit_anchor(match: re.Match[str], facts: _ClaimEvidence) -> set[tuple[str, ...]]:
    prefix = _clause_prefix(match, facts)
    anchors = list(_ANCHOR.finditer(prefix))
    return _sequence_anchor(prefix, anchors[-1], facts) if anchors else set()


def _check_move_anchor(match: re.Match[str], facts: _ClaimEvidence, moves: list[_MoveFact]) -> None:
    anchors = _explicit_anchor(match, facts)
    if anchors and not any(
        _is_prefix(anchor, fact.prefix[:-1]) for anchor in anchors for fact in moves
    ):
        raise _reject("move_not_verified", f"names a move on the wrong branch: {match[0]!r}")


def _piece_moments(match: re.Match[str], facts: _ClaimEvidence) -> tuple[list[chess.Board], bool]:
    anchors = _explicit_anchor(match, facts)
    if not anchors:
        # "Your opponent is behind in material after Bxg5": a trailing anchor.
        rest = facts.text[match.end() :]
        end = _CLAUSE_END.search(rest)
        rest = rest[: end.start()] if end else rest
        trailing = _ANCHOR.search(rest)
        if trailing is not None:
            anchors = _sequence_anchor(rest, trailing, facts)
    return (
        [facts.positions[anchor] for anchor in anchors if anchor in facts.positions]
        if anchors
        else [facts.boards[0]],
        bool(anchors),
    )


def _preceding_named_moves(match: re.Match[str], facts: _ClaimEvidence) -> list[_MoveFact]:
    before = _clause_prefix(match, facts)
    move = _BEFORE_PREDICATE.search(before)
    if move is None:
        return []
    if len(move["named"]) == 2 and re.search(
        r"\b(?:on|to|from|at)\s*$", before[: move.start()], re.I
    ):
        return []
    # In "After X, ...", X supplies the position, not the capturing move.
    if re.search(r"\b(?:after|before)\s*$", before[: move.start()], re.I):
        return []
    return _named_moves(move, facts)


def _victim_square(fact: _MoveFact) -> chess.Square:
    if fact.board.is_en_passant(fact.move):
        return fact.move.to_square + (-8 if fact.piece.color == chess.WHITE else 8)
    return fact.move.to_square


def _result_board(fact: _MoveFact) -> chess.Board:
    board = fact.board.copy(stack=False)
    board.push(fact.move)
    return board


def _quiet_reason(match: re.Match[str], facts: _ClaimEvidence) -> None:
    for fact in _named_moves(match, facts):
        after = _result_board(fact)
        destination = fact.move.to_square
        piece_type = _PIECE_TYPES[match["piece"].lower()]
        if match["defence"]:
            if match["target"] is None:
                continue
            square = chess.parse_square(match["target"])
            piece = after.piece_at(square)
            if (
                piece == chess.Piece(piece_type, fact.piece.color)
                and fact.board.is_attacked_by(not fact.piece.color, square)
                and square in after.attacks(destination)
            ):
                return
        elif fact.piece.piece_type == piece_type:
            if (
                match["centre_place"]
                and destination in _CENTRE
                and "in the centre" in match[0].lower()
            ):
                return
            if (
                match["centre_attack"]
                and "attack a new square" in match[0].lower()
                and (
                    (after.attacks(destination) - fact.board.attacks(fact.move.from_square))
                    & _CENTRE
                )
            ):
                return
            if (
                not match["centre_place"]
                and not match["centre_attack"]
                and match["rescue"]
                and destination == chess.parse_square(match["rescue"])
            ):
                if fact.board.is_attacked_by(not fact.piece.color, fact.move.from_square):
                    return
    raise _reject("unsupported_claim", f"states an unproved move reason: {match[0]!r}")


def _board_score(match: re.Match[str], facts: _ClaimEvidence) -> None:
    if not any(len(fact.prefix) == 1 for fact in _named_moves(match, facts)):
        raise _reject(
            "move_not_verified", f"states a candidate score for a later move: {match[0]!r}"
        )
    if match["first"]:
        if facts.rank_one and any(
            fact.move == facts.best_move for fact in _named_moves(match, facts)
        ):
            return
    elif match["level"]:
        if any(abs(score) <= EVALUATION_TOLERANCE_CP for score in facts.board_scores):
            return
    elif match["same"]:
        if 0 in facts.differences:
            return
    else:
        score = centipawns(match)
        if match["ahead"]:
            score = -score
        known = facts.board_scores if (match["ahead"] or match["advantage"]) else facts.differences
        if match["direction"] and match["direction"].lower() == "more":
            score = -score
        if any(abs(score - value) <= EVALUATION_TOLERANCE_CP for value in known):
            return
    raise _reject("evaluation_not_supported", f"states an unrecorded score: {match[0]!r}")


def _comparison_score(match: re.Match[str], facts: _ClaimEvidence) -> None:
    value = centipawns(match)
    if match["direction"].lower() == "better":
        value = -value
    if not any(abs(value - known) <= EVALUATION_TOLERANCE_CP for known in facts.differences):
        raise _reject("evaluation_not_supported", f"states an unrecorded difference: {match[0]!r}")


def _capture_advice(match: re.Match[str], facts: _ClaimEvidence) -> None:
    if not any(fact.victim is not None for fact in facts.moves):
        raise _reject("move_type_not_supported", f"describes an unproved capture: {match[0]!r}")


def _ahead_after_captures(match: re.Match[str], facts: _ClaimEvidence) -> None:
    if not any(
        _advantage(board, not facts.learner) > _advantage(facts.boards[0], not facts.learner)
        for board in facts.boards
    ):
        raise _reject("material_not_supported", f"states an unproved gain: {match[0]!r}")


def _wins_it(match: re.Match[str], facts: _ClaimEvidence) -> None:
    if not any(fact.victim is not None for fact in _named_moves(match, facts)):
        raise _reject("material_not_supported", f"states an unproved win: {match[0]!r}")


def _template_event(match: re.Match[str], facts: _ClaimEvidence) -> None:
    for fact in _named_moves(match, facts):
        if match["promoted"]:
            if fact.move.promotion == _PIECE_TYPES[match["promoted"].lower()]:
                return
        elif match["castle"]:
            side = match["castle"].lower()
            if (
                side == "kingside"
                and fact.board.is_kingside_castling(fact.move)
                or side == "queenside"
                and fact.board.is_queenside_castling(fact.move)
            ):
                return
        elif match["mate"]:
            if fact.gives_mate:
                return
        elif match["check"]:
            if fact.gives_check:
                return
        elif match["piece"]:
            if fact.piece.piece_type == _PIECE_TYPES[
                match["piece"].lower()
            ] and fact.move.to_square == chess.parse_square(match["destination"]):
                return
    raise _reject("move_type_not_supported", f"states an unproved move event: {match[0]!r}")


_I = re.IGNORECASE
_RULES: tuple[tuple[re.Pattern[str], _Handler], ...] = (
    (
        re.compile(
            rf"{_TEMPLATE_MOVE}\s+(?:promotes the pawn to a (?P<promoted>queen|rook|bishop|knight)"
            r"|castles (?P<castle>kingside|queenside)"
            r"|(?P<mate>gives checkmate)|(?P<check>puts the opposing king in check)"
            rf"|moves the {_PIECE}\s+to\s+(?P<destination>{_SQ}))\b",
            _I,
        ),
        _template_event,
    ),
    (
        re.compile(
            rf"{_TEMPLATE_MOVE}\s+(?:(?P<defence>defends)\s+the\s+attacked\s+"
            rf"|(?P<centre_place>places)\s+the\s+|(?P<centre_attack>lets)\s+the\s+"
            rf"|moves\s+the\s+attacked\s+){_PIECE}"
            rf"(?:\s+on\s+(?P<target>{_SQ})|\s+in\s+the\s+centre"
            rf"|\s+attack\s+a\s+new\s+square\s+in\s+the\s+centre|\s+to\s+(?P<rescue>{_SQ}))\b",
            _I,
        ),
        _quiet_reason,
    ),
    (
        re.compile(
            rf"{_TEMPLATE_MOVE}\s+(?:(?P<first>is the engine's first choice)"
            r"|(?P<level>keeps the score level)|(?P<same>scores the same as line 1)"
            r"|(?:(?P<advantage>keeps an advantage of)|(?P<ahead>leaves the opponent ahead by)"
            rf"|scores)\s+(?:{EVALUATION.pattern})(?:\s+(?P<direction>less|more)\s+than\s+line\s+1)?)",
            _I,
        ),
        _board_score,
    ),
    (
        re.compile(
            rf"(?:{EVALUATION.pattern})\s+(?P<direction>worse|better)\s+than\s+line\s+1",
            _I,
        ),
        _comparison_score,
    ),
    (
        re.compile(
            rf"\b(?P<actor>you|your opponent|the opponent|the learner|the side to move)\s+"
            rf"(?P<role>played|chose|plays?)\s+{_TEMPLATE_MOVE}",
            _I,
        ),
        _named_role,
    ),
    (
        re.compile(
            rf"\b(?:the\s+)?best\s+move\s+(?:is\s+)?{_TEMPLATE_MOVE}",
            _I,
        ),
        _named_role,
    ),
    (
        re.compile(rf"{_TEMPLATE_MOVE}\s+(?:is|was)\s+(?:the\s+)?best(?:\s+move)?\b", _I),
        _named_role,
    ),
    (re.compile(rf"{_TEMPLATE_MOVE}\s+wins\s+it\b", _I), _wins_it),
    (
        re.compile(
            r"\b(?:check the opponent's captures before moving"
            r"|before moving, check what can be taken)\b",
            _I,
        ),
        _capture_advice,
    ),
    (
        re.compile(r"\bcome out ahead after the captures\b", _I),
        _ahead_after_captures,
    ),
    (
        re.compile(
            r"\b(?:(?P<side>white|black)\s+(?:is\s+)?to\s+(?:move|play)"
            r"|it\s+is\s+(?P<side2>white|black)'s\s+(?:move|turn))\b",
            _I,
        ),
        _side_to_move,
    ),
    (
        re.compile(
            rf"{SIDE_MOVE}(?:{UCI_TOKEN}|{_SAN_TOKEN})",
            _I,
        ),
        _side_move,
    ),
    (re.compile(UCI_TOKEN), _uci_move),
    (re.compile(_SAN_TOKEN), _san_move),
    (MATE_IN, _mate_in),
    (
        re.compile(
            r"\b(?:material\s+(?:balance\s+)?(?:is|was|stays|remains)\s+(?:now\s+|still\s+)?"
            r"(?P<equal>equal|even|level|balanced)"
            r"|(?P<who>white|black|you|your\s+opponent|the\s+opponent|the\s+learner"
            r"|the\s+side\s+to\s+move)\s+"
            r"(?:is|are|was|were|will\s+be|would\s+be|stays|remains)\s+(?:now\s+|still\s+)?"
            r"(?P<direction>up|down|ahead|behind)\s+(?:by\s+)?"
            r"(?:(?:(?P<count>a|an|the|one|two|three|four|five|six|seven|eight|\d+)\s+)?"
            r"(?P<unit>pawns?|points?|knight|bishop|rook|queen|exchange)"
            r"(?P<more>(?:\s+and\s+(?:a|an|one|two|three|\d+)\s+"
            r"(?:pawns?|knights?|bishops?|rooks?|queens?))*)"
            r"(?:\s+(?:of|in)\s+material)?|in\s+material))\b",
            _I,
        ),
        _material_balance,
    ),
    (
        re.compile(
            r"\b(?:attack(?:s|ed|ing)?|threaten(?:s|ed|ing)?)\s+(?:the\s+|a\s+|an\s+)?"
            r"(?P<undefended>undefended\s+)?"
            + _COLOUR
            + _PIECE
            + rf"(?:\s+on\s+(?P<square>{_SQ}))?\b",
            _I,
        ),
        _attack,
    ),
    (
        re.compile(
            rf"\b(?:(?P<subject>{_GRAMMAR_SIDE})\s+(?:can\s+|will\s+|may\s+)?)?"
            r"(?P<material_verb>win|wins|winning|won|gain|gains|gaining|gained|lose|loses|losing|lost"
            r"|drop|drops|dropping|dropped|hang|hangs|hanging|hung"
            r"|sacrifice|sacrifices|sacrificing|sacrificed|take|takes|taken|took"
            r"|captur(?:e|es|ed|ing))\s+"
            + _COUNT
            + _COLOUR
            + r"(?P<object>(?:king|queen|rook|bishop|knight|pawn)s?|exchange|material)"
            + rf"(?:\s+on\s+(?P<square>{_SQ}))?\b"
            + r"(?!\s+on\s+(?-i:[A-H][1-8])\b)",
            _I,
        ),
        _material,
    ),
    (
        # "+8.5 pawns for you", "you are worse by 2.1 pawns", "8.5 pawns in your favour".
        re.compile(
            rf"(?:(?P<score_side>{_GRAMMAR_SIDE})\s+(?:is|are)\s+"
            r"(?P<score_direction>better|worse|ahead|behind)\s+by\s+)?"
            rf"(?:{EVALUATION.pattern})(?:\s+for\s+(?P<for_side>{_GRAMMAR_SIDE})"
            r"|\s+in\s+(?P<favour_side>your|the\s+learner's|the\s+opponent's"
            r"|your\s+opponent's|their|white's|black's)\s+favou?r\b)?",
            _I,
        ),
        _evaluation,
    ),
    (
        re.compile(
            rf"\bking\s+on\s+(?P<square>{_SQ})\s+is\s+checkmated\s+after\s+the\s+"
            r"(?P<mating_piece>queen|rook|bishop|knight|pawn|king)\s+move\b",
            _I,
        ),
        _mated_king,
    ),
    (
        re.compile(
            r"\b" + _COLOUR + _PIECE + rf"(?:\s+on\s+(?P<square>{_SQ}))?"
            r"\s+(?:is\s+|was\s+|is left\s+|was left\s+)?(?:hanging|hangs|hung|en\s+prise"
            r"|undefended)\b",
            _I,
        ),
        _hanging,
    ),
    (
        re.compile(
            _COLOUR
            + _PIECE
            + rf"\s+(?:from\s+(?P<origin>{_SQ})\s+)?(?:to|onto|into)\s+(?P<target>{_SQ})\b",
            _I,
        ),
        _piece_to,
    ),
    (
        re.compile(
            rf"\b(?P<origin>{_SQ})[-\s]+{_PIECE}\s+captures?\s+on\s+(?P<target>{_SQ})\b", _I
        ),
        _piece_captures,
    ),
    (re.compile(rf"\b(?P<square>{_SQ})[-\s]+{_PIECE}\b", _I), _square_piece),
    (
        re.compile(
            rf"\b(?P<owner>{_GRAMMAR_SIDE})\s+(?:has|have)\s+(?:a|an|the)\s+"
            + _COLOUR
            + _PIECE
            + rf"\s+on\s+(?P<square>{_SQ})\b",
            _I,
        ),
        _piece,
    ),
    (
        re.compile(r"\b" + _COLOUR + _PIECE + rf"(?:\s+(?:on|from)\s+(?P<square>{_SQ}))?\b", _I),
        _piece,
    ),
    (re.compile(r"\bstalemate[sd]?\b", _I), _stalemate),
    (re.compile(r"\b(?:checkmat(?:e|es|ed|ing)|mat(?:e|es|ed|ing))\b", _I), _mate_word),
    (
        re.compile(rf"\b(?:check|checks|checking)\b(?!\s+(?:{_VERB_OBJECT_WORDS})\b)", _I),
        _check_word,
    ),
    (
        re.compile(r"\bcastl(?:e|es|ed|ing)\b", _I),
        _move_kind(lambda fact: fact.board.is_castling(fact.move), "castling"),
    ),
    (
        re.compile(r"\ben\s+passant\b", _I),
        _move_kind(lambda fact: fact.board.is_en_passant(fact.move), "en passant capture"),
    ),
    (
        re.compile(r"\bpromot(?:e|es|ed|ing|ion|ions)\b", _I),
        _move_kind(lambda fact: fact.move.promotion is not None, "promotion"),
    ),
    (
        re.compile(r"\b(?:captur(?:e|es|ed|ing)|takes|took|taking)\b", _I),
        _capture_kind,
    ),
    (
        re.compile(
            r"\b(?P<tactic>fork(?:s|ed|ing)?|pin(?:s|ned|ning)?|skewer(?:s|ed|ing)?"
            r"|discovered|back[-\s]rank|overload(?:s|ed|ing)?)\b",
            _I,
        ),
        _tactic,
    ),
    (re.compile(rf"\b{_SQ}\b"), _square),
)

# These rules check a name, token, or unrelated fact, not what a piece does.
_NON_PIECE_RULES = {
    _piece,
    _square_piece,
    _square,
    _san_move,
    _uci_move,
    _capture_kind,
    _side_move,
    _named_role,
    _board_score,
    _comparison_score,
}

# Chess-looking residue no rule placed: a bare colour word, a square fused into
# a longer token, a malformed piece move, or castling notation.
_UNPARSED = re.compile(
    r"\b(?:white|black)\b|[a-hA-H][1-8]|\b[KQRBN]x?[a-z]\d+\b|O-O|0-0|\bcastl", _I
)


def _validate_claim_text(text: str, facts: _ClaimEvidence) -> None:
    """Check every chess fact in ``text`` against one evidence item and its boards."""
    remaining = text.replace("’", "'").replace("‘", "'")
    facts.text = remaining
    predicates = facts.piece_arguments
    predicates.clear()
    move_mentioned = False
    for pattern, handler in _RULES:
        binding_only = handler in _NON_PIECE_RULES

        def check(match: re.Match[str]) -> str:
            nonlocal move_mentioned
            handler(match, facts)
            move_mentioned |= handler is _san_move or handler is _uci_move
            if not binding_only or (handler is _piece and match.groupdict().get("owner")):
                predicates.append(match.span())
            return " " * len(match[0])

        remaining = pattern.sub(check, remaining)
    residue = _UNPARSED.search(remaining)
    if residue is not None:
        raise _reject(
            "unparsed_chess_token",
            f"contains a chess token outside the claim grammar: {residue[0]!r}",
        )
    _check_claim(remaining, ClaimFacts(), predicates)
    literal = EVALUATION.sub(lambda match: " " * len(match[0]), facts.text)
    literal = blank_phrases(literal, _FACTOR_NAMES)
    pieces = [match.span() for match in _PROSE_PIECE.finditer(literal)]
    _check_vocabulary(remaining, facts.text)
    if unread := _unread_piece_reference(
        facts.text,
        pieces,
        predicates,
        may_refer_to_piece=bool(pieces) or move_mentioned,
    ):
        raise _reject("unrecognised_claim", unread)
