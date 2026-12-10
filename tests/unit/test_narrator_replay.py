"""Offline replay of the committed narrator records through today's validator.

No model runs: each stored claim is validated again against its rebuilt
grounding context (``benchmarks/narrator/replay_grounding.py``).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from benchmarks.narrator import replay_grounding
from benchmarks.narrator.replay_grounding import ISSUE_EXAMPLE, WRONG_SIDE, replay


def test_checked_out_archive_matches_the_port_manifest() -> None:
    root = replay_grounding.ROOT
    manifest = (root / "benchmarks/narrator/PORTED.md").read_text(encoding="utf-8")
    rows = [line for line in manifest.splitlines() if line.startswith("| `benchmarks/")]
    assert rows
    for row in rows:
        name, before, here = (cell.strip().strip("`") for cell in row.strip("|").split("|"))
        expected = before if here == "the same" else here
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == expected, name


def test_the_replay_still_rejects_known_false_statements() -> None:
    result = replay()
    assert result.accepted_before == 5966
    assert result.runs_files == [
        "runs_20261127_213350.jsonl",
        "runs_20261127_220133.jsonl",
        "runs_20261127_221105.jsonl",
        "runs_20261127_222432.jsonl",
        "runs_20261127_223247.jsonl",
    ]
    # The original five classified false statements must remain rejected.
    # Newly rejected counts are measured, not fixed to a historical validator.
    rejected = {text for *_, text in result.examples}
    assert {
        "Because of that, you lost {material_gain} pawns. "
        "You missed the chance to save your own pieces.",
        "Your opponent's position was much better after your move, "
        "with a swing of {material_gain}.",
        "Also, with the best move, {best}, your king is more exposed to attack, "
        "as shown by {factor:king_attack:best}.",
        "Your opponent's king is not in immediate danger after your move, as {check:played}.",
        "Also, {factor:safe_pawn_threats:played} reduced your chances to keep pawns safe "
        "after your move.",
    } <= rejected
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
