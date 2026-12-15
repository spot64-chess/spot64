"""Claim text may state only chess facts its cited evidence or board proves.

Each scenario is a real position with evidence payloads shaped like
``learning/evidence/composer.py`` output. Adversarial texts imitate LLM
inventions; correct texts state only what the payload and boards prove.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import chess
import pytest
from chess_lesson_spec import Diagnosis, ExplanationClaim

from spot64.chess.analysis.models import EngineAnalysis
from spot64.explanations import assembly
from spot64.explanations.assembly import resolve_explanation, template_fallback_counts
from spot64.explanations.board_lines import (
    board_lines_grounding,
    build_board_lines_facts,
    scored_legal_lines,
    template_board_explanation,
)
from spot64.explanations.validator import (
    EVALUATION_TOLERANCE_CP,
    REJECTION_REASONS,
    GroundedExplanationContext,
    GroundedExplanationValidationError,
    validate_generated_explanation,
)
from spot64.learning.evidence.models import Evidence
from spot64.providers.llm import ExplanationRequest, GeneratedExplanation, LLMProviderError
from spot64.providers.llm.contracts import FrameChoiceRequest


@dataclass(frozen=True)
class Scenario:
    fen: str
    evidence: Evidence
    verified_lines: tuple[tuple[str, ...], ...]


def _after(fen: str, san: str) -> str:
    board = chess.Board(fen)
    board.push_san(san)
    return board.fen()


def _scenario(evidence_id: str, fen: str, played: str, payload: dict[str, Any]) -> Scenario:
    full_payload = {
        "fast_analysis_id": "fast_fixture",
        "focused_analysis_id": "ea_fixture",
        "reply_analysis_id": "reply_fixture",
        "played_move": played,
        "before_fen": fen,
        "after_fen": _after(fen, played),
        **payload,
    }
    lines = tuple(
        tuple(full_payload[name]) for name in ("fast_line",) if name in full_payload
    ) + tuple((full_payload[name],) for name in ("best_move",) if name in full_payload)
    return Scenario(
        fen=fen,
        evidence=Evidence(
            evidence_id=evidence_id,
            kind="fixture",
            position_id="pos_fixture",
            engine_analysis_id="ea_fixture",
            claim="fixture evidence",
            payload=full_payload,
        ),
        verified_lines=lines,
    )


# 1.e4 e5 2.d3 Qg5: White missed Bxg5 and played Nf3.
MISSED_CAPTURE = _scenario(
    "ev_capture",
    "rnb1kbnr/pppp1ppp/8/4p1q1/4P3/3P4/PPP2PPP/RNBQKBNR w KQkq - 1 3",
    "Nf3",
    {
        "missed_type": "capture",
        "best_move": "c1g5",
        "fast_line": ["c1g5"],
        "captured_square": "g5",
        "captured_piece": "q",
        "material_gain": 9,
        "exchange_gain": 9,
        "swing_cp": 850,
        "focused_line": ["g5g6"],
        "focused_multipv": [{"pv": ["g5g6"], "score_cp": -120}],
    },
)

# 1.f3 e5 2.g4?? allows Qh4#.
ALLOWED_MATE = _scenario(
    "ev_mate",
    "rnbqkbnr/pppp1ppp/8/4p3/8/5P2/PPPPP1PP/RNBQKBNR w KQkq - 0 2",
    "g4",
    {
        "blunder_type": "allowed_mate",
        "mating_line": ["d8h4"],
        "proving_line": ["d8h4"],
        "mate_in": 1,
        "after_score_mate": 1,
        "swing_cp": 10000,
    },
)

# 1.e4 e5 2.Ba6?? hangs the bishop to bxa6.
HANGING_PIECE = _scenario(
    "ev_hanging",
    "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
    "Ba6",
    {
        "blunder_type": "hanging_piece_lost",
        "hanging_square": "a6",
        "hanging_piece": "B",
        "proving_line": ["b7a6"],
        "threat_move": "b7a6",
        "material_gain": 3,
        "exchange_gain": 3,
        "swing_cp": 300,
    },
)


def _validate(scenario: Scenario, text: str) -> None:
    context = GroundedExplanationContext(
        fen=scenario.fen,
        evidence=(scenario.evidence,),
        verified_lines={scenario.evidence.evidence_id: scenario.verified_lines},
        requested_hint_level=3,
    )
    generated = GeneratedExplanation(
        claims=(
            ExplanationClaim(
                text=text,
                evidence_ref=scenario.evidence.evidence_id,
                disclosure_level=1,
            ),
        )
    )
    validate_generated_explanation(generated, context)


CORRECT = [
    (MISSED_CAPTURE, "You played Nf3, but Bxg5 captures the queen on g5."),
    (MISSED_CAPTURE, "The engine line begins with c1g5, winning the black queen on g5."),
    (MISSED_CAPTURE, "White to move wins material: the bishop on c1 takes the queen."),
    (MISSED_CAPTURE, "Missing it costs about 8.5 pawns."),
    (MISSED_CAPTURE, "The swing is 850 centipawns."),
    (MISSED_CAPTURE, "Your bishop to g5 wins the queen."),
    (MISSED_CAPTURE, "A swing of 8.4 pawns is within the stated tolerance."),
    (MISSED_CAPTURE, "The queen is worth 9 pawns."),
    (MISSED_CAPTURE, "The black queen on g5 is worth 9 pawns."),
    (MISSED_CAPTURE, "Bxg5 wins the queen, which is worth 9 pawns."),
    (MISSED_CAPTURE, "Bxg5 wins the queen which is worth 9 pawns."),
    (ALLOWED_MATE, "After g4, Black replies Qh4#, mate in 1."),
    (ALLOWED_MATE, "Your move g4 allows the opponent's queen to h4 with checkmate."),
    (ALLOWED_MATE, "It is White's turn, and g2g4 allows mate in one."),
    (ALLOWED_MATE, "The king on e1 is checkmated after the queen move."),
    (HANGING_PIECE, "After Ba6, your bishop on a6 is left hanging: bxa6 wins it."),
    (HANGING_PIECE, "The b7 pawn captures on a6 and wins a bishop worth 3 pawns."),
    (HANGING_PIECE, "Check the opponent's captures before moving."),
]

ADVERSARIAL = [
    # Invented moves: legal but in no verified line or payload field.
    (MISSED_CAPTURE, "Qh5 was the best move.", "move_not_verified"),
    (ALLOWED_MATE, "Black should answer with Qg5.", "move_not_verified"),
    (MISSED_CAPTURE, "Your knight to c3 was stronger.", "move_not_verified"),
    # Illegal moves in text.
    (MISSED_CAPTURE, "Nxd5 wins a pawn.", "illegal_move"),
    (MISSED_CAPTURE, "e1e3 secures the king.", "illegal_move"),
    # Wrong piece, wrong square, wrong colour.
    (MISSED_CAPTURE, "The knight on c1 takes the queen.", "piece_not_on_square"),
    (MISSED_CAPTURE, "The queen on h4 was the target.", "piece_not_on_square"),
    (HANGING_PIECE, "The black bishop on a6 is hanging.", "piece_not_on_square"),
    (MISSED_CAPTURE, "Your queen on g5 is attacked.", "piece_not_on_square"),
    (MISSED_CAPTURE, "The weakness on f7 decides.", "square_not_in_evidence"),
    # Invented evaluations.
    (MISSED_CAPTURE, "Missing Bxg5 costs 3.2 pawns.", "evaluation_not_supported"),
    (MISSED_CAPTURE, "The position is +150 cp for Black.", "evaluation_not_supported"),
    (MISSED_CAPTURE, "Bxg5 leads to mate in 2.", "mate_not_supported"),
    (ALLOWED_MATE, "Qh4# is mate in 2.", "mate_not_supported"),
    # Wrong side to move.
    (MISSED_CAPTURE, "Black to move can save the queen.", "wrong_side_to_move"),
    (MISSED_CAPTURE, "It is Black's turn here.", "wrong_side_to_move"),
    (ALLOWED_MATE, "White replies Qh4#.", "wrong_side_to_move"),
    # Invented material, checks, tactics and move types.
    (HANGING_PIECE, "bxa6 wins the queen.", "material_not_supported"),
    (HANGING_PIECE, "bxa6 wins a pawn.", "material_not_supported"),
    (MISSED_CAPTURE, "Bxg5+ wins the queen.", "check_not_supported"),
    (MISSED_CAPTURE, "Bxg5 is a fork.", "tactic_not_supported"),
    (MISSED_CAPTURE, "Bxg5 is a back-rank tactic.", "tactic_not_supported"),
    (MISSED_CAPTURE, "Bxg5 is a back rank tactic.", "tactic_not_supported"),
    (MISSED_CAPTURE, "Castling was safer.", "move_type_not_supported"),
    # Regression coverage: texts that crashed the validator or slipped past it.
    (MISSED_CAPTURE, "The bishop can capture the queen on G5.", "unparsed_chess_token"),
    (MISSED_CAPTURE, "The knight wins the queen on G5.", "unparsed_chess_token"),
    (MISSED_CAPTURE, "Play e4e4 now.", "illegal_move"),
    (MISSED_CAPTURE, "The learner is up a rook.", "material_not_supported"),
    (MISSED_CAPTURE, "The side to move is up a rook.", "material_not_supported"),
    (MISSED_CAPTURE, "The learner's queen on g5 is attacked.", "piece_not_on_square"),
    (MISSED_CAPTURE, "The side to move's queen on g5 is attacked.", "piece_not_on_square"),
    (MISSED_CAPTURE, "The evaluation drops to 7.4.", "evaluation_not_supported"),
    (MISSED_CAPTURE, "The evaluation is –2.3.", "evaluation_not_supported"),
    (MISSED_CAPTURE, "Bxg5, scored 0.41, keeps the queen safe.", "evaluation_not_supported"),
    (MISSED_CAPTURE, "The queen is worth 5 pawns.", "material_not_supported"),
    (MISSED_CAPTURE, "The white queen on g5 is worth 9 pawns.", "piece_not_on_square"),
    (MISSED_CAPTURE, "The black queen on g4 is worth 9 pawns.", "piece_not_on_square"),
    # Chess tokens outside the grammar.
    (MISSED_CAPTURE, "White is completely winning here.", "unparsed_chess_token"),
    (MISSED_CAPTURE, "Play Ng1-f3 now.", "unparsed_chess_token"),
]


@pytest.mark.parametrize(
    "text",
    [
        "The learner's opponent has a queen on g5.",
        "The swing is 8.50.",
        "The side to move can win the queen.",
    ],
)
def test_prompt_side_names_and_unsigned_evaluations_pass_when_grounded(text: str) -> None:
    _validate(MISSED_CAPTURE, text)


@pytest.mark.parametrize(("scenario", "text"), CORRECT)
def test_grounded_claim_text_passes(scenario: Scenario, text: str) -> None:
    _validate(scenario, text)


@pytest.mark.parametrize(("scenario", "text", "reason"), ADVERSARIAL)
def test_ungrounded_claim_text_is_rejected(scenario: Scenario, text: str, reason: str) -> None:
    with pytest.raises(GroundedExplanationValidationError) as raised:
        _validate(scenario, text)
    assert raised.value.reason == reason
    assert raised.value.reason in REJECTION_REASONS


def test_fixture_sets_meet_the_issue_minimums() -> None:
    assert len(ADVERSARIAL) >= 15
    assert len(CORRECT) >= 10


def test_evaluation_tolerance_boundary() -> None:
    within = (850 - EVALUATION_TOLERANCE_CP) / 100
    _validate(MISSED_CAPTURE, f"The swing is {within:.2f} pawns.")
    with pytest.raises(GroundedExplanationValidationError) as raised:
        _validate(MISSED_CAPTURE, f"The swing is {within - 0.01:.2f} pawns.")
    assert raised.value.reason == "evaluation_not_supported"


@pytest.mark.parametrize(
    "text",
    [
        "Pause to compare the two ideas.",
        "Stay calm and don't get distracted.",
        "Keep pushing forward with your plan.",
        "The swing is 8.50 pawns. It stings.",
        # A tone frame is read as its own sentence; "Plan B" names no bishop (#381).
        "The swing is 8.50 pawns. That one stings.",
        "Plan B: stay calm.",
    ],
)
def test_text_without_chess_predicates_passes(text: str) -> None:
    _validate(MISSED_CAPTURE, text)


@pytest.mark.parametrize(
    "text",
    [
        "Slow down and compare forcing moves before you commit.",
        "Your queen is trapped.",
        "This is the best plan.",
        "The bishop defends everything.",
        "You chose wisely because it was stronger.",
        "Bxg5 lures the queen away.",
        "Nf3 pulls the king out.",
        "Bxg5 drives the queen back.",
        "Nf3 chases the queen.",
        "Nf3 coaxes the queen forward.",
        "Nf3 goes after the queen.",
        "Bxg5 takes aim at the queen.",
        "Nf3 closes in on the queen.",
        "The queen is lured away.",
        "After Bxg5, the queen runs away.",
        "After Bxg5 the queen must retreat.",
        "Bxg5! The queen must retreat.",
        "The queen is tempted forward.",
        "The queen runs away.",
        "Bxg5 is after the queen.",
        "Bxg5 is   after the queen.",
        "The queen, after Bxg5, runs away.",
        "The queen with Bxg5 runs away.",
        "Bxg5 is about the queen.",
        "Bxg5 is beyond the queen.",
        "Bxg5 is through the queen.",
        "Bxg5 involves the queen.",
        "Watch how the queen gets chased.",
        "Notice that the queen must retreat.",
        "See how the queen runs away.",
        "Keep an eye on the queen. Bxg5 lures it away.",
        "Bxg5 wins the queen, and it runs away.",
        "Bxg5 wins the queen, luring it out.",
        "Bxg5 wins the queen: it runs away.",
        "Bxg5 wins the queen (which runs away).",
        "Bxg5 wins the queen when the king runs away.",
        "Bxg5 wins the queen since the king is lured out.",
        "Bxg5 wins the queen or lures the king out.",
        "Bxg5 wins the queen in a way that lures the king out.",
        "Bxg5 wins the queen, with the king lured out.",
        "Nf3 chases him.",
        "Bxg5 chases them.",
        "Nf3 chases it.",
        "Bxg5 wins the queen. It looks like it was lured out.",
        "They are better prepared, chasing your king.",
        "Bxg5 captures the queen on g5 and chases the king.",
        "Bxg5 wins the queen and lures the king out.",
        "Bxg5 wins the queen because the king is lured out.",
        "Bxg5 wins the queen as the king runs away.",
        "Bxg5 wins the queen as it runs away.",
        "Bxg5 wins the queen after the king runs away.",
        "Bxg5 wins the queen, then the queen runs away.",
        "Bxg5 wins the queen then the queen runs away.",
        "Bxg5 wins the queen and the queen runs away.",
        "Bxg5 wins the queen, which now runs away.",
        "Bxg5 wins the queen that runs away.",
        "Bxg5 wins the queen, That runs away.",
        "Bxg5 wins the queen, so the queen runs away.",
        "You played Nf3 and lured the queen away.",
        "Never overlook the queen.",
        "Use the queen.",
        "The rooks on open or half-open files decide.",
        "Watch the queens entering enemy territory.",
        "Bxg5 kicks the horse.",
        "Bxg5 lures the monarch away.",
        "Bxg5 chases the Q away.",
        "Bxg5 wins the queen, who runs away.",
        "This one runs away.",
        "The latter runs away.",
        # "who" in a question is read unless it asks which side gains (#440).
        "Bxg5 wins the queen. Ask who runs away.",
    ],
)
def test_unknown_chess_predicate_rejects_claim(text: str) -> None:
    with pytest.raises(GroundedExplanationValidationError) as raised:
        _validate(MISSED_CAPTURE, text)
    assert raised.value.reason == "unrecognised_claim"


def test_capture_and_material_clauses_must_each_match_the_evidence() -> None:
    with pytest.raises(GroundedExplanationValidationError) as raised:
        _validate(HANGING_PIECE, "The c7 pawn captures on a6 and wins a bishop worth 3 pawns.")
    assert raised.value.reason == "move_not_verified"


@pytest.mark.parametrize("pronoun", ["it", "he", "she", "they", "him", "her", "them"])
def test_unread_pronoun_to_previously_checked_piece_falls_back(pronoun: str) -> None:
    with pytest.raises(GroundedExplanationValidationError) as raised:
        _validate(MISSED_CAPTURE, f"Bxg5 captures the queen on g5. Bxg5 lures {pronoun} away.")
    assert raised.value.reason == "unrecognised_claim"


@pytest.mark.parametrize(
    ("scenario", "text", "reason"),
    [
        (MISSED_CAPTURE, "The evaluation is -1.2.", "evaluation_not_supported"),
        (MISSED_CAPTURE, "The evaluation is -1.2 for you.", "evaluation_not_supported"),
        (MISSED_CAPTURE, "The evaluation is +1.2 for Black.", "evaluation_not_supported"),
        (MISSED_CAPTURE, "The swing is 1.2 pawns.", "evaluation_not_supported"),
        (MISSED_CAPTURE, "The evaluation is +8.5.", "evaluation_not_supported"),
        (HANGING_PIECE, "You win the bishop.", "material_not_supported"),
        (MISSED_CAPTURE, "The opponent wins the queen.", "material_not_supported"),
        (MISSED_CAPTURE, "Nf3 wins the queen.", "material_not_supported"),
        (MISSED_CAPTURE, "Your knight wins the queen.", "material_not_supported"),
        (MISSED_CAPTURE, "After Nf3, Bxg5 wins the queen.", "move_not_verified"),
        (MISSED_CAPTURE, "You played Bxg5.", "move_not_verified"),
        (MISSED_CAPTURE, "You played c1g5.", "move_not_verified"),
        (MISSED_CAPTURE, "White played Bxg5.", "move_not_verified"),
        (MISSED_CAPTURE, "Nf3 was best.", "move_not_verified"),
        (MISSED_CAPTURE, "The best move is Nf3.", "move_not_verified"),
        (MISSED_CAPTURE, "After Bxg5, Black replies Qg6.", "move_not_verified"),
        (MISSED_CAPTURE, "Your bishop on g5.", "piece_not_on_square"),
        (HANGING_PIECE, "After Ba6, your bishop on f1 is hanging.", "piece_not_on_square"),
        (MISSED_CAPTURE, "After Nf3, your bishop on g5.", "piece_not_on_square"),
        (MISSED_CAPTURE, "After Nf3, your knight on f3 is hanging.", "material_not_supported"),
        (MISSED_CAPTURE, "After Bxg5, material is equal.", "material_not_supported"),
        (MISSED_CAPTURE, "Your knight attacks the queen on g5.", "threat_not_supported"),
        (MISSED_CAPTURE, "Your bishop on c1 is hanging.", "material_not_supported"),
    ],
)
def test_claim_relationship_rejects_true_facts_combined_falsely(
    scenario: Scenario, text: str, reason: str
) -> None:
    with pytest.raises(GroundedExplanationValidationError) as raised:
        _validate(scenario, text)
    assert raised.value.reason == reason


@pytest.mark.parametrize(
    ("scenario", "text"),
    [
        (MISSED_CAPTURE, "The evaluation is +1.2 for White."),
        (MISSED_CAPTURE, "Black is worse by 1.2 pawns."),
        (MISSED_CAPTURE, "The swing is 8.5 pawns."),
        (MISSED_CAPTURE, "The best move is Bxg5."),
        (MISSED_CAPTURE, "You played g1f3."),
        (HANGING_PIECE, "The opponent wins your bishop."),
        (HANGING_PIECE, "Your bishop on a6 is hanging."),
        (HANGING_PIECE, "After Ba6, your bishop on a6 is hanging."),
    ],
)
def test_true_claim_relationships_still_pass(scenario: Scenario, text: str) -> None:
    _validate(scenario, text)


@pytest.mark.parametrize(
    ("fen", "lines", "rank", "text"),
    [
        (
            "k7/8/1QK5/8/8/8/8/8 w - - 0 1",
            [{"pv": ["b6c7"], "score_cp": 0}],
            1,
            "The continuation after 1.Qc7 ends in stalemate.",
        ),
        (
            "k7/8/8/8/8/8/8/4K2R w K - 0 1",
            [{"pv": ["e1g1"], "score_cp": 20}],
            1,
            "1.O-O castles kingside.",
        ),
        (
            "7k/8/8/8/3b4/8/8/R3K3 w - - 0 1",
            [{"pv": ["a1a2"], "score_cp": 50}],
            1,
            "1.Ra2 moves the attacked rook to a2.",
        ),
        (
            "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1",
            [{"pv": ["d1d8"], "score_mate": 1}, {"pv": ["g1f1"], "score_cp": 0}],
            2,
            "1.Kf1 keeps the score level.",
        ),
    ],
)
def test_quiet_and_terminal_template_branches(
    fen: str, lines: list[dict[str, Any]], rank: int, text: str
) -> None:
    board = chess.Board(fen)
    facts = build_board_lines_facts(
        board, scored_legal_lines(board, EngineAnalysis.from_search(board, raw_result=lines))
    )
    assert template_board_explanation(facts).claims[rank - 1].text == text


@pytest.mark.parametrize(
    ("rank", "text"),
    [
        (1, "1.a8=Q+ promotes the pawn to a rook."),
        (2, "1.O-O castles queenside."),
    ],
)
def test_template_promotion_piece_and_castling_direction_are_grounded(rank: int, text: str) -> None:
    board = chess.Board("4k3/P7/8/8/8/8/8/R3K2R w KQ - 0 1")
    lines = [
        {"pv": ["a7a8q"], "score_cp": 100},
        {"pv": ["e1g1"], "score_cp": 50},
    ]
    facts = build_board_lines_facts(
        board, scored_legal_lines(board, EngineAnalysis.from_search(board, raw_result=lines))
    )
    claim = template_board_explanation(facts).claims[rank - 1]
    generated = GeneratedExplanation(claims=(claim.model_copy(update={"text": text}),))
    with pytest.raises(GroundedExplanationValidationError) as raised:
        validate_generated_explanation(generated, board_lines_grounding(facts))
    assert raised.value.reason == "move_type_not_supported"


def test_claim_text_is_checked_against_its_own_evidence_only() -> None:
    other = MISSED_CAPTURE.evidence.model_copy(
        update={"evidence_id": "ev_other", "payload": {"swing_cp": 850}}
    )
    context = GroundedExplanationContext(
        fen=MISSED_CAPTURE.fen,
        evidence=(MISSED_CAPTURE.evidence, other),
        verified_lines={"ev_capture": MISSED_CAPTURE.verified_lines},
        requested_hint_level=3,
    )
    generated = GeneratedExplanation(
        claims=(
            ExplanationClaim(
                text="Bxg5 wins the queen.", evidence_ref="ev_other", disclosure_level=1
            ),
        )
    )
    with pytest.raises(GroundedExplanationValidationError) as raised:
        validate_generated_explanation(generated, context)
    assert raised.value.reason == "move_not_verified"


class _FrameProvider:
    model_identity = "ollama/fixture"

    def __init__(self, frames: list[int] | None = None, *, unavailable: bool = False) -> None:
        self._frames = frames
        self._unavailable = unavailable

    async def generate(self, request: ExplanationRequest) -> GeneratedExplanation:
        pytest.fail("lesson requests must choose frames, not generate prose")

    async def choose_frames(self, request: FrameChoiceRequest) -> object:
        if self._unavailable:
            raise LLMProviderError("fixture unavailable")
        frames = [request.frame_ids[0]] if self._frames is None else self._frames
        return {"frames": frames, "opener": None}


def _diagnosis() -> Diagnosis:
    return Diagnosis(
        primary="threat_processing.missed_capture",
        confidence=0.9,
        evidence_refs=[MISSED_CAPTURE.evidence.evidence_id],
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("provider", "reason"),
    [
        (_FrameProvider([]), "unrecognised_claim"),
        (_FrameProvider([-1]), "unsupported_claim"),
        (_FrameProvider(unavailable=True), "provider_error"),
    ],
)
async def test_template_fallback_is_logged_and_counted_by_reason(
    provider: _FrameProvider,
    reason: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    before = template_fallback_counts().get(reason, 0)
    template, _ = await resolve_explanation(
        _diagnosis(), [MISSED_CAPTURE.evidence], MISSED_CAPTURE.fen, environment={}
    )
    with caplog.at_level(logging.INFO, logger=assembly.__name__):
        explanation, _ = await resolve_explanation(
            _diagnosis(),
            [MISSED_CAPTURE.evidence],
            MISSED_CAPTURE.fen,
            local_provider=provider,
            environment={},
        )
    assert explanation == template
    assert template_fallback_counts()[reason] == before + 1
    records = [
        r for r in caplog.records if getattr(r, "event", None) == "explanation_template_fallback"
    ]
    assert [getattr(record, "reason", None) for record in records] == [reason]
    for record in records:
        assert "ea_fixture" not in record.getMessage()
        assert "g5" not in record.getMessage()


@pytest.mark.asyncio
async def test_accepted_frame_choice_is_not_counted_as_fallback() -> None:
    before = template_fallback_counts()
    explanation, outcome = await resolve_explanation(
        _diagnosis(),
        [MISSED_CAPTURE.evidence],
        MISSED_CAPTURE.fen,
        local_provider=_FrameProvider(),
        environment={},
    )
    assert outcome.kind == "accepted"
    assert "Bxg5" in explanation.text and "queen on g5" in explanation.text
    assert template_fallback_counts() == before


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("scenario", "code"),
    [
        (MISSED_CAPTURE, "threat_processing.missed_capture"),
        (HANGING_PIECE, "board_awareness.hanging_piece"),
    ],
)
async def test_template_wording_satisfies_the_claim_grammar(scenario: Scenario, code: str) -> None:
    """The deterministic floor's own sentences must pass the grammar it backs up."""
    template, _ = await resolve_explanation(
        Diagnosis(primary=code, confidence=0.9, evidence_refs=[scenario.evidence.evidence_id]),
        [scenario.evidence],
        scenario.fen,
        environment={},
    )
    _validate(scenario, template.text)


