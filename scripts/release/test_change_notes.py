"""Exercise release notes against real, independent Git snapshots."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from change_notes import range_notes, stable_section


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    ).stdout.strip()


def commit(root: Path) -> str:
    git(root, "add", "-A")
    git(root, "commit", "-qm", "snapshot")
    return git(root, "rev-parse", "HEAD")


def changelog(root: Path, text: str) -> None:
    (root / "CHANGELOG.md").write_text("# Change Log\n\n" + text, encoding="utf-8")


def fragment(root: Path, name: str, text: str) -> None:
    folder = root / "changelog.d"
    folder.mkdir(exist_ok=True)
    (folder / f"{name}.md").write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.name", "Notes Test")
    git(tmp_path, "config", "user.email", "notes@example.invalid")
    return tmp_path


def test_preview_ranges_and_first_stable_preparation(repo: Path) -> None:
    historic = (
        "## [0.2.0]\n\n### Added\n\n- Older feature.\n\n### Known issues\n\n- Existing issue.\n"
    )
    changelog(repo, historic)
    stable = commit(repo)
    changelog(repo, "## [Unreleased]\n\n### Added\n\n- Legacy change.\n\n" + historic)
    first_preview = commit(repo)
    fragment(repo, "cutover", "### Changed\n\n- Notes cutover.\n")
    changelog(
        repo,
        "## [Unreleased]\n\n### Added\n\n- Last legacy change.\n- Legacy change.\n\n" + historic,
    )
    second_preview = commit(repo)
    assert range_notes(repo, stable, first_preview) == "### Added\n\n- Legacy change.\n"
    assert range_notes(repo, first_preview, second_preview) == (
        "### Added\n\n- Last legacy change.\n\n### Changed\n\n- Notes cutover.\n"
    )
    section = stable_section(repo, stable, second_preview, "0.3.0", "2026-12-08")
    assert section == (
        "## [0.3.0] - 2026-12-08\n\n### Added\n\n- Last legacy change.\n- Legacy change.\n"
        "\n### Changed\n\n- Notes cutover.\n"
    )
    changelog(repo, section + "\n" + historic)
    promoted = commit(repo)
    assert range_notes(repo, second_preview, promoted) == ""
    assert range_notes(repo, stable, promoted) == section.split("\n\n", 1)[1]
    fragment(repo, "next", "### Fixed\n\n- Another change.\n")
    next_preview = commit(repo)
    assert range_notes(repo, promoted, next_preview) == "### Fixed\n\n- Another change.\n"


def test_divergent_stable_and_cherry_picked_fragment(repo: Path) -> None:
    changelog(repo, "## [0.1.0]\n\n### Added\n\n- History.\n")
    fragment(repo, "common", "### Added\n- Common.\n")
    base = commit(repo)
    git(repo, "branch", "release", base)
    fragment(repo, "shared", "### Fixed\n- Cherry picked fix.\n")
    shared = commit(repo)
    fragment(repo, "main-only", "### Changed\n- Main only.\n")
    main = commit(repo)
    git(repo, "switch", "release")
    git(repo, "cherry-pick", "-x", shared)
    fragment(repo, "stable-only", "### Fixed\n- Stable only.\n")
    stable = commit(repo)
    git(repo, "switch", "main")
    assert range_notes(repo, stable, main) == "### Changed\n\n- Main only.\n"
    assert range_notes(repo, main, stable) == "### Fixed\n\n- Stable only.\n"
    (repo / "changelog.d" / "common.md").unlink()
    removed = commit(repo)
    with pytest.raises(ValueError, match="deleted: changelog.d/common.md"):
        range_notes(repo, stable, removed)


def test_same_filename_different_contents_conflicts(repo: Path) -> None:
    changelog(repo, "## [Unreleased]\n")
    base = commit(repo)
    git(repo, "branch", "release", base)
    fragment(repo, "conflict", "### Added\n- Main change.\n")
    main = commit(repo)
    git(repo, "switch", "release")
    fragment(repo, "conflict", "### Added\n- Stable change.\n")
    stable = commit(repo)
    with pytest.raises(ValueError, match="modified: changelog.d/conflict.md"):
        range_notes(repo, stable, main)


def test_fragment_identity_and_legacy_duplicates(repo: Path) -> None:
    fragment(repo, "first", "### Added\n- Same text.\n")
    prior = commit(repo)
    fragment(repo, "second", "### Added\n- Same text.\n")
    changelog(repo, "## [0.3.0]\n\n### Added\n\n- Same text.\n")
    head = commit(repo)
    assert range_notes(repo, prior, head) == "### Added\n\n- Same text.\n"
    assert range_notes(repo, None, head) == "### Added\n\n- Same text.\n- Same text.\n"
    assert range_notes(repo, head, head) == ""
    fragment(repo, "first", "### Added\n- Edited.\n")
    mutated = commit(repo)
    with pytest.raises(ValueError, match="modified: changelog.d/first.md"):
        range_notes(repo, prior, mutated)


def test_first_release_and_snapshot_not_working_tree(repo: Path) -> None:
    changelog(repo, "## [0.1.0]\n\n### Known issues\n\n- Initial issue.\n")
    head = commit(repo)
    changelog(repo, "## [Unreleased]\n\n### Added\n\n- Uncommitted text.\n")
    assert range_notes(repo, None, head) == "### Known issues\n\n- Initial issue.\n"
    assert stable_section(repo, head, head, "0.1.1", "2026-12-08") == "## [0.1.1] - 2026-12-08\n"


@pytest.mark.parametrize(
    "text",
    [
        "### Other\n- Entry.\n",
        "### Added\n- One.\n- Two.\n",
        "### Added\n- \n",
        "    ### Added\n- Entry.\n",
    ],
)
def test_invalid_fragment_shape(repo: Path, text: str) -> None:
    fragment(repo, "malformed", text)
    head = commit(repo)
    with pytest.raises(ValueError, match="Invalid change fragment changelog.d/malformed.md"):
        range_notes(repo, None, head)


def test_shallow_checkout_fetches_exact_missing_previous(repo: Path, tmp_path: Path) -> None:
    changelog(repo, "## [0.1.0]\n\n### Added\n\n- Already published.\n")
    prior = commit(repo)
    fragment(repo, "new", "### Security\n- New fix.\n")
    head = commit(repo)
    # A file URL, unlike a local filesystem clone, actually honors --depth.
    clone = tmp_path.parent / f"{tmp_path.name}-shallow"
    git(repo, "clone", "-q", "--depth=1", repo.as_uri(), str(clone))
    assert range_notes(clone, prior, head) == "### Security\n\n- New fix.\n"
    assert git(clone, "rev-parse", "HEAD") == head
    assert git(clone, "status", "--porcelain") == ""
