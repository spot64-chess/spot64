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


def test_unreleased_preview_and_stable_ranges(repo: Path) -> None:
    historic = "## [0.3.0] - 2026-12-09\n\n### Fixed\n\n- Already shipped.\n"
    changelog(repo, "## [Unreleased]\n\n" + historic)
    stable = commit(repo)
    first = "### Changed\n\n- Players can replay a line from their game review.\n"
    changelog(repo, "## [Unreleased]\n\n" + first + "\n" + historic)
    preview = commit(repo)
    second = "### Added\n\n- New puzzle hints.\n"
    changelog(repo, "## [Unreleased]\n\n" + first + "\n" + second + "\n" + historic)
    head = commit(repo)
    assert range_notes(repo, preview, head) == second
    assert range_notes(repo, head, head) == ""
    section = stable_section(repo, stable, head, "0.4.0", "2026-12-10")
    assert section == "## [0.4.0] - 2026-12-10\n\n" + second + "\n" + first

    # Moving bullets into a Stable section adds no Preview notes, even when
    # that Preview predates them. The actual Stable publication includes them.
    changelog(repo, "## [Unreleased]\n\n" + section + "\n" + historic)
    candidate = commit(repo)
    assert range_notes(repo, head, candidate) == ""
    assert range_notes(repo, stable, candidate) == ""
    assert range_notes(repo, stable, candidate, include_released=True) == second + "\n" + first

    # A retry includes the previous failed candidate's entries too.
    retry_fix = "### Fixed\n\n- A new startup problem.\n"
    changelog(repo, "## [Unreleased]\n\n" + retry_fix + "\n" + section + "\n" + historic)
    retry = commit(repo)
    assert range_notes(repo, candidate, retry) == retry_fix
    assert stable_section(repo, stable, retry, "0.4.1", "2026-12-11") == (
        "## [0.4.1] - 2026-12-11\n\n" + second + "\n" + first + "\n" + retry_fix
    )


def test_rewording_matches_one_removed_bullet_not_similar_additions(repo: Path) -> None:
    old = "- Players can replay a line from their game review."
    reworded = "- Players can replay a line from the game review."
    similar = "- Players can replay a line from the game reviews."
    unrelated = "- An entirely different fix."
    changelog(repo, f"## [Unreleased]\n\n### Fixed\n\n{old}\n")
    previous = commit(repo)
    changelog(repo, f"## [Unreleased]\n\n### Fixed\n\n{reworded}\n{unrelated}\n")
    head = commit(repo)
    assert range_notes(repo, previous, head) == f"### Fixed\n\n{unrelated}\n"

    # Only the closest replacement is a rewording even with similar additions.
    changelog(repo, f"## [Unreleased]\n\n### Fixed\n\n{reworded}\n{similar}\n")
    two_additions = commit(repo)
    assert range_notes(repo, previous, two_additions) == f"### Fixed\n\n{similar}\n"

    # If the original remains, both additions are new changes.
    changelog(repo, f"## [Unreleased]\n\n### Fixed\n\n{old}\n{reworded}\n{similar}\n")
    all_three = commit(repo)
    assert range_notes(repo, previous, all_three) == f"### Fixed\n\n{reworded}\n{similar}\n"


def test_rewording_duplicate_text_across_categories_suppresses_only_one(repo: Path) -> None:
    old = "- Players can replay a line from their game review."
    reworded = "- Players can replay a line from the game review."
    similar = "- Players can replay a line from the game reviews."
    changelog(repo, f"## [Unreleased]\n\n### Changed\n\n{old}\n\n### Fixed\n\n{old}\n")
    previous = commit(repo)
    changelog(repo, f"## [Unreleased]\n\n### Changed\n\n{reworded}\n\n### Fixed\n\n{similar}\n")
    head = commit(repo)
    assert range_notes(repo, previous, head) == f"### Fixed\n\n{similar}\n"


def test_unreleased_cherry_pick_uses_bullet_text_across_divergent_branches(repo: Path) -> None:
    changelog(repo, "## [Unreleased]\n\n## [0.3.0]\n")
    base = commit(repo)
    git(repo, "branch", "release", base)
    shared = "### Fixed\n\n- Cherry-picked clock fix.\n"
    changelog(repo, "## [Unreleased]\n\n" + shared + "\n## [0.3.0]\n")
    fix = commit(repo)
    new = "### Changed\n\n- Main only.\n"
    changelog(repo, "## [Unreleased]\n\n" + new + "\n" + shared + "\n## [0.3.0]\n")
    main = commit(repo)
    git(repo, "switch", "release")
    git(repo, "cherry-pick", "-x", fix)
    # The owner has also versioned the same fix on the release branch.
    changelog(repo, "## [Unreleased]\n\n## [0.3.2]\n\n" + shared + "\n## [0.3.0]\n")
    released = commit(repo)
    assert range_notes(repo, released, main) == new


