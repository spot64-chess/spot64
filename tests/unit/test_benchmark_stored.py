"""The benchmark tools refuse to write to files that git tracks."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from benchmarks.stored import refuse_stored


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "stored.jsonl").write_text("{}\n")
    subprocess.run(["git", "add", "stored.jsonl"], cwd=tmp_path, check=True)
    (tmp_path / "new.jsonl").write_text("{}\n")
    return tmp_path


def test_a_tracked_file_is_refused(repo: Path) -> None:
    with pytest.raises(SystemExit, match="stored record"):
        refuse_stored(repo / "new.jsonl", repo / "stored.jsonl")


def test_a_link_to_a_tracked_file_is_refused(repo: Path) -> None:
    (repo / "link.jsonl").symlink_to(repo / "stored.jsonl")
    with pytest.raises(SystemExit, match="stored record"):
        refuse_stored(repo / "link.jsonl")


def test_untracked_and_missing_files_pass(repo: Path, tmp_path: Path) -> None:
    refuse_stored(repo / "new.jsonl", repo / "missing.md", tmp_path / "no" / "folder.md")
