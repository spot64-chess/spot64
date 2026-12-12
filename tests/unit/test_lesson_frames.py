"""Frame wording is checked by construction, not by the legacy prose parser."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import chess
import pytest
from chess_lesson_spec import Diagnosis
from pydantic import ValidationError

from spot64.explanations.facts import MAX_LINE_PLIES
from spot64.explanations.lesson_frame_proofs import LessonFrameEvidence, SentencePremise
from spot64.explanations.lesson_frames import (
    LessonFrameOffer,
    LessonFrameOffers,
    build_lesson_frame_offers,
    render_lesson_frame_choice,
)
from spot64.explanations.validator import GroundedExplanationValidationError
from spot64.learning.evidence.models import Evidence
from tests.unit.test_narrator_facts import _CASES, _FEN, _diagnoses, _missed_capture


@pytest.fixture
def capture() -> tuple[Diagnosis, list[Evidence]]:
    return _missed_capture()


def _codes(menu: LessonFrameOffers) -> set[str]:
    return {offer.code for offer in (*menu.frames, *menu.openers)}


def _with_payload(diagnosis: Diagnosis, evidence: list[Evidence], **updates: Any) -> list[Evidence]:
    return [
        item.model_copy(update={"payload": item.payload | updates})
        if item.evidence_id in diagnosis.evidence_refs
        else item
        for item in evidence
    ]


async def _detected(case_name: str, code: str) -> tuple[Diagnosis, list[Evidence], str]:
    _, board, evidence, san, swing = next(case for case in _CASES if case[0] == case_name)
    diagnosis = next(d for d in await _diagnoses(evidence, san, swing) if d.primary == code)
    return diagnosis, evidence, board.fen()


@pytest.mark.parametrize(
    ("case", "code", "lead", "text", "label", "mutation"),
    [
        (
            "hanging-and-direct-threat",
            "board_awareness.hanging_piece",
            "D1",
            "wins",
            "a hanging piece",
            {"hanging_square": "a1"},
        ),
        (
            "motif-holdout-0-tactics.skewer",
            "threat_processing.missed_check",
            "D2",
            "gives check",
            "a missed check",
            {"missed_type": "capture"},
        ),
        (
            "missed-capture",
            "threat_processing.missed_capture",
            "D3",
            "captures",
            "a missed capture",
            {"captured_square": "a1"},
        ),
        (
            "hanging-and-direct-threat",
            "threat_processing.missed_direct_threat",
            "D4",
            "capturing",
            "a missed direct threat",
            {"threatened_square": "a1"},
        ),
        (
            "knight-fork-winning-line",
            "tactics.fork.knight",
            "D5",
            "your knight on f6 attacks the black rook on h5 and the black rook on g8",
            "a missed knight fork",
            {"targets": [{"square": "f6", "piece": "r"}, {"square": "g8", "piece": "r"}]},
        ),
        (
            "mate_in_2",
            "threat_processing.allowed_mate",
            "D6",
            "your opponent can force mate in 2",
            "an allowed mate",
            {"mate_in": 1},
        ),
    ],
)
@pytest.mark.asyncio
async def test_leads_require_the_detector_and_its_exact_facts(
    case: str, code: str, lead: str, text: str, label: str, mutation: dict[str, Any]
) -> None:
    diagnosis, evidence, fen = await _detected(case, code)
    offers = build_lesson_frame_offers(diagnosis, evidence, fen)
    first = offers.frames[0]
    assert first.code == lead and text in first.text
    assert offers.frames[1].code == "M2"
    assert next(f for f in offers.frames if f.code == "L1").text == f"This lesson is about {label}."
    checked = render_lesson_frame_choice({"frames": [first.id], "opener": None}, offers)
    proof = checked.evidence()[0]
    assert proof.origin_fen == fen and proof.moves
    changed = build_lesson_frame_offers(
        diagnosis, _with_payload(diagnosis, evidence, **mutation), fen
    )
    assert changed.frames[0].code == "M2"
    assert lead not in _codes(changed)


def test_score_and_factor_proofs_bind_their_sources_and_both_moments(capture) -> None:
    diagnosis, evidence = capture
    offers = build_lesson_frame_offers(diagnosis, evidence, _FEN, limit=100)
    frames = {frame.code: frame for frame in offers.frames}
    assert {
        "M1",
        "M2",
        "M3",
        "E1",
        "E2a",
        "E2b",
        "E3",
        "E4",
        "F1",
        "F2",
        "G1",
        "L1",
    } <= frames.keys()
    assert frames["M1"].text == "You played Nf3."
    assert frames["M3"].text == "The engine preferred Bxg5."
    assert frames["E2a"].text.endswith("+8.50 pawns.")
    assert frames["E2b"].text == "After Nf3, the evaluation from your side was -0.40 pawns."
    assert frames["E4"].text.endswith("starting with Bxg5, at +8.50 pawns.")
    assert frames["G1"].claim.line == ("c1g5", "g8f6", "g5f6")
    assert "12 points in your favour" in frames["G1"].text
    selected = [frames[key].id for key in ("M2", "E1", "E3", "F1", "F2")]
    result = render_lesson_frame_choice({"frames": selected, "opener": None}, offers)
    proofs = result.evidence()
    assert all(isinstance(proof, LessonFrameEvidence) for proof in proofs)
    comparison, change, gap, before_factor, best_factor = proofs
    assert isinstance(comparison, LessonFrameEvidence)
    assert [(p.moment, p.moves) for p in comparison.premises] == [
        ("best", ("c1g5",)),
        ("played", ("g1f3",)),
    ]
    assert isinstance(change, LessonFrameEvidence)
    assert [(p.source, p.moment, p.moves) for p in change.premises] == [
        ("reply_pass", "after", ("g1f3",)),
        ("fast_pass", "before", ()),
    ]
    assert isinstance(gap, LessonFrameEvidence)
    assert gap.text == "The engine scored Bxg5 higher than Nf3 by 8.90 pawns."
    assert [(p.source, p.moves) for p in gap.premises] == [
        ("fast_pass", ("c1g5",)),
        ("reply_pass", ("g1f3",)),
    ]
    assert isinstance(before_factor, LessonFrameEvidence)
    assert isinstance(best_factor, LessonFrameEvidence)
    assert "at ply 2" in before_factor.text.lower()
    assert [(p.moment, p.moves) for p in before_factor.premises] == [
        ("played_quiet", ("g1f3", "g5g2")),
        ("before_quiet", ()),
    ]
    assert [(p.moment, p.moves) for p in best_factor.premises] == [
        ("played_quiet", ("g1f3", "g5g2")),
        ("best_quiet", ("c1g5",)),
    ]
    assert best_factor.premises[0].source == best_factor.premises[1].source != "fast_pass"
    assert LessonFrameEvidence.model_validate_json(gap.model_dump_json()) == gap
    illegal = SentencePremise(source="played_move", moment="played", moves=("e8e7",))
    with pytest.raises(ValidationError):
        LessonFrameEvidence.model_validate(
            gap.model_dump() | {"premises": (gap.premises[0], illegal)}
        )


def test_events_do_not_borrow_a_capture_or_mover(capture) -> None:
    diagnosis, evidence = capture
    offers = build_lesson_frame_offers(diagnosis, evidence, _FEN, limit=100)
    assert "B2" not in _codes(offers)  # Nf3 does not capture the queen on the best branch.
    reply = next(
        frame for frame in offers.frames if frame.code == "R1" and "Qxg2 captures" in frame.text
    )
    assert "after you played Nf3" in reply.text and "white pawn on g2" in reply.text
    assert reply.proof.premises[0].moment == "opponent:ply:2"
    assert reply.claim.line == ("g1f3", "g5g2")
    learner = next(
        frame for frame in offers.frames if frame.code == "R1" and "Bxf6 captures" in frame.text
    )
    assert "starting with Bxg5" in learner.text and "black knight on f6" in learner.text
    assert learner.proof.premises[0].moment == "learner:ply:3"
    assert learner.claim.line == ("c1g5", "g8f6", "g5f6")
    first_reply = next(
        frame
        for frame in offers.frames
        if frame.code == "R2" and frame.claim.line == reply.claim.line
    )
    assert (
        first_reply.proof.premises[0].source == "proving_line"
    )  # never append the focused line's third ply
    assert "B1" not in _codes(offers)  # the only best effect is already the D3 lead


def test_swapped_branches_do_not_offer_alternative_or_factor(capture) -> None:
    diagnosis, evidence = capture
    swapped = _with_payload(diagnosis, evidence, fast_line=["g1f3"], best_move="g1f3")
    offers = build_lesson_frame_offers(diagnosis, swapped, _FEN, limit=100)
    assert {"M1", "E1", "E2a", "E2b", "L1", "T1"} <= _codes(offers)
    assert not {"D3", "M2", "M3", "B1", "F1", "F2", "G1", "E3", "E4", "L2", "T2", "T3"} & _codes(
        offers
    )


def test_absent_scores_and_lines_are_not_invented(capture) -> None:
    diagnosis, evidence = capture
    quoted = next(item for item in evidence if item.evidence_id in diagnosis.evidence_refs)
    minimal = quoted.model_copy(update={"payload": {"played_move": "Nf3"}})
    offers = build_lesson_frame_offers(diagnosis, [minimal], _FEN, limit=100)
    assert _codes(offers) == {"M1", "L1", "T1"}
    assert next(f for f in offers.frames if f.code == "M1").claim.line == ("g1f3",)
    assert not build_lesson_frame_offers(diagnosis, [], _FEN).frames
    assert not build_lesson_frame_offers(diagnosis, evidence, _FEN, limit=0).openers
    assert not build_lesson_frame_offers(diagnosis, evidence, chess.STARTING_FEN).frames


def test_a_nonpositive_score_gap_does_not_dispute_the_engine_ranking(capture) -> None:
    diagnosis, evidence = capture
    scores = _with_payload(diagnosis, evidence, fast_score_cp=-100, reply_score_cp=40)
    offers = build_lesson_frame_offers(diagnosis, scores, _FEN, limit=100)
    assert {"M2", "E1", "E4"} <= _codes(offers)
    assert "E3" not in _codes(offers)


@pytest.mark.asyncio
async def test_engine_continuation_does_not_credit_the_played_mistake() -> None:
    diagnosis, evidence, fen = await _detected(
        "hanging-and-direct-threat", "board_awareness.hanging_piece"
    )
    offers = build_lesson_frame_offers(diagnosis, evidence, fen)
    comparison = next(frame for frame in offers.frames if frame.code == "M2")
    reply = next(
        frame for frame in offers.frames if frame.code == "R2" and frame.claim.line[0] == "e1e2"
    )
    assert all("continuation beginning with Qe2" not in frame.text for frame in offers.frames)
    result = render_lesson_frame_choice(
        {"frames": [comparison.id, reply.id], "opener": None}, offers
    )
    assert result.explanation.text.startswith(
        "You played Qe2; the engine preferred Qd1. "
        "After you played Qe2, the engine’s line continues with "
    )
    assert result.evidence()[1].moves == ["e1e2", "e8e2"]


def test_equal_scores_are_two_observations_not_a_change(capture) -> None:
    diagnosis, evidence = capture
    equal = _with_payload(diagnosis, evidence, fast_score_cp=500, reply_score_cp=-500)
    offers = build_lesson_frame_offers(diagnosis, equal, _FEN, limit=100)
    assert "E1" not in _codes(offers)
    assert {f.code: f.text for f in offers.frames if f.code in {"E2a", "E2b"}} == {
        "E2a": "Before your move, the evaluation from your side was +5.00 pawns.",
        "E2b": "After Nf3, the evaluation from your side was +5.00 pawns.",
    }


def test_long_excerpt_can_show_its_first_move_but_not_its_material_result(capture) -> None:
    diagnosis, evidence = capture
    pv = ["c1g5", "g8f6", "g5f6", "b8c6", "g1f3", "c6b8", "f3g1", "b8c6", "g1f3"]
    extended = _with_payload(diagnosis, evidence, fast_line=pv)
    offers = build_lesson_frame_offers(diagnosis, extended, _FEN, limit=100)
    assert "G1" not in _codes(offers)
    continuation = next(f for f in offers.frames if f.code == "R2" and f.claim.line[0] == pv[0])
    assert continuation.claim.line == tuple(pv[:MAX_LINE_PLIES])
    proof = render_lesson_frame_choice(
        {"frames": [continuation.id], "opener": None}, offers
    ).evidence()[0]
    assert proof.moves == pv[:MAX_LINE_PLIES]


def _recount_material(board: chess.Board, frame: LessonFrameOffer) -> None:
    values = (0, 1, 3, 3, 5, 9, 0)
    learner = board.turn

    def count(position: chess.Board) -> int:
        return sum(
            values[piece]
            * (len(position.pieces(piece, learner)) - len(position.pieces(piece, not learner)))
            for piece in chess.PIECE_TYPES
        )

    replay = board.copy(stack=False)
    for uci in frame.claim.line:
        assert replay.push_uci(uci)
    gain = count(replay) - count(board)
    assert gain != 0
    beneficiary = "your" if gain > 0 else "your opponent’s"
    assert frame.text.endswith(
        f"{abs(gain)} point{'s' if abs(gain) != 1 else ''} in {beneficiary} favour."
    )


@pytest.mark.asyncio
async def test_played_capture_and_hanging_exchange_use_different_victims_and_prefixes() -> None:
    diagnosis, evidence, fen = await _detected("threat_parried", "board_awareness.hanging_piece")
    offers = build_lesson_frame_offers(diagnosis, evidence, fen)
    hanging = next(f for f in offers.frames if f.code == "D1")
    played = next(f for f in offers.frames if f.code == "B2" and "captures" in f.text)
    material = next(f for f in offers.frames if f.code == "G1")
    assert "the black queen on b3" in played.text
    assert "the white rook on b3" in hanging.text
    assert played.claim.line == ("b1b3",)
    assert hanging.claim.line == ("b1b3", "c3b3")
    assert hanging.proof.premises[1].moves == material.claim.line == ("b1b3", "c3b3", "a1b1")
    assert material.text == (
        "Across your move and the engine’s reply line, "
        "the material swing is 4 points in your favour."
    )
    _recount_material(chess.Board(fen), material)
    tampered = _with_payload(diagnosis, evidence, material_gain=9)
    assert "G1" not in _codes(build_lesson_frame_offers(diagnosis, tampered, fen))


@pytest.mark.asyncio
async def test_missed_check_leads_with_checkmate_when_the_best_move_mates() -> None:
    diagnosis, evidence, fen = await _detected(
        "motif-holdout-2-tactics.back_rank", "threat_processing.missed_check"
    )
    offers = build_lesson_frame_offers(diagnosis, evidence, fen)
    lead = offers.frames[0]
    assert lead.code == "D2" and lead.text.endswith("Re8# is checkmate.")
    assert lead.claim.line == ("e1e8",)


@pytest.mark.asyncio
async def test_mate_scores_keep_the_winner_and_material_is_not_an_evaluation() -> None:
    diagnosis, evidence, fen = await _detected("mate_in_2", "threat_processing.allowed_mate")
    offers = build_lesson_frame_offers(diagnosis, evidence, fen, limit=100)
    assert next(f for f in offers.frames if f.code == "E2b").text.endswith(
        "mate in 2 for your opponent."
    )
    assert not {"E3", "F1", "F2", "G1"} & _codes(offers)
    learner_mate = _with_payload(diagnosis, evidence, fast_score_cp=None, fast_score_mate=2)
    offers = build_lesson_frame_offers(diagnosis, learner_mate, fen, limit=100)
    assert next(f for f in offers.frames if f.code == "E4").text.endswith("mate in 2 for you.")
    assert next(f for f in offers.frames if f.code == "E1").text.count("mate in 2 for") == 2


@pytest.mark.asyncio
async def test_all_fixture_sentences_have_replayable_or_non_chess_proofs() -> None:
    codes = set()
    for _, board, evidence, san, swing in _CASES:
        for diagnosis in await _diagnoses(evidence, san, swing):
            menu = build_lesson_frame_offers(diagnosis, evidence, board.fen(), limit=100)
            if not menu.frames:
                continue
            codes |= _codes(menu)
            assert len({frame.text for frame in menu.frames}) == len(menu.frames)
            for frame in menu.frames:
                if frame.code == "G1":
                    _recount_material(board, frame)
            for opener in menu.openers:
                result = render_lesson_frame_choice(
                    {"frames": [f.id for f in menu.frames], "opener": opener.id}, menu
                )
                sentence_evidence = result.evidence()
                assert sentence_evidence[0].kind == "advice" and sentence_evidence[0].moves == []
                assert result.explanation.text == " ".join(p.text for p in sentence_evidence)
                for claim, proof in zip(
                    result.explanation.claims[1:], sentence_evidence[1:], strict=True
                ):
                    assert isinstance(proof, LessonFrameEvidence)
                    assert claim.text == proof.text
                    assert claim.evidence_ref in diagnosis.evidence_refs
                    assert claim.line == tuple(proof.moves)
                    for premise in proof.premises:
                        assert len(premise.moves) <= MAX_LINE_PLIES
                        replay = chess.Board(proof.origin_fen or board.fen())
                        for uci in premise.moves:
                            assert replay.push_uci(uci)
    assert {"B1", "B2", "G1", "L2", "R1", "R2"} <= codes


def test_choices_are_bound_to_the_menu_and_reject_prose(capture) -> None:
    diagnosis, evidence = capture
    offers = build_lesson_frame_offers(diagnosis, evidence, _FEN, limit=2)
    assert offers == build_lesson_frame_offers(diagnosis, list(reversed(evidence)), _FEN, limit=2)
    first, second = offers.frames
    opener = offers.openers[0]
    actual = render_lesson_frame_choice(
        {"frames": [second.id, first.id], "opener": opener.id}, offers
    )
    assert actual.explanation.text == f"{opener.text} {second.text} {first.text}"
    duplicate_text_menu = replace(offers, frames=(first, replace(first, id=second.id)))
    with pytest.raises(
        GroundedExplanationValidationError, match="Selected sentences must be unique"
    ):
        render_lesson_frame_choice(
            {"frames": [first.id, second.id], "opener": None}, duplicate_text_menu
        )
    bad_choices = [
        {"frames": [10_000], "opener": None},
        {"frames": [first.id, first.id], "opener": None},
        {"frames": [], "opener": opener.id},
        {"frames": [opener.id], "opener": None},
        {"frames": [first.id], "opener": second.id},
        {"frames": [True], "opener": None},
        {"frames": [first.id], "opener": False},
        {"frames": [first.id]},
        {"frames": [first.id], "opener": None, "text": "Bxg5 lures and wins the queen."},
        {"frames": ["{capture:best}, lured out."], "opener": None},
        "Bxg5 lures and wins the queen.",
    ]
    for choice in bad_choices:
        with pytest.raises(GroundedExplanationValidationError) as error:
            render_lesson_frame_choice(choice, offers)
        assert error.value.reason in {"unsupported_claim", "unrecognised_claim"}
