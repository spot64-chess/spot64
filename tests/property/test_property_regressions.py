"""Replay reviewable, Hypothesis-independent cases through the property checks.

Each JSONL row has `property` (matching the file stem), a unique `name`, `fen`,
`lines` (ordered raw engine entries with `pv` and one of `score_cp`/`score_mate`),
and `expected`. The template and SAN checks generate their own claims/slots;
other rows also have `path` (`grammar` or `slots`) and a `claim` object with
`text`, `evidence_ref`, `disclosure_level`, and optional `line` and `certainty`.
`expected` is `accepted` for template claims, `legal_prefix` or `accepted_prefix`
for line replay, the exact rejection reason for invalid claims, `stable_outcome`
for totality, and `numbered_san` for the first-move slots.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from chess_lesson_spec import ExplanationClaim

from spot64.explanations.validator import REJECTION_REASONS
from tests.property.strategies import BoardSearch, ClaimMutation
from tests.property.test_board_grounding import (
    check_accepted_lines,
    check_first_slot_san,
    check_invalid_claim,
    check_template_claims,
    check_totality,
)

_REGRESSIONS = Path(__file__).resolve().parents[1] / "fixtures" / "property_regressions"


def _cases() -> Iterator[dict[str, Any]]:
    for file in sorted(_REGRESSIONS.glob("*.jsonl")):
        for line in file.read_text(encoding="utf-8").splitlines():
            case = json.loads(line)
            assert case["property"] == file.stem
            yield case


@pytest.mark.parametrize(
    "case", list(_cases()), ids=lambda case: f"{case['property']}-{case['name']}"
)
def test_property_regression(case: dict[str, Any]) -> None:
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
