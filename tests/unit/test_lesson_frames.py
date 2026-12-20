"""Frame wording is checked by construction, not by the legacy prose parser."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, get_args
from unittest.mock import Mock
from uuid import uuid4

import chess
import pytest
from chess_lesson_spec import Diagnosis, Explanation, ExplanationClaim, LessonSpec
from pydantic import ValidationError
from sqlmodel import Session

from spot64.chess.analysis.models import (
    PersistedLessonOpportunity,
    StoredSentenceProofs,
    explanation_digest,
)
from spot64.chess.games.models import Game
from spot64.explanations import citations, lesson_frames
from spot64.explanations.assembly import resolve_explanation
from spot64.explanations.board_lines import SIDE_TO_MOVE
from spot64.explanations.citations import LineCitation, SavedLessonSources
from spot64.explanations.fact_sheet import fact_sheet_from_lesson
from spot64.explanations.factor_facts import (
    GROUP_NAMES,
    TERM_NAMES,
    FactorChange,
    MeasuredPoint,
    _learner_values,
    factor_key,
)
from spot64.explanations.factors import evaluate_factors
from spot64.explanations.facts import MAX_LINE_PLIES, build_narrator_facts
from spot64.explanations.lesson_frame_proofs import (
    PremiseMoment,
    ScoreMoment,
    SentencePremise,
    ply_moment,
    premise_label,
)
from spot64.explanations.lesson_frames import (
    LessonFrameOffer,
    LessonFrameOffers,
    build_lesson_frame_offers,
    render_lesson_frame_choice,
)
from spot64.explanations.sentence_evidence import SentenceEvidence
from spot64.explanations.slots import factor_slots, lesson_slot_catalogue
from spot64.explanations.validator import GroundedExplanationValidationError
from spot64.learning.evidence.models import Evidence
from spot64.providers.llm.contracts import FrameChoiceRequest
from tests.unit.test_narrator_facts import _CASES, _FEN, _compose, _diagnoses, _missed_capture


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
            "In the engine’s alternative Nf6, "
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
    assert [frame.code for frame in offers.frames[1:3]] == ["M1", "M3"]
    assert next(f for f in offers.frames if f.code == "L1").text == f"This lesson is about {label}."
    checked = render_lesson_frame_choice({"frames": [first.id], "opener": None}, offers)
    proof = checked.evidence()[0]
    assert proof.origin_fen == fen and proof.moves
    changed = build_lesson_frame_offers(
        diagnosis, _with_payload(diagnosis, evidence, **mutation), fen
    )
    assert changed.frames[0].code == "M1"
    assert lead not in _codes(changed)


def test_score_and_factor_proofs_bind_their_sources_and_both_moments(capture) -> None:
    diagnosis, evidence = capture
    offers = build_lesson_frame_offers(diagnosis, evidence, _FEN, limit=100)
    frames = {frame.code: frame for frame in offers.frames}
    assert {
        "M1",
        "M3",
        "E1",
        "E2a",
        "E2b",
        "E4",
        "F1",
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
    selected = [frames[key].id for key in ("D3", "M1", "M3", "E1", "E2b", "E4", "F1")]
    result = render_lesson_frame_choice({"frames": selected, "opener": None}, offers)
    proofs = result.evidence()
    _, played, best, change, after_score, best_score, before_factor = proofs
    assert played.moves == ["g1f3"] and best.moves == ["c1g5"]
    frame_proofs = dict(zip(("change", "after", "best", "factor"), result.proofs[3:], strict=True))
    assert [(p.source, p.moment, p.moves) for p in frame_proofs["change"].premises] == [
        ("reply_pass", "after", ("g1f3",)),
        ("fast_pass", "before", ()),
    ]
    assert [(p.source, p.moves) for p in frame_proofs["after"].premises] == [
        ("reply_pass", ("g1f3",))
    ]
    assert [(p.source, p.moves) for p in frame_proofs["best"].premises] == [
        ("fast_pass", ("c1g5",))
    ]
    assert "at ply 2" in before_factor.text.lower()
    factor = frame_proofs["factor"].premises
    assert [(p.moment, p.moves) for p in factor] == [
        ("played_quiet", ("g1f3", "g5g2")),
        ("before_quiet", ()),
    ]
    assert factor[0].source == factor[1].source != "fast_pass"
    # A sentence with more than its own proof sends each premise as a line or a fact.
    assert [(p.text, p.kind, p.moves) for p in change.premises] == [
        ("The score after your move", "line", ["g1f3"]),
        ("The score before your move", "fact", []),
    ]
    assert [p.detail for p in change.premises] == [
        "The engine’s score after your move: -0.40 pawns.",
        "The engine’s score before your move: +8.50 pawns.",
    ]
    assert [(p.text, p.moves) for p in before_factor.premises] == [
        ("The factors after your move", ["g1f3", "g5g2"]),
        ("The factors before your move", []),
    ]
    assert after_score.premises == [] and best_score.premises == []
    assert SentenceEvidence.model_validate_json(change.model_dump_json()) == change
    illegal = change.premises[0].model_dump() | {"moves": ["e8e7"]}
    with pytest.raises(ValidationError, match="illegal uci"):
        SentenceEvidence.model_validate(
            change.model_dump() | {"premises": [illegal, change.premises[1].model_dump()]}
        )


@pytest.mark.parametrize(
    ("updates", "source"),
    [
        # Without the reply score, a mate-source line starting with the move scores it.
        (
            {"mate_source_multipv": [{"pv": ["g1f3", "g5g2"], "score_mate": -1}]},
            "mate_source_pass",
        ),
        # Without either source score, the line pass scores both positions.
        ({"fast_score_cp": None, "fast_score_mate": None}, "line_pass"),
    ],
)
def test_a_score_from_any_search_names_its_premise_as_a_score(
    capture: tuple[Diagnosis, list[Evidence]], updates: dict[str, Any], source: str
) -> None:
    diagnosis, evidence = capture
    after = chess.Board(_FEN)
    after.push_uci("g1f3")
    # Side-to-move scores: +8.50 for you before Nf3, +0.40 for your opponent after it.
    line_scores = [{"fen": _FEN, "score_cp": 850}, {"fen": after.fen(), "score_cp": 40}]
    evidence = _with_payload(
        diagnosis,
        evidence,
        reply_score_cp=None,
        reply_score_mate=None,
        line_evaluations=line_scores,
        **updates,
    )
    offers = build_lesson_frame_offers(diagnosis, evidence, _FEN, limit=100)
    change = next(frame for frame in offers.frames if frame.code == "E1")
    chosen = [offers.detector_lead_id, change.id]
    result = render_lesson_frame_choice({"frames": chosen, "opener": None}, offers)
    assert source in {p.source for p in result.proofs[-1].premises}
    sentence = result.evidence()[-1]
    assert [(p.text, p.kind) for p in sentence.premises] == [
        ("The score after your move", "line"),
        ("The score before your move", "fact"),
    ]
    assert all(p.detail and p.detail.startswith("The engine’s score ") for p in sentence.premises)


def test_every_premise_moment_has_a_label() -> None:
    # A premise is built only from these moments, so reading a lesson never meets
    # a premise without a name.
    premises = [SentencePremise(source="any", moment=m) for m in get_args(PremiseMoment)]
    premises += [SentencePremise(source="any", moment=m, score=True) for m in get_args(ScoreMoment)]
    premises.append(SentencePremise(source="any", moment=ply_moment("opponent", 2)))
    labels = [premise_label(premise) for premise in premises]
    assert all(labels) and labels[-1] == "The engine’s line to ply 2"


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


def test_factor_pairs_name_and_replay_the_two_measured_endpoints(capture) -> None:
    diagnosis, evidence = capture
    root = chess.Board(_FEN)
    factors = build_narrator_facts(diagnosis, evidence, _FEN).factors
    assert factors is not None
    points = {point.point: point.uci for point in factors.points if point.quiet}
    changes = [change for change in factors.changes if change.compared_with == "best"][:2]

    offers = build_lesson_frame_offers(diagnosis, evidence, _FEN)
    assert [frame.code for frame in offers.frames[:3]] == ["D3", "M1", "M3"]
    assert len(offers.factor_pairs) == len(changes) == 2
    assert points["played"] == ("g1f3", "g5g2") and points["best"] == ("c1g5",)
    phrases = {
        "played": "After Qxg2 (ply 2 of the line starting with your move Nf3)",
        "best": "After Bxg5 in the engine’s alternative",
    }
    frames = {frame.id: frame for frame in offers.frames}
    lead = offers.detector_lead_id
    for (left, right), change in zip(offers.factor_pairs, changes, strict=True):
        for only in (left, right):
            with pytest.raises(GroundedExplanationValidationError, match="both sentences"):
                render_lesson_frame_choice({"frames": [lead, only, only], "opener": None}, offers)
        result = render_lesson_frame_choice({"frames": [lead, right, left], "opener": None}, offers)
        assert result.explanation.text.endswith(f"{frames[right].text} {frames[left].text}")
        for branch, proof in zip(("best", "played"), result.evidence()[1:], strict=True):
            board = root.copy(stack=False)
            assert proof.moves == list(points[branch])
            for move in proof.moves:
                board.push_uci(move)
            value = _learner_values(evaluate_factors(board), root.turn)[
                change.kind, change.guide_name
            ]
            assert proof.text.startswith(phrases[branch] + ", ")
            assert proof.text.endswith(
                f"your score for {change.display_name} is {value:+.2f} pawns."
            )

    # An odd spare slot after the core facts must not offer half a pair.
    short = build_lesson_frame_offers(diagnosis, evidence, _FEN, limit=4)
    assert not short.factor_pairs and all(frame.code != "F2" for frame in short.frames)
    assert build_lesson_frame_offers(diagnosis, evidence, _FEN, limit=5).factor_pairs == ((4, 5),)


# Reviewed noun phrases, independent of the renderer's name lookup.
_FACTOR_LABELS = {
    "Pawns": "pawn structure",
    "Pieces": "piece placement",
    "Mobility": "mobility",
    "Threats": "threats",
    "Passed pawns": "passed pawns",
    "Space": "space",
    "King": "king safety",
    "Doubled isolated": "doubled isolated pawns",
    "Isolated": "isolated pawns",
    "Backward": "backward pawns",
    "Doubled": "doubled pawns",
    "Connected bonus": "connected pawns",
    "Weak unopposed pawn": "weak pawns with no enemy pawn on the same file",
    "Weak lever": "pawns with two pawn attackers and no pawn support",
    "Blocked": "blocked pawns",
    "Outpost total": "outposts",
    "Minor behind pawn": "knights and bishops behind pawns",
    "Bishop pawns": "pawns on squares of the same colour as a friendly bishop",
    "Bishop xray pawns": "enemy pawns on bishops' diagonals",
    "Rook on queen file": "rooks on the same file as a queen",
    "Rook on king ring": "rooks lined up with the area around the king",
    "Bishop on king ring": "bishops lined up with the area around the king",
    "Rook on file": "rooks on open or half-open files",
    "Trapped rook": "trapped rooks",
    "Weak queen": "queen vulnerability",
    "Queen infiltration": "queens entering enemy territory",
    "King protector": "distance from knights and bishops to the friendly king",
    "Long diagonal bishop": "bishops on long diagonals",
    "Hanging": "hanging pieces",
    "King threat": "threats from the king",
    "Pawn push threat": "threats from pawn advances",
    "Threat safe pawn": "threats from safe pawns",
    "Slider on queen": "bishop and rook pressure on the queen",
    "Knight on queen": "knight pressure on the queen",
    "Restricted": "pressure on contested squares",
    "Weak queen protection": "weak targets defended by the queen",
    "Minor threat": "threats from knights and bishops",
    "Rook threat": "rook threats",
    "Passed rank": "how far passed pawns have advanced",
    "Passed block": "how safely passed pawns can advance",
    "Passed file": "which files passed pawns are on",
    "King proximity": "how close the kings are to passed pawns",
    "Shelter strength": "pawn cover near the king",
    "Shelter storm": "opposing pawn advances near the king",
    "King danger": "pressure on the king",
    "Flank attack": "attacks on the king's side of the board",
    "Pawnless flank": "lack of pawns on the king's side of the board",
    "King pawn distance": "distance from the king to the nearest friendly pawn",
    "Endgame shelter": "blocked pawn advances near the king in the endgame",
}


@pytest.mark.parametrize(
    ("sign", "direction", "relative"), [(-1, "fell", "lower"), (1, "rose", "higher")]
)
def test_every_factor_label_in_lesson_frames_and_slots(
    capture, monkeypatch: pytest.MonkeyPatch, sign: int, direction: str, relative: str
) -> None:
    diagnosis, evidence = capture
    facts = build_narrator_facts(diagnosis, evidence, _FEN)
    assert facts.factors is not None
    assert _FACTOR_LABELS.keys() == GROUP_NAMES.keys() | TERM_NAMES.keys()

    for guide_name, label in _FACTOR_LABELS.items():
        kind = "group" if guide_name in GROUP_NAMES else "term"
        name = (GROUP_NAMES if kind == "group" else TERM_NAMES)[guide_name]
        key = factor_key(name)
        before = FactorChange(
            key=key,
            name=name,
            guide_name=guide_name,
            kind=kind,
            compared_with="before",
            change_pawns=sign * 0.16,
        )
        versus = before.model_copy(update={"compared_with": "best", "change_pawns": sign * 0.25})
        factors = facts.factors.model_copy(update={"changes": (before, versus)})
        with_changes = facts.model_copy(update={"factors": factors})

        # Present every possible measured factor to the same production menu.
        values = {"before": sign * 0.24, "played": sign * 0.40, "best": sign * 0.15}
        measurements = [
            MeasuredPoint(point, {(kind, guide_name): values[point.point]})
            for point in factors.points
        ]

        def supplied_facts(
            *args, factor_measurements, measured=measurements, result=with_changes, **kwargs
        ):
            factor_measurements.extend(measured)
            return result

        monkeypatch.setattr(lesson_frames, "build_narrator_facts", supplied_facts)
        menu = build_lesson_frame_offers(diagnosis, evidence, _FEN)
        assert [frame.text for frame in menu.frames if frame.code == "F1"] == [
            f"At ply 2 of the continuation starting with Nf3, "
            f"your score for {label} {direction} by 0.16 pawns."
        ], guide_name
        assert [frame.text for frame in menu.frames if frame.code == "F2"] == [
            f"After Qxg2 (ply 2 of the line starting with your move Nf3), "
            f"your score for {label} is {values['played']:+.2f} pawns.",
            f"After Bxg5 in the engine’s alternative, "
            f"your score for {label} is {values['best']:+.2f} pawns.",
        ], guide_name

        slots = lesson_slot_catalogue(fact_sheet_from_lesson(with_changes)).slots_for(
            diagnosis.evidence_refs[0]
        )
        assert slots[f"factor:{key}:played"].value == (
            f"after your move, your score for {label} {direction} by 0.16 pawns"
        )
        assert slots[f"factor:{key}:best"].value == (
            f"after your move, your score for {label} is 0.25 pawns {relative} "
            "than after the best move"
        )
        board_factors = factors.model_copy(update={"changes": (versus,)})
        (board_slot,) = factor_slots(
            board_factors,
            fact_id="line-2:factors",
            side=SIDE_TO_MOVE,
            references={"best": "in line 1"},
            suffix="line-2",
            lead="in line 2, ",
        )
        assert board_slot.value == (
            f"in line 2, the side to move's score for {label} is 0.25 pawns {relative} "
            "than in line 1"
        )


@pytest.mark.parametrize(
    "text",
    [
        "At ply 2 of the continuation starting with Nf3, king attack fell by 0.58 pawns for you.",
        "After Qxg2 (ply 2 of the line starting with your move Nf3), "
        "the king attack contribution is -0.90 pawns from your side.",
    ],
)
def test_saved_factor_frame_keeps_its_old_text_and_replay(
    capture, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    diagnosis, evidence = capture
    line = ("g1f3", "g5g2")
    game = Game(pgn="")
    source = LineCitation(_FEN, "reply", line, analysis_field="reply_analysis_id")
    other = replace(source, analysis_id="focused", analysis_field="focused_analysis_id")
    sources = SavedLessonSources((source,), (source, other))
    monkeypatch.setattr(citations, "saved_lesson_citations", lambda *args: sources)
    session = Mock(spec=Session)
    session.get.return_value = game
    for saved_text, expected in (
        (text, "line"),
        (text.replace("king attack", "queen attack"), "unavailable"),
    ):
        claim = ExplanationClaim(
            text=saved_text, evidence_ref=diagnosis.evidence_refs[0], line=line, disclosure_level=1
        )
        explanation = Explanation(text=saved_text, deterministic_text="Look again.", claims=[claim])
        spec = LessonSpec.model_validate(
            {
                "schema_version": "1.0.0",
                "lesson_id": "saved-factor-frame",
                "source": {"kind": "player_game", "fen": _FEN},
                "diagnosis": diagnosis,
                "objective": {"type": "exact_replay", "instruction": "Find a sound move."},
                "interaction": {
                    "input": "move",
                    "maximum_attempts": 3,
                    "accepted_moves": [{"san": "Bxg5"}],
                },
                "verification": {"status": "verified", "engine": "stockfish"},
                "explanation": explanation,
            }
        )
        opportunity = PersistedLessonOpportunity(
            game_id=game.id,
            source_position_id=uuid4(),
            lesson_spec=spec.model_dump(mode="json"),
            explanation_digest=explanation_digest(explanation),
            explanation_outcome="accepted",
            explanation_model="ollama/test",
            explanation_sentence_proofs=[[(len(saved_text), 2)]],
        )
        sentences: list[SentenceEvidence] = []
        citations.check_saved_replays(spec, opportunity, evidence, session, sentences=sentences)
        (sentence,) = sentences
        assert sentence.text == saved_text
        assert sentence.kind == expected
        assert sentence.moves == (list(line) if expected == "line" else [])


@pytest.mark.asyncio
async def test_local_reply_with_only_half_a_factor_pair_saves_no_proofs(capture) -> None:
    diagnosis, evidence = capture
    menu = build_lesson_frame_offers(diagnosis, evidence, _FEN)
    left, right = menu.factor_pairs[0]

    class HalfPair:
        model_identity = "ollama/fixture"

        async def choose_frames(self, request: FrameChoiceRequest) -> object:
            assert f"both sentences or neither: {left} and {right}" in request.messages[0].content
            return {"frames": [menu.detector_lead_id, left], "opener": None}

    proofs: StoredSentenceProofs = []
    template, _ = await resolve_explanation(diagnosis, evidence, _FEN, environment={})
    explanation, outcome = await resolve_explanation(
        diagnosis, evidence, _FEN, local_provider=HalfPair(), environment={}, sentence_proofs=proofs
    )
    assert explanation == template and not proofs
    assert (outcome.kind, outcome.reason) == ("rejected", "unsupported_claim")


def test_swapped_branches_do_not_offer_alternative_or_factor(capture) -> None:
    diagnosis, evidence = capture
    swapped = _with_payload(diagnosis, evidence, fast_line=["g1f3"], best_move="g1f3")
    offers = build_lesson_frame_offers(diagnosis, swapped, _FEN, limit=100)
    assert {"M1", "E1", "E2a", "E2b", "L1", "T1"} <= _codes(offers)
    assert not {"D3", "M3", "B1", "F1", "F2", "G1", "E4", "L2", "T2", "T3"} & _codes(offers)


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


def test_engine_ranking_and_scores_are_separate_sentences(capture) -> None:
    diagnosis, evidence = capture
    scores = _with_payload(diagnosis, evidence, fast_score_cp=-100, reply_score_cp=40)
    offers = build_lesson_frame_offers(diagnosis, scores, _FEN, limit=100)
    choices = {f.code: f.text for f in offers.frames}
    assert choices["M3"] == "The engine preferred Bxg5."
    assert choices["E4"].endswith("-1.00 pawns.")
    assert choices["E2b"].endswith("-0.40 pawns.")


@pytest.mark.asyncio
async def test_engine_continuation_does_not_credit_the_played_mistake() -> None:
    diagnosis, evidence, fen = await _detected(
        "hanging-and-direct-threat", "board_awareness.hanging_piece"
    )
    offers = build_lesson_frame_offers(diagnosis, evidence, fen)
    lead_id = offers.detector_lead_id
    played = next(frame for frame in offers.frames if frame.code == "M1")
    best = next(frame for frame in offers.frames if frame.code == "M3")
    reply = next(
        frame for frame in offers.frames if frame.code == "R2" and frame.claim.line[0] == "e1e2"
    )
    assert all("continuation beginning with Qe2" not in frame.text for frame in offers.frames)
    result = render_lesson_frame_choice(
        {"frames": [played.id, best.id, reply.id, lead_id], "opener": None}, offers
    )
    assert result.explanation.text.startswith(
        "You played Qe2. The engine preferred Qd1. "
        "After you played Qe2, the engine’s line continues with "
    )
    assert result.evidence()[2].moves == ["e1e2", "e8e2"]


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
        {"frames": [continuation.id, offers.detector_lead_id], "opener": None}, offers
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
async def test_compensated_recapture_is_not_a_hanging_piece_lesson() -> None:
    _, _, evidence, san, swing = next(case for case in _CASES if case[0] == "threat_parried")
    # Even with an injected large evaluation drop, Rxb3+ Kxb3 trades a rook for a queen.
    assert all(
        diagnosis.primary != "board_awareness.hanging_piece"
        for diagnosis in await _diagnoses(evidence, san, swing)
    )


@pytest.mark.parametrize(
    ("fen", "played", "reply", "hanging_square"),
    [
        ("8/8/8/8/8/1rk5/8/KR6 w - - 0 1", "b1b3", ["c3b3"], None),
        ("8/8/8/8/8/1pk5/8/KR6 w - - 0 1", "b1b3", ["c3b3"], "b3"),
        (
            "1qR2rk1/1p1nbppp/p3p3/8/Q2PNP2/1P2P3/P2B2PP/R5K1 b - - 0 22",
            "f8c8",
            ["a4d7", "c8c7"],
            "d7",
        ),
    ],
    ids=["equal-recapture", "losing-recapture", "different-piece-hangs"],
)
@pytest.mark.asyncio
async def test_hanging_piece_distinguishes_a_trade_from_leaving_a_piece(
    fen: str, played: str, reply: list[str], hanging_square: str | None
) -> None:
    evidence, san = _compose(chess.Board(fen), played, [], [{"pv": reply}], [], swing_cp=300)
    diagnoses = await _diagnoses(evidence, san, 300)
    hanging = [d for d in diagnoses if d.primary == "board_awareness.hanging_piece"]
    if hanging_square is None:
        assert not hanging
    else:
        (diagnosis,) = hanging
        proof = next(item for item in evidence if item.evidence_id in diagnosis.evidence_refs)
        assert proof.payload["hanging_square"] == hanging_square


@pytest.mark.asyncio
async def test_played_capture_and_reply_use_different_victims_and_prefixes() -> None:
    diagnosis, evidence, fen = await _detected(
        "threat_parried", "threat_processing.missed_direct_threat"
    )
    offers = build_lesson_frame_offers(diagnosis, evidence, fen)
    reply = next(f for f in offers.frames if f.code == "D4")
    played = next(f for f in offers.frames if f.code == "B2" and "captures" in f.text)
    material = next(f for f in offers.frames if f.code == "G1")
    assert "the black queen on b3" in played.text
    assert "the white rook on b3" in reply.text
    assert played.claim.line == ("b1b3",)
    assert reply.claim.line == ("b1b3", "c3b3")
    assert material.claim.line == ("b1b3", "c3b3", "a1b1")
    assert material.text == (
        "Across your move and the engine’s reply line, "
        "the material swing is 4 points in your favour."
    )
    _recount_material(chess.Board(fen), material)
    tampered = _with_payload(diagnosis, evidence, material_gain=9)
    assert "G1" not in _codes(build_lesson_frame_offers(diagnosis, tampered, fen))


@pytest.mark.asyncio
async def test_hanging_piece_lead_agrees_with_full_line_material() -> None:
    diagnosis, evidence, fen = await _detected(
        "hanging-and-direct-threat", "board_awareness.hanging_piece"
    )
    offers = build_lesson_frame_offers(diagnosis, evidence, fen)
    hanging = next(f for f in offers.frames if f.code == "D1")
    material = next(f for f in offers.frames if f.code == "G1")
    assert "wins the white queen on e2 in the exchange" in hanging.text
    assert hanging.claim.line == material.claim.line == ("e1e2", "e8e2")
    assert hanging.proof.evidence(fen, hanging.claim.line).moves == ["e1e2", "e8e2"]
    assert material.text.endswith("9 points in your opponent’s favour.")
    _recount_material(chess.Board(fen), material)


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
    assert not {"F1", "G1"} & _codes(offers)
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
                for claim, proof, frame_proof in zip(
                    result.explanation.claims[1:],
                    sentence_evidence[1:],
                    result.proofs[1:],
                    strict=True,
                ):
                    assert claim.text == proof.text
                    assert claim.evidence_ref in diagnosis.evidence_refs
                    assert claim.line[: len(proof.moves)] == tuple(proof.moves)
                    assert len(proof.premises) == (len(frame_proof.premises) > 1) * len(
                        frame_proof.premises
                    )
                    for premise in frame_proof.premises:
                        assert len(premise.moves) <= MAX_LINE_PLIES
                        assert claim.line[: len(premise.moves)] == premise.moves
                        replay = chess.Board(proof.origin_fen or board.fen())
                        for uci in premise.moves:
                            assert replay.push_uci(uci)
    assert {"B1", "B2", "G1", "L2", "R1", "R2"} <= codes


def test_frame_offers_log_why_referenced_evidence_cannot_be_built(
    capture: tuple[Diagnosis, list[Evidence]], caplog: pytest.LogCaptureFixture
) -> None:
    diagnosis, _ = capture

    offers = build_lesson_frame_offers(diagnosis, [], _FEN)

    assert not offers.frames
    assert "Lesson frame facts unavailable: Diagnosis references no evidence" in caplog.messages


def test_choices_are_bound_to_the_menu_and_reject_prose(capture) -> None:
    diagnosis, evidence = capture
    offers = build_lesson_frame_offers(diagnosis, evidence, _FEN, limit=2)
    assert offers == build_lesson_frame_offers(diagnosis, list(reversed(evidence)), _FEN, limit=2)
    first, second = offers.frames
    opener = offers.openers[0]
    actual = render_lesson_frame_choice(
        {"frames": [second.id, first.id, second.id, first.id], "opener": opener.id}, offers
    )
    assert actual.explanation.text == f"{opener.text} {second.text} {first.text}"
    assert actual.proofs == (opener.proof, second.proof, first.proof)
    duplicate_text_menu = replace(offers, frames=(first, replace(first, id=second.id)))
    with pytest.raises(
        GroundedExplanationValidationError, match="Selected sentences must be unique"
    ):
        render_lesson_frame_choice(
            {"frames": [first.id, second.id], "opener": None}, duplicate_text_menu
        )
    bad_choices = [
        {"frames": [first.id, 10_000, 10_000], "opener": None},
        {"frames": [second.id, second.id], "opener": None},  # missing the detector lead
        {"frames": [], "opener": opener.id},
        {"frames": [opener.id], "opener": None},
        {"frames": [first.id], "opener": second.id},
        {"frames": [first.id, True], "opener": None},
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