# 1.e4 e5 2.d4 d5 3.dxe5 dxe4 with queens facing on the open d-file: Qxd8+ Kxd8
# trades queens, so neither side keeps any material.
QUEEN_TRADE = _scenario(
    "ev_trade",
    "rnbqkbnr/ppp2ppp/8/4p3/4P3/8/PPP2PPP/RNBQKBNR w KQkq - 0 4",
    "Nf3",
    {"fast_line": ["d1d8", "e8d8"], "best_move": "d1d8"},
)


@pytest.mark.parametrize(
    "text",
    [
        "Over this line the side to move wins material.",
        "1.Qxd8+ wins the queen.",
        "The opponent wins material.",
    ],
)
def test_an_equal_trade_wins_no_material(text: str) -> None:
    with pytest.raises(GroundedExplanationValidationError) as raised:
        _validate(QUEEN_TRADE, text)
    assert raised.value.reason == "material_not_supported"


# A bishop takes a rook and the king takes back: White wins the exchange.
EXCHANGE_WON = _scenario(
    "ev_exchange",
    "7k/6r1/8/8/8/8/1B6/4K3 w - - 0 1",
    "Kd2",
    {"fast_line": ["b2g7", "h8g7"], "best_move": "b2g7"},
)


@pytest.mark.parametrize(
    "text",
    ["Over this line White wins the exchange.", "1.Bxg7+ wins the exchange."],
)
def test_a_rook_for_a_minor_piece_wins_the_exchange(text: str) -> None:
    _validate(EXCHANGE_WON, text)


