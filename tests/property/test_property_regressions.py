"""Replay reviewable, Hypothesis-independent cases through the property checks.

Each JSONL row has `property` (matching the file stem), a unique `name`, `fen`,
`lines` (ordered raw engine entries with `pv` and one of `score_cp`/`score_mate`),
and `expected`. The template and SAN checks generate their own claims/slots;
other rows also have `path` (`grammar` or `slots`) and a `claim` object with
`text`, `evidence_ref`, `disclosure_level`, and optional `line` and `certainty`.
`expected` is `accepted` for template claims, `legal_prefix` or `accepted_prefix`
for line replay, the exact rejection reason for invalid claims, `stable_outcome`
for totality, and `numbered_san` for the first-move slots.

Lesson rows use `fen`, `played` (UCI), the `fast`, `reply`, and `focused`
engine lines, and `swing_cp`; `mate_source` and `depth` are optional. Lesson
claim rows carry `claim`, whose reference is the `evidence-N` alias in composer
order. A motif case names a `code`; a registry case supplies that code, extra
evidence `rows`, the eval `before` and two `drops` in pawns, an input `order`
by index, and `split`. The built-in template regenerates its own claims; an
optional `better` (default false) lets the retry accept a better move it names.

Concept rows use `fen` and `finder`, with a UCI `move`, a `square`, or a
UCI `line` and White-relative `cp_white` as appropriate. A seed can also
require a specific emitted `concept`, weak-square `entry`, or helper `value`,
or with `"empty": true` that the finder finds nothing (no weak square, no fact).
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from dataclasses import fields
from pathlib import Path
from typing import Any

import chess
import pytest
from chess_lesson_spec import ExplanationClaim

from spot64.explanations.validator import REJECTION_REASONS
from spot64.explanations.weak_squares import WeakSquare
from tests.property.strategies import BoardSearch, ClaimMutation, LessonSearch
from tests.property.test_board_grounding import (
    check_accepted_lines,
    check_first_slot_san,
    check_invalid_claim,
    check_template_claims,
    check_totality,
)
from tests.property.test_concept_inputs import CONCEPT_CHECKS, ConceptInput
from tests.property.test_detector_registry import check_registry, registry_evidence
from tests.property.test_evidence_composition import check_composer, check_motif_round_trip
from tests.property.test_lesson_grounding import (
    check_invalid_lesson_claim,
    check_lesson_replay,
    check_lesson_template,
    check_lesson_totality,
    lesson_context,
)

_REGRESSIONS = Path(__file__).resolve().parents[1] / "fixtures" / "property_regressions"


def _cases() -> Iterator[dict[str, Any]]:
    for file in sorted(_REGRESSIONS.glob("*.jsonl")):
        for line in file.read_text(encoding="utf-8").splitlines():
            case = json.loads(line)
            assert case["property"] == file.stem
            yield case


def _check_lesson_regression(case: dict[str, Any]) -> None:
    search = LessonSearch(
        **{field.name: case[field.name] for field in fields(LessonSearch) if field.name in case}
    )
    family, expected = case["property"], case["expected"]
    if family == "composer_lines":
        assert expected == "legal_payload_lines"
        check_composer(search)
    elif family == "motif_round_trip":
        assert expected == "detected"
        asyncio.run(check_motif_round_trip(search, case["code"]))
    elif family == "detector_registry":
        assert expected == "invariants"
        evidence, positives = registry_evidence(search, case["code"], case["rows"])
        asyncio.run(
            check_registry(
                search,
                case["code"],
                evidence,
                positives,
                before=case["before"],
                drops=tuple(case["drops"]),
                order=case["order"],
                split=case["split"],
            )
        )
    elif family == "lesson_template":
        assert expected == "saved_replay_and_text"
        asyncio.run(check_lesson_template(search, better=case.get("better", False)))
    else:
        context = lesson_context(search)
        claim = ExplanationClaim.model_validate(case["claim"])
        if family == "lesson_replay":
            assert expected in ("legal_prefix", "accepted_prefix")
            check_lesson_replay(search, context, claim, must_accept=expected == "accepted_prefix")
        elif family == "lesson_invalid":
            assert expected in REJECTION_REASONS
            check_invalid_lesson_claim(context, claim, expected)
        elif family == "lesson_totality":
            assert expected == "stable_outcome"
            check_lesson_totality(context, claim)
        else:
            pytest.fail(f"Unknown property: {family!r}")


def _check_concept_regression(case: dict[str, Any]) -> None:
    board = chess.Board(case["fen"])
    inputs = ConceptInput(
        board,
        move=board.parse_uci(case["move"]) if "move" in case else None,
        square=chess.parse_square(case["square"]) if "square" in case else None,
        line=tuple(case.get("line", ())),
        cp_white=case.get("cp_white", 50),
    )
    result = CONCEPT_CHECKS[case["property"]](inputs, case["finder"])
    if "concept" in case:
        assert isinstance(result, tuple)
        assert any(fact.concept == case["concept"] for facts in result for fact in facts)
    if "entry" in case:
        assert isinstance(result, WeakSquare)
        assert result.square == case["entry"]
    if "value" in case:
        assert type(result) is type(case["value"]) and result == case["value"]
    if case.get("empty"):
        assert result is None or (isinstance(result, tuple) and not any(result)), result


@pytest.mark.parametrize(
    "case", list(_cases()), ids=lambda case: f"{case['property']}-{case['name']}"
)
def test_property_regression(case: dict[str, Any]) -> None:
    if case["property"] in CONCEPT_CHECKS:
        _check_concept_regression(case)
        return
    if "played" in case:
        _check_lesson_regression(case)
        return
    facts = BoardSearch(case["fen"], case["lines"]).facts()
    family = case["property"]
    expected = case["expected"]
    if family == "template_claims":
        assert expected == "accepted"
        check_template_claims(facts)
    elif family == "first_slot_san":
        assert expected == "numbered_san"
        check_first_slot_san(facts)
    else:
        path = case["path"]
        assert path in ("grammar", "slots")
        claim = ExplanationClaim.model_validate(case["claim"])
        if family == "accepted_lines":
            assert expected in ("legal_prefix", "accepted_prefix")
            check_accepted_lines(facts, path, claim, must_accept=expected == "accepted_prefix")
        elif family == "invalid_claims":
            assert expected in REJECTION_REASONS
            check_invalid_claim(facts, ClaimMutation(path, claim, expected))
        elif family == "totality":
            assert expected == "stable_outcome"
            check_totality(facts, path, claim)
        else:
            pytest.fail(f"Unknown property: {family!r}")
