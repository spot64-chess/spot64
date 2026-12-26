"""The published counts of the coach's faults are the ones the code has now."""

import re
from pathlib import Path

import pytest

from benchmarks.coach_faults.count import FAULTS, FOLDER, count, table
from benchmarks.coach_faults.stored import read, write

ROOT = Path(__file__).resolve().parents[2]


def _published(name: str) -> dict[str, str]:
    """The last column of a set's table."""
    text = (ROOT / "docs/evaluation/coach-faults.md").read_text(encoding="utf-8")
    section = text.split(f"### {name}\n")[1].split("\n#")[0]
    rows = [[cell.strip() for cell in line.split("|")[1:-1]] for line in section.splitlines()]
    return {row[0]: row[-1] for row in rows if row and re.match(r"\d+ of \d+$", row[-1])}


def test_the_published_tuning_counts_are_current() -> None:
    found = table(count(read(FOLDER / "tuning.json")))
    current = {
        fault: next(line for line in found.splitlines() if line.startswith(f"| {fault} |"))
        for fault, _ in FAULTS
    }
    assert {fault: row.split("|")[2].strip() for fault, row in current.items()} == _published(
        "Tuning"
    )


def test_the_two_sets_share_no_game() -> None:
    tuning, check = (
        {entry["site"] for entry in read(FOLDER / f"{name}.json")} for name in ("tuning", "check")
    )
    assert len(tuning) == 228 and len(check) == 198
    assert not tuning & check


def test_a_stored_set_is_never_written_over() -> None:
    with pytest.raises(SystemExit, match="stored record"):
        write(FOLDER / "check.json", {}, [])
