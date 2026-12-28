"""The published counts of the coach's reasons are the ones the code has now."""

import re
from pathlib import Path

import pytest

from benchmarks.coach_faults.count import FOLDER, count, rows
from benchmarks.coach_faults.stored import read, write

ROOT = Path(__file__).resolve().parents[2]


def test_the_published_tuning_counts_are_current() -> None:
    page = (ROOT / "docs/evaluation/coach-faults.md").read_text(encoding="utf-8")
    current = page.split("## Where the reasons come from\n")[1].split("\n## ")[0]
    cells = (line.split("|")[1:3] for line in current.splitlines() if re.search(r"\d of \d", line))
    published = {name.strip(): tuning.strip() for name, tuning in cells}
    assert published == rows(count(read(FOLDER / "tuning.json")))


def test_the_two_sets_share_no_game() -> None:
    tuning, check = (
        {entry["site"] for entry in read(FOLDER / f"{name}.json")} for name in ("tuning", "check")
    )
    assert len(tuning) == 228 and len(check) == 198
    assert not tuning & check


def test_a_stored_set_is_never_written_over() -> None:
    with pytest.raises(SystemExit, match="stored record"):
        write(FOLDER / "check.json", {}, [])
