"""Evaluate the narrator against independently labelled wording, not its own labels."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, NotRequired, TypedDict
from uuid import NAMESPACE_URL, uuid5

import chess
import pytest
from chess_lesson_spec import Diagnosis, ExplanationClaim

from spot64.chess.analysis.models import EngineAnalysis
from spot64.explanations.assembly import grounding_context_for
from spot64.explanations.facts import NarratorFactsError
from spot64.explanations.slots import Slot, render, slot_names
from spot64.explanations.validator import (
    GroundedExplanationContext,
    GroundedExplanationValidationError,
    validate_generated_explanation,
)
from spot64.learning.diagnosis.detectors.registration import register_seeded_detectors
from spot64.learning.diagnosis.models import DiagnosisCandidate, LearningOpportunity, PlayerContext
from spot64.learning.evidence.composer import compose_candidate_evidence
from spot64.learning.evidence.models import Evidence
from spot64.learning.plugins.interfaces import PatternDetector
from spot64.learning.plugins.registry import PluginKind, PluginRegistry
from spot64.providers.llm import GeneratedExplanation


class HangingPiece(TypedDict):
    hanging_piece: str
    hanging_square: str


class EngineFixture(TypedDict):
    played_move: str
    fast_line: list[str]
    focused_line: list[str]
    fast_score_cp: int
    reply_score_cp: int
    before: NotRequired[HangingPiece]
    after: NotRequired[HangingPiece]


class LabelledCase(TypedDict):
    id: str
    fen: str
    evidence: EngineFixture
    text: str
    label: Literal["accept", "reject"]
    reason: str


_CORPUS = Path(__file__).parents[1] / "fixtures" / "grounded_wording" / "labelled.jsonl"
# Baseline from the unrelabelled corpus. These are exact IDs, not merely a
# percentage cap, so even a fix must surface as an intentional baseline change.
_EXPECTED_FALSE_REJECTIONS = frozenset(
    """
    blackburne-01 blackburne-02 blackburne-03 blackburne-04 blackburne-05
    scholar-01 scholar-02 scholar-03 scholar-04 scholar-05
    queens_gambit-01 queens_gambit-02 queens_gambit-03 queens_gambit-04 queens_gambit-05
    slav-01 slav-02 slav-03 slav-04 slav-05
    najdorf-01 najdorf-02 najdorf-04 najdorf-05
    exchange-01 exchange-02 exchange-03 exchange-04 exchange-05
    kings_gambit-01 kings_gambit-02 kings_gambit-03 kings_gambit-04 kings_gambit-05
    scandinavian-03 scandinavian-04 scandinavian-05
    loose_rooks-01 loose_rooks-02 loose_rooks-03 loose_rooks-04 loose_rooks-05
    black_promotion-01 black_promotion-02 black_promotion-03 black_promotion-05
    white_promotion-01 white_promotion-02 white_promotion-03 white_promotion-04
    white_promotion-05
    kings_indian-01 kings_indian-02 kings_indian-03 kings_indian-05
    en_passant-01 en_passant-02 en_passant-03 en_passant-04 en_passant-05
    knight_fork-01 knight_fork-02 knight_fork-03 knight_fork-04 knight_fork-05
    minor_piece-02 minor_piece-03 minor_piece-04 minor_piece-05
    back_rank-01 back_rank-02 back_rank-03
    """.split()
)
_EXPECTED_UNBUILDABLE = frozenset(
    {
        "najdorf-03",
        "scandinavian-01",
        "scandinavian-02",
        "scandinavian-06",
        "scandinavian-08",
        "scandinavian-10",
        "minor_piece-01",
        "minor_piece-06",
        "minor_piece-07",
    }
)


class UnbuildableCase(ValueError):
    """The label assumes a slot/position the production catalogue cannot represent."""


def _analysis(case_id: str, pv: list[str], cp: int, nodes: int) -> EngineAnalysis:
    return EngineAnalysis(
        position_id=uuid5(NAMESPACE_URL, case_id),
        config={"nodes": nodes, "multipv": 1 if nodes == 10_000 else 4},
        raw_result=[{"pv": pv, "score_cp": cp}],
    )


async def _lesson_inputs(case: LabelledCase) -> tuple[Diagnosis, list[Evidence]]:
    data = case["evidence"]
    before = chess.Board(case["fen"])
    move = chess.Move.from_uci(data["played_move"])
    played = before.san(move)
    after = before.copy(stack=False)
    after.push(move)
    swing = data["fast_score_cp"] + data["reply_score_cp"]
    evidence = compose_candidate_evidence(
        before_board=before,
        after_board=after,
        history_san=[played],
        initial_fen=before.fen(),
        position_id=case["id"],
        fast_analysis=_analysis(case["id"], data["fast_line"], data["fast_score_cp"], 10_000),
        reply_analysis=_analysis(case["id"], data["focused_line"], data["reply_score_cp"], 10_000),
        focused_analysis=_analysis(
            case["id"], data["focused_line"], data["reply_score_cp"], 1_000_000
        ),
        mate_source_analysis=None,
        played_move=played,
        swing_cp=swing,
        stockfish_swing_cp=swing,
    )
    registry = PluginRegistry()
    register_seeded_detectors(registry)
    opportunity = LearningOpportunity(
        opportunity_id=case["id"],
        position_id=case["id"],
        player_id="fixture-player",
        played_move=played,
        engine_eval_before=data["fast_score_cp"] / 100,
        engine_eval_after=-data["reply_score_cp"] / 100,
    )
    candidates: list[DiagnosisCandidate] = []
    for name in registry.names(kind=PluginKind.PATTERN_DETECTOR):
        detector = registry.get(kind=PluginKind.PATTERN_DETECTOR, name=name)
        assert isinstance(detector, PatternDetector)
        candidates.extend(
            await detector.detect(opportunity, evidence, PlayerContext(player_id="fixture-player"))
        )
    engine = next(item for item in evidence if item.kind == "engine_analysis")
    if candidates:
        candidate = min(candidates, key=lambda item: (-item.confidence, item.skill_id))
        diagnosis = Diagnosis(
            primary=candidate.skill_id,
            confidence=candidate.confidence,
            evidence_refs=candidate.evidence_ids,
        )
    else:
        # The facts builder requires a seeded taxonomy code. Use the generic
        # calculation code with zero confidence as a measurement-only placeholder,
        # citing the real engine evidence rather than inventing a detector finding.
        diagnosis = Diagnosis(
            primary="calculation.stopped_too_early",
            confidence=0,
            evidence_refs=[engine.evidence_id],
        )
    return diagnosis, evidence


async def _context(case: LabelledCase) -> tuple[GroundedExplanationContext, str]:
    diagnosis, evidence = await _lesson_inputs(case)
    context = grounding_context_for(diagnosis, evidence, case["fen"])
    assert context.slots is not None
    data = case["evidence"]
    # The case supplies at most one explicit named piece. Only cite matching
    # production evidence; after-move hanging-piece proof cannot stand in for
    # an unrelated root piece, even when both are loose on the board.
    metadata = data.get("before") or data.get("after")
    tokens = set(slot_names(case["text"]))
    if metadata and tokens & {"piece:1", "square:1"}:
        moment = chess.Board(case["fen"])
        if "after" in data:
            moment.push_uci(data["played_move"])
        square = chess.parse_square(metadata["hanging_square"])
        piece = chess.Piece.from_symbol(metadata["hanging_piece"])
        assert (square, piece) in _loose_pieces(moment, not piece.color), case["id"]
        matches = [
            item
            for item in context.evidence
            if all(item.payload.get(k) == v for k, v in metadata.items())
            # The present production proof explicitly denotes the after-position.
            and ("before" not in data or item.payload.get("blunder_type") != "hanging_piece_lost")
        ]
        if not matches:
            raise UnbuildableCase(
                "no cited production proof of labelled "
                f"{'root' if 'before' in data else 'after-move'} piece {metadata}"
            )
        return context, matches[0].evidence_id
    return context, context.evidence[0].evidence_id


def _piece_phrase(piece: chess.Piece, square: int) -> str:
    return (
        f"the {chess.COLOR_NAMES[piece.color]} {chess.piece_name(piece.piece_type)} "
        f"on {chess.square_name(square)}"
    )


def _loose_pieces(board: chess.Board, mover: chess.Color) -> set[tuple[int, chess.Piece]]:
    return {
        (square, piece)
        for square, piece in board.piece_map().items()
        if piece.color != mover
        and piece.piece_type != chess.KING
        and board.is_attacked_by(mover, square)
        and not board.is_attacked_by(piece.color, square)
    }


def _check_slots(case: LabelledCase, slots: Mapping[str, Slot]) -> None:
    """Independently replay the labeller's prefixes and compare slot renderings.

    Missing slots for events that *do not occur* are deliberate negative
    examples, not construction failures. They still go through the validator.
    """
    data = case["evidence"]
    before = chess.Board(case["fen"])
    lines = {"L1": tuple(data["fast_line"]), "L2": (data["played_move"], *data["focused_line"])}
    aliases = {"played": lines["L2"][:1], "best": lines["L1"][:1]}
    metadata = data.get("before") or data.get("after")
    for name in slot_names(case["text"]):
        kind, _, key = name.partition(":")
        expected: str | None = None
        prefix: tuple[str, ...] | None = None
        if name in ("eval_before", "eval_after", "eval_diff"):
            cp = {
                "eval_before": data["fast_score_cp"],
                "eval_after": -data["reply_score_cp"],
                "eval_diff": data["fast_score_cp"] + data["reply_score_cp"],
            }[name]
            expected = f"{cp / 100:.2f} pawns" if name == "eval_diff" else f"{cp / 100:+.2f} pawns"
        elif kind in ("piece", "square"):
            if metadata:
                square = chess.parse_square(metadata["hanging_square"])
                piece = chess.Piece.from_symbol(metadata["hanging_piece"])
                moment = before.copy(stack=False)
                if "after" in data:
                    moment.push_uci(data["played_move"])
                assert moment.piece_at(square) == piece, case["id"]
                expected = (
                    _piece_phrase(piece, square) if kind == "piece" else chess.square_name(square)
                )
        else:
            if name in aliases:
                prefix = aliases[name]
            elif key in aliases:
                prefix = aliases[key]
            else:
                line, ply = key.split(":")
                prefix = lines[line][: int(ply)]
                if len(prefix) != int(ply):
                    if name in slots:
                        raise UnbuildableCase(f"{name} names an extra unlabelled ply")
                    continue
            replay = before.copy(stack=False)
            for uci in prefix[:-1]:
                replay.push_uci(uci)
            move = chess.Move.from_uci(prefix[-1])
            san = replay.san(move)
            if kind in ("move", "played", "best"):
                expected = san
            elif kind == "capture" and replay.is_capture(move):
                square = move.to_square
                if replay.is_en_passant(move):
                    square += -8 if replay.turn == chess.WHITE else 8
                victim = replay.piece_at(square)
                assert victim is not None
                expected = f"{san} captures {_piece_phrase(victim, square)}"
            elif kind in ("check", "mate", "threat"):
                mover = replay.turn
                previous = _loose_pieces(replay, mover)
                replay.push(move)
                if kind == "check" and replay.is_check() and not replay.is_checkmate():
                    expected = f"{san} gives check"
                elif kind == "mate" and replay.is_checkmate():
                    expected = f"{san} is checkmate"
                elif kind == "threat" and (targets := _loose_pieces(replay, mover) - previous):
                    # Verify the actual named pieces, not the prose conjunction style.
                    assert name in slots, (case["id"], name)
                    actual = slots[name].value
                    assert actual.startswith(f"{san} attacks the undefended ")
                    for square, piece in targets:
                        assert _piece_phrase(piece, square).removeprefix("the ") in actual
                    expected = actual
        if expected is None:
            if name in slots:
                raise UnbuildableCase(
                    f"{name} unexpectedly denotes {slots[name].value!r} "
                    "rather than the labeller's absent fact"
                )
            continue
        if name not in slots:
            raise UnbuildableCase(f"missing production slot {name} for {expected!r}")
        slot = slots[name]
        if prefix is not None:
            assert slot.citation == prefix, (case["id"], name, slot.citation, prefix)
        # Starting with a preceding word avoids the renderer's sentence-initial capitalisation.
        assert render(f"Fact {{{name}}}", slots) == f"Fact {expected}", (
            case["id"],
            name,
            slot.value,
            expected,
        )


@dataclass(frozen=True)
class Result:
    case: LabelledCase
    status: Literal["accept", "reject", "unbuildable"]
    detail: str


async def _measure(case: LabelledCase) -> Result:
    try:
        context, evidence_id = await _context(case)
        assert context.slots is not None
        _check_slots(case, context.slots.slots_for(evidence_id))
    except (NarratorFactsError, UnbuildableCase) as error:
        return Result(case, "unbuildable", str(error))
    generated = GeneratedExplanation(
        claims=(
            ExplanationClaim(
                text=case["text"], evidence_ref=evidence_id, line=(), disclosure_level=1
            ),
        )
    )
    try:
        explanation = validate_generated_explanation(generated, context)
    except GroundedExplanationValidationError as error:
        return Result(case, "reject", f"{error.reason}: {error}")
    return Result(case, "accept", explanation.claims[0].text)


@pytest.mark.asyncio
async def test_grounded_wording_labels() -> None:
    cases: list[LabelledCase] = [
        json.loads(line) for line in _CORPUS.read_text(encoding="utf-8").splitlines()
    ]
    assert len({case["id"] for case in cases}) == len(cases)
    results = [await _measure(case) for case in cases]
    positives = sum(case["label"] == "accept" for case in cases)
    negatives = len(cases) - positives
    false_acceptances = [
        row for row in results if row.case["label"] == "reject" and row.status == "accept"
    ]
    false_rejections = [
        row for row in results if row.case["label"] == "accept" and row.status == "reject"
    ]
    unbuildable = [row for row in results if row.status == "unbuildable"]
    unbuildable_positives = sum(row.case["label"] == "accept" for row in unbuildable)
    unbuildable_negatives = len(unbuildable) - unbuildable_positives
    summary = [
        f"Total: {len(cases)} ({positives} accept-labelled, {negatives} reject-labelled)",
        f"Validator: {sum(row.status == 'accept' for row in results)} accepted, "
        f"{sum(row.status == 'reject' for row in results)} rejected, "
        f"{len(unbuildable)} unbuildable",
        f"Accept-labelled: {positives - len(false_rejections) - unbuildable_positives} accepted, "
        f"{len(false_rejections)} rejected, {unbuildable_positives} unbuildable",
        f"Reject-labelled: {len(false_acceptances)} accepted, "
        f"{negatives - len(false_acceptances) - unbuildable_negatives} rejected, "
        f"{unbuildable_negatives} unbuildable",
        f"False acceptances: {len(false_acceptances)}/{negatives} "
        f"({len(false_acceptances) / negatives:.2%})",
        f"False rejections: {len(false_rejections)}/{positives} "
        f"({len(false_rejections) / positives:.2%})",
    ]
    for title, rows in (
        ("False acceptance", false_acceptances),
        ("False rejection", false_rejections),
        ("Unbuildable", unbuildable),
    ):
        summary.extend(
            f"{title} {row.case['id']} [{row.case['label']}]: {row.case['text']}\n"
            f"  Label: {row.case['reason']}\n  Result: {row.detail}"
            for row in rows
        )
    report = "\n".join(summary)
    print(report)
    # Collect all mismatches before asserting, since a false acceptance must
    # not mask a simultaneous change to either pinned baseline.
    failures = []
    if false_acceptances:
        failures.append("False acceptances are not permitted")
    actual_rejections = {row.case["id"] for row in false_rejections}
    if actual_rejections != _EXPECTED_FALSE_REJECTIONS or len(false_rejections) != 72:
        failures.append(
            f"False-rejection baseline changed: new "
            f"{sorted(actual_rejections - _EXPECTED_FALSE_REJECTIONS)}, resolved "
            f"{sorted(_EXPECTED_FALSE_REJECTIONS - actual_rejections)}"
        )
    actual_unbuildable = {row.case["id"] for row in unbuildable}
    if actual_unbuildable != _EXPECTED_UNBUILDABLE:
        failures.append(
            f"Unbuildable baseline changed: new "
            f"{sorted(actual_unbuildable - _EXPECTED_UNBUILDABLE)}, resolved "
            f"{sorted(_EXPECTED_UNBUILDABLE - actual_unbuildable)}"
        )
    assert not failures, "\n".join([*failures, report])