def test_duplicate_unreleased_lines_are_one_note(repo: Path) -> None:
    changelog(repo, "## [Unreleased]\n")
    baseline = commit(repo)
    line = "- Same change."
    changelog(repo, f"## [Unreleased]\n\n### Added\n\n{line}\n")
    first = commit(repo)
    changelog(repo, f"## [Unreleased]\n\n### Added\n\n{line}\n{line}\n")
    second = commit(repo)
    assert range_notes(repo, baseline, second) == f"### Added\n\n{line}\n"
    assert range_notes(repo, first, second) == ""


def test_range_crosses_fragment_migration(repo: Path) -> None:
    historic = "## [0.3.0]\n\n### Added\n\n- Shipped in Stable.\n"
    changelog(repo, historic)
    fragment(repo, "stable", "### Added\n\n- Shipped in Stable.\n")
    stable = commit(repo)
    fragment(repo, "preview", "### Changed\n\n- Shipped in Preview.\n")
    preview = commit(repo)
    fragment(repo, "new", "### Fixed\n\n- New fix since Preview.\n")
    commit(repo)
    for path in (repo / "changelog.d").glob("*.md"):
        path.unlink()
    changelog(
        repo,
        "## [Unreleased]\n\n### Changed\n\n- Shipped in Preview.\n\n"
        "### Fixed\n\n- New fix since Preview.\n\n" + historic,
    )
    migrated = commit(repo)
    assert range_notes(repo, stable, migrated) == (
        "### Changed\n\n- Shipped in Preview.\n\n### Fixed\n\n- New fix since Preview.\n"
    )
    assert range_notes(repo, preview, migrated) == "### Fixed\n\n- New fix since Preview.\n"


def test_fragment_merged_after_migration_is_one_note(repo: Path) -> None:
    historic = "## [0.3.0]\n\n### Added\n\n- Shipped in Stable.\n"
    changelog(repo, historic)
    fragment(repo, "preview", "### Changed\n\n- Shipped in Preview.\n")
    preview = commit(repo)
    (repo / "changelog.d" / "preview.md").unlink()
    unreleased = "## [Unreleased]\n\n### Changed\n\n- Shipped in Preview.\n\n"
    changelog(repo, unreleased + historic)
    migrated = commit(repo)
    fragment(repo, "late", "### Fixed\n\n- Late fragment.\n")
    late = commit(repo)
    assert range_notes(repo, preview, late) == "### Fixed\n\n- Late fragment.\n"
    assert range_notes(repo, migrated, late) == "### Fixed\n\n- Late fragment.\n"
    assert range_notes(repo, preview, late, include_released=True) == (
        "### Fixed\n\n- Late fragment.\n"
    )
    (repo / "changelog.d" / "late.md").unlink()
    changelog(repo, unreleased + "### Fixed\n\n- Late fragment.\n\n" + historic)
    moved = commit(repo)
    assert range_notes(repo, late, moved) == ""
    assert range_notes(repo, preview, moved) == "### Fixed\n\n- Late fragment.\n"


@pytest.mark.parametrize(
    "text",
    [
        "## [Unreleased] - 2026-12-09\n",
        "## [Unreleased]\n\n## [Unreleased]\n",
        "##[Unreleased]\n\n### Added\n\n- Missing heading space.\n",
        "## [Unreleased]\n\n### Other\n\n- Unknown category.\n",
        "## [Unreleased]\n\n###Added\n\n- Missing category space.\n",
        "## [Unreleased]\n\n- Missing category.\n",
        "## [Unreleased]\n\n### Added\n\n- \n",
        "## [Unreleased]\n\n### Added\n\n* Star bullet.\n",
        "## [Unreleased]\n\n### Added\n\n1. Numbered bullet.\n",
        "## [Unreleased]\n\n### Added\n\nA prose line.\n",
        "## [Unreleased]\n\n### Added\n\n- Parent.\n  - Nested bullet.\n",
        "## [Unreleased]\n\n### Added\n\n- A hard-wrapped\n  bullet.\n",
    ],
)
def test_invalid_unreleased_headings_or_bullets(repo: Path, text: str) -> None:
    changelog(repo, text)
    head = commit(repo)
    with pytest.raises(ValueError, match="Unreleased"):
        range_notes(repo, None, head)
