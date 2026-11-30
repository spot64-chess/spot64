"""Offline replay of the committed narrator records through today's validator.

No model runs: each stored claim is validated again against its rebuilt
grounding context (``benchmarks/narrator/replay_grounding.py``).
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

from benchmarks.narrator import replay_grounding
from benchmarks.narrator.replay_grounding import ISSUE_EXAMPLE, WRONG_SIDE, replay


def test_the_replay_rejects_only_the_classified_true_rejections() -> None:
    result = replay()
    assert result.accepted_before == 5966
    assert result.runs_files == [
        "runs_20261127_213350.jsonl",
        "runs_20261127_220133.jsonl",
        "runs_20261127_221105.jsonl",
        "runs_20261127_222432.jsonl",
        "runs_20261127_223247.jsonl",
    ]
    # Each one classified by hand as a true rejection:
    # - "you lost {material_gain} pawns": the slot is points of material, not pawns;
    # - "your opponent's position was much better after your move": still +0.61;
    # - "with the best move, {best}, your king is more exposed": the best move's
    #   line leaves the king safer than the played move's;
    # - "your opponent's king is not in immediate danger ... {check:played}": negated;
    # - "{factor:safe_pawn_threats:played} ... keep pawns safe": misreads the factor.
    assert result.newly_rejected == Counter(
        {"chess_token_outside_slot": 2, "unsupported_claim": 2, "negated_claim": 1}
    )
    # Every newly accepted claim is the unit after an evaluation slot: "{eval_diff} pawns".
    assert set(result.newly_accepted) == {"chess_token_outside_slot"}
    assert all(" pawn" in text for *_, text in result.accepted_examples)


def test_a_ported_digest_does_not_hide_an_exact_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = replay_grounding.RESULTS / "runs_20261127_213350.jsonl"
    header, *rest = run.read_text(encoding="utf-8").splitlines()
    fields = json.loads(header)
    actual = hashlib.sha256((replay_grounding.ROOT / fields["positions_file"]).read_bytes())
    fields["positions_sha256"] = actual.hexdigest()
    (tmp_path / run.name).write_text("\n".join([json.dumps(fields), *rest]), encoding="utf-8")
    monkeypatch.setitem(replay_grounding.PORTED_SETS, actual.hexdigest(), "0" * 64)
    assert replay(tmp_path).runs_files == [run.name]


def test_the_issue_example_and_its_wrong_side_follow_the_material() -> None:
    probes = replay().probes
    for text in (ISSUE_EXAMPLE, WRONG_SIDE):
        mine = [p for p in probes if p[1] == text]
        assert mine and any(expected for _, _, expected, _ in mine)
        assert all(expected == rejected for _, _, expected, rejected in mine)
