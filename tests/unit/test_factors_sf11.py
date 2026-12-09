"""The committed Stockfish 11 comparison is current and every gap has a cause."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from tests.helpers.factors.sf11_compare import (
    CAUSES,
    COMPARISON,
    POSITIONS,
    REPORT,
    ROOT,
    STATUS_TEXT,
    TOLERANCE,
    TRACE,
    build,
    render,
)

# The Stockfish 11 build of the #9 run (tests/fixtures/engine_traces/README.md).
SF11_BINARY_SHA256 = "4d3ae69a83fe356e9a20e33bbbebbec839e7f122e9048d4a182c0a21f1049474"


def _ported_trace_bytes() -> bytes:
    """The trace file as ported: the #9 collection without its provenance."""
    data = json.loads(TRACE.read_text())
    ported = {"engine": data["engine"], "traces": data["traces"]}
    return (json.dumps(ported, indent=1) + "\n").encode()


def test_ported_files_match_their_recorded_digests() -> None:
    manifest = (ROOT / "benchmarks/factor_calibration/PORTED.md").read_text()
    records = [line.split("|") for line in manifest.splitlines() if line.startswith("| `")]
    assert len(records) == 6
    for _, name, original, current, _ in records:
        path = ROOT / name.strip(" `")
        digest = original if current.strip() == "the same" else current
        # The #9 run added a provenance block to the trace and nothing else.
        content = _ported_trace_bytes() if path == TRACE else path.read_bytes()
        assert hashlib.sha256(content).hexdigest() == digest.strip(" `"), name


def test_the_trace_names_its_engine_positions_and_clean_commit() -> None:
    provenance = json.loads(TRACE.read_text())["provenance"]
    assert provenance["binary_sha256"] == SF11_BINARY_SHA256
    assert provenance["positions_sha256"] == hashlib.sha256(POSITIONS.read_bytes()).hexdigest()
    assert provenance["dirty"] is False
    assert len(provenance["commit"]) == 40


def test_the_trace_covers_the_committed_positions() -> None:
    def keyed(path: Path, field: str) -> list[tuple[str, str]]:
        return [(p["id"], p["fen"]) for p in json.loads(path.read_text())[field]]

    assert keyed(TRACE, "traces") == keyed(POSITIONS, "positions")


def test_comparison_fixture_is_current() -> None:
    data = build()
    assert data == json.loads(COMPARISON.read_text())
    assert render(data) == REPORT.read_text()


def test_every_difference_over_tolerance_has_a_known_cause() -> None:
    data = json.loads(COMPARISON.read_text())
    assert data["compared_positions"] >= 200
    over = [
        (r["id"], r["group"])
        for r in data["rows"]
        if abs(r["diff_mg"]) > TOLERANCE or abs(r["diff_eg"]) > TOLERANCE
    ]
    assert over == [(r["id"], r["group"]) for r in data["over_tolerance"]]
    for row in data["over_tolerance"]:
        assert row["causes"], row["id"]
        assert set(row["causes"]) <= set(CAUSES), row["causes"]


def test_skipped_positions_have_a_reason() -> None:
    data = json.loads(COMPARISON.read_text())
    assert {s["status"] for s in data["skipped"]} <= {"in_check", "lazy", "specialized"}
    section = REPORT.read_text().split("## Skipped positions\n", 1)[1].split("\n## ", 1)[0]
    rows = section.strip().splitlines()[2:]  # Skip the table header and separator.
    assert rows == [f"| {s['id']} | {STATUS_TEXT[s['status']]} |" for s in data["skipped"]]
