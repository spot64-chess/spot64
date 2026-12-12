"""Registry-wide candidate, order, partition and evaluation-drop contracts."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from hypothesis.strategies import DataObject, DrawFn

from spot64.learning.diagnosis.models import DiagnosisCandidate
from spot64.learning.evidence.models import Evidence
from spot64.learning.evidence.motifs import CAPABILITIES
from tests.property.profiles import property_settings
from tests.property.strategies import LessonSearch, lesson_search, motif_search
from tests.property.test_evidence_composition import (
    DETECTOR_CODES,
    PLAYER,
    compose,
    detector_for,
    note_case,
    opportunity_for,
)

# An admissible positive witness for each flag-based detector, with the
# documented confidence values independent of the generated candidate.
_PAYLOADS: dict[str, tuple[str, dict[str, Any], str | None]] = {
    "board_awareness.hanging_piece": (
        "blunder_analysis",
        {"blunder_type": "hanging_piece_lost"},
        None,
    ),
    "threat_processing.missed_check": (
        "missed_opportunity",
        {"missed_type": "check"},
        "was_unique_best",
    ),
    "threat_processing.missed_capture": (
        "missed_opportunity",
        {"missed_type": "capture"},
        "was_only_winning_line",
    ),
    "threat_processing.missed_direct_threat": (
        "blunder_analysis",
        {"blunder_type": "missed_direct_threat"},
        "opponent_executed_threat",
    ),
    "threat_processing.allowed_mate": ("blunder_analysis", {"blunder_type": "allowed_mate"}, None),
    "tactics.fork.knight": (
        "missed_tactic",
        {"tactic_type": "knight_fork"},
        "results_in_material_gain",
    ),
    "tactics.pin": ("missed_tactic", {"tactic_type": "pin"}, "wins_material"),
    "tactics.overloaded_defender": (
        "missed_tactic",
        {"tactic_type": "overloaded_defender"},
        "wins_material",
    ),
    "calculation.stopped_too_early": (
        "calculation_error",
        {"error_type": "stopped_early", "sequence_plies": 3, "sharp_eval_swing": True},
        None,
    ),
    "opening.delayed_development": (
        "opening_analysis",
        {"issue": "delayed_development", "tempo_loss": 1.6},
        None,
    ),
    "positional.king_safety_neglect": (
        "positional_analysis",
        {"issue": "king_safety_neglect", "incoming_threat": "e7e5"},
        None,
    ),
}
_CONFIDENCES = {code: {0.8, 1.0} if flag else {1.0} for code, (_, _, flag) in _PAYLOADS.items()} | {
    "calculation.stopped_too_early": {0.8},
    "opening.delayed_development": {0.9},
    "positional.king_safety_neglect": {0.85},
    **dict.fromkeys(CAPABILITIES, {1.0}),
}


@st.composite
def _generated_rows(draw: DrawFn, code: str) -> list[dict[str, Any]]:
    if code in CAPABILITIES:
        return []  # These detectors need real board-backed evidence, not a flag.
    kind, positive, flag = _PAYLOADS[code]
    payload = positive.copy()
    if flag is not None:
        payload[flag] = draw(st.booleans())
    if "sequence_plies" in payload:
        payload["sequence_plies"] = draw(st.integers(3, 8))
    if "tempo_loss" in payload:
        payload["tempo_loss"] = draw(st.integers(151, 500)) / 100
    # Two positive rows catch first-match and deduplication bugs. A third row
    # varies the data in its own domain, including values around numeric gates.
    noisy = {
        **payload,
        "sequence_plies": draw(st.integers(0, 8)),
        "tempo_loss": draw(st.integers(0, 300)) / 100,
        "sharp_eval_swing": draw(st.booleans()),
        "incoming_threat": draw(st.sampled_from(("", "e7e5"))),
    }
    return [
        {"kind": kind, "payload": positive},
        {"kind": kind, "payload": payload},
        {"kind": draw(st.sampled_from((kind, "engine_analysis"))), "payload": noisy},
    ]


def registry_evidence(
    search: LessonSearch, code: str, rows: list[dict[str, Any]]
) -> tuple[list[Evidence], set[str]]:
    evidence = compose(search)
    if code in CAPABILITIES:
        proof = next(
            item
            for item in evidence
            if item.kind == "missed_tactic" and f"tactics.{item.payload.get('tactic_type')}" == code
        )
        evidence.append(proof.model_copy(update={"evidence_id": "second-motif"}))
        return evidence, {proof.evidence_id, "second-motif"}
    for index, row in enumerate(rows):
        evidence.append(
            Evidence(
                evidence_id=f"generated-{index}",
                position_id="property-position",
                engine_analysis_id="",
                claim="generated evidence",
                **row,
            )
        )
    return evidence, {"generated-0", "generated-1"}


def _multiset(candidates: list[DiagnosisCandidate]) -> Counter[str]:
    return Counter(
        json.dumps(candidate.model_dump(mode="json"), sort_keys=True) for candidate in candidates
    )


async def check_registry(
    search: LessonSearch,
    code: str,
    evidence: list[Evidence],
    positives: set[str],
    *,
    before: float,
    drops: tuple[float, float],
    order: list[int],
    split: int,
) -> None:
    detector = detector_for(code)
    smaller, larger = (opportunity_for(search, before, before - drop) for drop in drops)

    async def detect(items: list[Evidence], *, low: bool = False) -> Counter[str]:
        candidates = await detector.detect(smaller if low else larger, items, PLAYER)
        ids = {item.evidence_id for item in items}
        returned = set()
        for candidate in candidates:
            assert candidate.skill_id == code
            assert set(candidate.evidence_ids) <= ids
            assert candidate.confidence in _CONFIDENCES[code]
            returned.update(candidate.evidence_ids)
        if not low and items is evidence and drops[1] >= 2.005:
            assert positives <= returned
        return _multiset(candidates)

    original = await detect(evidence)
    reordered = [evidence[index] for index in order]
    assert original == await detect(reordered)
    assert original == await detect(reordered[:split]) + await detect(reordered[split:])
    # Compare with a growing drop at a fixed starting score. Some detectors
    # compare a float to 2.0; motifs round each score separately to centipawns.
    assert await detect(evidence, low=True) <= original


# max_examples per registry key: 40 in ci, 400 in explore. Every example
# calls the detector five times; this budget keeps the 14-key product bounded.
@pytest.mark.parametrize("code", DETECTOR_CODES)
@property_settings(max_examples_percent=40)
@given(data=st.data())
def test_registry_detector_contract(code: str, data: DataObject) -> None:
    search = data.draw(motif_search(code) if code in CAPABILITIES else lesson_search())
    rows = data.draw(_generated_rows(code))
    before = data.draw(st.integers(-9000, 9000)) / 1000
    low = data.draw(st.sampled_from((0.999, 1.0, 1.001, 1.994, 1.995, 1.999, 2.0, 2.005, 3.0)))
    high = data.draw(
        st.sampled_from(tuple(drop for drop in (1.0, 1.001, 1.995, 2.0, 2.005, 3.01) if drop > low))
    )
    evidence, positives = registry_evidence(search, code, rows)
    order = data.draw(st.permutations(range(len(evidence))))
    split = data.draw(st.integers(0, len(order)))
    drops = (low, high)
    note_case(
        "detector_registry",
        search,
        expected="invariants",
        code=code,
        rows=rows,
        before=before,
        drops=drops,
        order=order,
        split=split,
    )
    asyncio.run(
        check_registry(
            search, code, evidence, positives, before=before, drops=drops, order=order, split=split
        )
    )
