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
from benchmarks.narrator.replay_frames import replay_frames
from benchmarks.narrator.replay_grounding import ISSUE_EXAMPLE, WRONG_SIDE, replay
from benchmarks.narrator.summarize_frame_models import (
    ARCHIVE,
    frame_summary_markdown,
    summarize_frame_run,
    write_frame_summary,
)


def test_checked_out_archive_matches_the_port_manifest() -> None:
    root = replay_grounding.ROOT
    manifest = (root / "benchmarks/narrator/PORTED.md").read_text(encoding="utf-8")
    rows = [line for line in manifest.splitlines() if line.startswith("| `benchmarks/")]
    assert rows
    for row in rows:
        name, before, here = (cell.strip().strip("`") for cell in row.strip("|").split("|"))
        expected = before if here == "the same" else here
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == expected, name


FIXTURE = json.loads(
    (Path(__file__).parents[1] / "fixtures/narrator_replay_rejections.json").read_text("utf-8")
)
REJECTIONS = FIXTURE["rejections"]


def _digest(rows: list[tuple[str, str, str]]) -> str:
    payload = json.dumps([list(row) for row in sorted(rows)], ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def test_the_replay_rejects_exactly_the_labelled_claims() -> None:
    """Every newly rejected recorded claim is pinned.

    Claims with an independent label are pinned one by one; labels ``true``
    are known false rejections, and the grounded-wording evaluation (#311)
    reports the rates. Unrecognised claims carry no truth label and are pinned
    by count and digest. A validator change that rejects or accepts a
    different recorded claim fails here until the fixture is updated.
    """
    result = replay()
    assert result.accepted_before == 5966
    assert result.runs_files == [
        "runs_20261127_213350.jsonl",
        "runs_20261127_220133.jsonl",
        "runs_20261127_221105.jsonl",
        "runs_20261127_222432.jsonl",
        "runs_20261127_223247.jsonl",
    ]
    newly = Counter((position, reason, text) for _, position, reason, text in result.examples)
    labelled = Counter((r["position_id"], r["reason"], r["text"]) for r in REJECTIONS)
    assert not labelled - newly, f"no longer rejected: {sorted(labelled - newly)}"
    unchecked = list((newly - labelled).elements())
    assert {reason for _, reason, _ in unchecked} <= {FIXTURE["unchecked"]["reason"]}, [
        row for row in unchecked if row[1] != FIXTURE["unchecked"]["reason"]
    ]
    assert (len(unchecked), _digest(unchecked)) == (
        FIXTURE["unchecked"]["count"],
        FIXTURE["unchecked"]["sha256"],
    ), "the unrecognised rejections changed: update the count and digest after review"
    # The five false statements classified by hand before #311 stay rejected.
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
    } <= {text for *_, text in newly}
    # Every newly accepted claim is the unit after an evaluation slot: "{eval_diff} pawns".
    assert set(result.newly_accepted) == {"chess_token_outside_slot"}
    assert all(" pawn" in text for *_, text in result.accepted_examples)


def test_frame_replay_pins_the_menus_proofs_preservation_and_rejections() -> None:
    pin = Path(__file__).parents[1] / "fixtures/narrator_frame_replay.json"
    assert replay_frames() == json.loads(pin.read_text(encoding="utf-8"))


@pytest.mark.parametrize("stamp", ["20261212_182019", "20261212_183009", "20261212_183719"])
def test_recorded_frame_model_summaries_rebuild_from_the_archives(stamp: str) -> None:
    actual = summarize_frame_run(ARCHIVE / f"runs_{stamp}.jsonl")
    expected = json.loads((ARCHIVE / f"summary_{stamp}.json").read_text(encoding="utf-8"))
    assert actual == expected
    assert frame_summary_markdown(actual) == (ARCHIVE / f"summary_{stamp}.md").read_text(
        encoding="utf-8"
    )


def test_frame_summary_writer_refuses_to_replace_a_recorded_report(tmp_path: Path) -> None:
    raw = ARCHIVE / "runs_20261212_182019.jsonl"
    source = tmp_path / raw.name
    source.write_bytes(raw.read_bytes())
    _, report = write_frame_summary(source)
    original_report = report.read_bytes()
    report.write_bytes(original_report + b"edited report\n")

    with pytest.raises(FileExistsError, match="Refusing to change recorded summary"):
        write_frame_summary(source)

    assert report.read_bytes() == original_report + b"edited report\n"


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