def test_winning_a_queen_is_not_winning_the_exchange() -> None:
    with pytest.raises(GroundedExplanationValidationError) as raised:
        _validate(MISSED_CAPTURE, "You win the exchange.")
    assert raised.value.reason == "material_not_supported"


def test_a_named_move_loses_the_piece_the_reply_takes() -> None:
    _validate(HANGING_PIECE, "Ba6 loses the bishop.")


# White's bishop later takes Black's loose bishop, so White's king move loses nothing.
BISHOP_WON_LATER = _scenario(
    "ev_later_win",
    "7k/1b6/8/8/8/8/6B1/4K3 w - - 0 1",
    "Kd2",
    {
        "focused_line": ["h8g8", "g2b7"],
        "focused_multipv": [{"pv": ["h8g8", "g2b7"], "score_cp": 300}],
    },
)


@pytest.mark.parametrize(
    ("scenario", "text"),
    [
        # The mover's own later capture is not a loss.
        (BISHOP_WON_LATER, "Kd2 loses the bishop."),
        (BISHOP_WON_LATER, "Kd2 loses material."),
        (BISHOP_WON_LATER, "Bxb7 loses the bishop."),
        # No reply follows the named capture, so no other move may stand in for it.
        (MISSED_CAPTURE, "Bxg5 loses the queen."),
        # The reply takes a bishop, not a knight.
        (HANGING_PIECE, "Ba6 loses the knight."),
    ],
)
def test_a_named_move_loses_only_what_the_opponent_takes(scenario: Scenario, text: str) -> None:
    with pytest.raises(GroundedExplanationValidationError) as raised:
        _validate(scenario, text)
    assert raised.value.reason == "material_not_supported"


@pytest.mark.parametrize("text", ["Bxb7 wins the bishop.", "White wins the bishop."])
def test_the_later_capture_is_still_a_win_for_its_mover(text: str) -> None:
    _validate(BISHOP_WON_LATER, text)
