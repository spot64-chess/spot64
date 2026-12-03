"""Check Preview numbering and gating independently of GitHub and signing keys."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import preview
import pytest


def test_next_preview_uses_utc_and_daily_sequence() -> None:
    now = datetime(2026, 12, 4, 1, tzinfo=timezone(timedelta(hours=5)))
    old = "v0.7.0-preview.20261202.9"
    first = preview.next_tag("0.7.0", [old, "v0.6.0", "preview"], now)
    assert first == "v0.7.0-preview.20261203.1"
    second = preview.next_tag("0.7.0", [old, first], now.astimezone(UTC))
    assert second == "v0.7.0-preview.20261203.2"
    assert preview.python_version(first) == "0.7.0.dev2026120301"
    assert preview.python_version(second) == "0.7.0.dev2026120302"
    assert preview.next_tag("0.7.0", [old, first, second], now + timedelta(days=1)) == (
        "v0.7.0-preview.20261204.1"
    )


@pytest.mark.parametrize(
    "tag", ["v0.7.0", "v0.7.0-preview.20260230.1", "v0.7.0-preview.20261203.01"]
)
def test_invalid_preview_identity_fails(tag: str) -> None:
    with pytest.raises(ValueError):
        preview.python_version(tag)


@pytest.mark.parametrize("failure", ["unchanged", "ci", "desktop"])
def test_preview_gate_skips_without_planning_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    tag = "v0.7.0-preview.20261203.1"
    head = "new-commit"
    previous = head if failure == "unchanged" else "previous-commit"
    responses = {
        "tags?per_page=100": [[{"name": tag, "commit": {"sha": previous}}]],
        "releases?per_page=100": [[{"tag_name": tag, "draft": False, "published_at": "date"}]],
        f"actions/workflows/ci.yml/runs?head_sha={head}&per_page=1": {
            "workflow_runs": [{"conclusion": "failure" if failure == "ci" else "success"}]
        },
        f"actions/workflows/desktop.yml/runs?head_sha={head}&per_page=1": {
            "workflow_runs": [] if failure == "desktop" else [{"conclusion": "success"}]
        },
    }
    api = Mock(side_effect=lambda endpoint, **kwargs: responses[endpoint])
    monkeypatch.setattr(preview, "github", api)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    preview.plan("preview", head)
    assert not (tmp_path / "output").exists()
    expected = {"unchanged": "main has not changed", "ci": "latest CI", "desktop": "latest Desktop"}
    assert expected[failure] in (tmp_path / "summary").read_text()


@pytest.mark.parametrize("mode", ["preview", "preview-dry-run"])
def test_publication_waits_while_main_carries_a_released_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    head = "main-head"
    responses: dict[str, Any] = {
        "tags?per_page=100": [[{"name": "v0.7.0", "commit": {"sha": "candidate"}}]],
        "releases?per_page=100": [[{"tag_name": "v0.7.0", "draft": False, "published_at": "d"}]],
        f"actions/workflows/ci.yml/runs?head_sha={head}&per_page=1": {
            "workflow_runs": [{"conclusion": "success"}]
        },
        f"actions/workflows/desktop.yml/runs?head_sha={head}&per_page=1": {
            "workflow_runs": [{"conclusion": "success"}]
        },
    }
    monkeypatch.setattr(
        preview, "github", Mock(side_effect=lambda endpoint, **kw: responses[endpoint])
    )
    monkeypatch.setattr(preview, "ROOT", tmp_path)
    config = tmp_path / preview.SHELL / "tauri.conf.json"
    config.parent.mkdir(parents=True)
    config.write_text('{"version":"0.7.0"}')
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    preview.plan(mode, head)
    if mode == "preview":
        assert not (tmp_path / "output").exists()
        assert "v0.7.0 is already released" in (tmp_path / "summary").read_text()
    else:
        # A dry run publishes nothing, so it still proves the build at the current version.
        result = dict(line.split("=", 1) for line in (tmp_path / "output").read_text().splitlines())
        assert result["ready"] == "true"
        assert result["tag"].startswith("v0.7.0-preview.")


def test_successful_plan_keeps_latest_ten_and_notes_only_merged_main_prs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tags = [f"v0.7.0-preview.20261201.{n}" for n in range(1, 12)]
    stable = "v0.6.0"
    previous = tags[-1]
    head = "main-head"
    releases = [*tags, stable, "preview"]
    tag_rows = [{"name": tag, "commit": {"sha": f"sha-for-{tag}"}} for tag in releases]
    prs = [
        {"number": 7, "title": "Improve training", "merged_at": "date", "base": {"ref": "main"}},
        {"number": 8, "title": "Not merged", "merged_at": None, "base": {"ref": "main"}},
        {"number": 9, "title": "Other branch", "merged_at": "date", "base": {"ref": "topic"}},
    ]
    responses: dict[str, Any] = {
        "tags?per_page=100": [tag_rows[:6], tag_rows[6:]],
        "releases?per_page=100": [
            [
                {
                    "tag_name": tag,
                    "draft": False,
                    "published_at": "date",
                    "prerelease": tag != stable,
                }
                for tag in releases
            ]
        ],
        f"actions/workflows/ci.yml/runs?head_sha={head}&per_page=1": {
            "workflow_runs": [{"conclusion": "success"}]
        },
        f"actions/workflows/desktop.yml/runs?head_sha={head}&per_page=1": {
            "workflow_runs": [{"conclusion": "success"}]
        },
        f"compare/sha-for-{previous}...{head}?per_page=100": [
            {"status": "ahead", "commits": [{"sha": "abc"}]},
            {"status": "ahead", "commits": [{"sha": "xyz"}]},
        ],
        "commits/abc/pulls?per_page=100": [prs],
        "commits/xyz/pulls?per_page=100": [prs[:1]],
    }
    monkeypatch.setattr(
        preview, "github", Mock(side_effect=lambda endpoint, **kw: responses[endpoint])
    )
    monkeypatch.setattr(preview, "ROOT", tmp_path)
    monkeypatch.chdir(tmp_path)
    config = tmp_path / preview.SHELL / "tauri.conf.json"
    config.parent.mkdir(parents=True)
    config.write_text('{"version":"0.7.0"}')
    (tmp_path / "CHANGELOG.md").write_text(
        "# Change Log\n\n## [Unreleased]\n\n### Added\n\n- Training plans.\n\n"
        "## [0.6.0] - 2026-11-30\n\n- Old.\n"
    )
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    preview.plan("preview", head)
    result = dict(line.split("=", 1) for line in (tmp_path / "output").read_text().splitlines())
    assert result["ready"] == "true"
    assert json.loads(result["prune"]) == [tags[1], tags[0]]
    assert (tmp_path / "preview-notes.md").read_text() == (
        "## Change log\n\n### Added\n\n- Training plans.\n\n## Changes\n\n- Improve training (#7)\n"
    )


CHANGELOG = """# Change Log

## [Unreleased]

### Fixed

- Next version's fix.

## [0.7.0] - 2026-12-01

### Added

- Prepared for 0.7.0.

## [0.6.0] - 2026-11-30

- Old.
"""


@pytest.mark.parametrize(
    ("version", "notes"),
    [
        # After release prep, the version's own section, not the next version's entries.
        ("0.7.0", "## Change log\n\n### Added\n\n- Prepared for 0.7.0.\n\n"),
        # Before release prep, the version's entries are under [Unreleased].
        ("0.8.0", "## Change log\n\n### Fixed\n\n- Next version's fix.\n\n"),
    ],
)
def test_preview_notes_take_the_change_log_section_for_the_build_version(
    version: str, notes: str
) -> None:
    assert preview.changelog_notes(CHANGELOG, version) == notes


def test_preview_notes_leave_out_an_empty_change_log_and_reject_a_missing_one() -> None:
    assert (
        preview.changelog_notes(
            "# Change Log\n\n## [Unreleased]\n\n## [0.7.0]\n\n- Old.\n", "0.8.0"
        )
        == ""
    )
    with pytest.raises(ValueError, match=r"no \[0\.8\.0\] or \[Unreleased\]"):
        preview.changelog_notes("# Change Log\n\n## [0.7.0]\n\n- Old.\n", "0.8.0")


@pytest.mark.parametrize(
    ("releases", "previews", "branches", "skipped_by"),
    [
        # The first 0.7 candidate is under test; main already carries the next version.
        (
            {"v0.6.0": "stable", "v0.7.0": "candidate"},
            ["v0.7.0-preview.20261201.1"],
            ["0.7"],
            "v0.7.0",
        ),
        # 0.7.0 failed and stays a pre-release; its fix 0.7.1 is under test.
        (
            {"v0.6.0": "stable", "v0.7.0": "candidate", "v0.7.1": "candidate"},
            ["v0.7.0-preview.20261201.1"],
            ["0.7"],
            "v0.7.1",
        ),
        # 0.7.1 was promoted; the failed 0.7.0 candidate no longer holds Preview back.
        ({"v0.6.0": "stable", "v0.7.0": "candidate", "v0.7.1": "stable"}, [], ["0.7"], None),
        # A later patch candidate of a Stable version is older than the Preview builds,
        # so Preview players never receive it and Preview carries on.
        (
            {"v0.7.0": "stable", "v0.7.1": "candidate"},
            ["v0.8.0-preview.20261210.1"],
            ["0.7"],
            None,
        ),
        # A pre-release from before release branches (v0.1.0) is not under test, even
        # when a longer branch name starts with its own (release/0.10).
        ({"v0.1.0": "candidate"}, [], ["0.10"], None),
        # Versions compare as numbers: v0.10.0 is newer than v0.9.0.
        ({"v0.9.0": "stable", "v0.10.0": "candidate"}, [], ["0.10"], "v0.10.0"),
        # A draft is not a published candidate.
        ({"v0.7.0": "stable", "v0.7.1": "draft"}, [], ["0.7"], None),
    ],
)
def test_publication_waits_while_preview_players_receive_a_candidate_under_test(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    releases: dict[str, str],
    previews: list[str],
    branches: list[str],
    skipped_by: str | None,
) -> None:
    head = "main-head"
    rows = [
        {
            "tag_name": tag,
            "draft": kind == "draft",
            "published_at": "d" if kind != "draft" else None,
        }
        | {"prerelease": kind != "stable"}
        for tag, kind in releases.items()
    ] + [
        {"tag_name": tag, "draft": False, "published_at": "d", "prerelease": True}
        for tag in previews
    ]

    def api(endpoint: str, **kwargs: Any) -> Any:
        if endpoint == "tags?per_page=100":
            return [
                [
                    {"name": row["tag_name"], "commit": {"sha": f"sha-{row['tag_name']}"}}
                    for row in rows
                ]
            ]
        if endpoint == "releases?per_page=100":
            return [rows]
        if endpoint.startswith("actions/workflows/"):
            return {"workflow_runs": [{"conclusion": "success"}]}
        if endpoint.startswith("git/matching-refs/heads/release/"):
            prefix = "refs/" + endpoint.removeprefix("git/matching-refs/")
            refs = [f"refs/heads/release/{name}" for name in branches]
            return [{"ref": ref} for ref in refs if ref.startswith(prefix)]
        if endpoint.startswith("compare/"):
            # A Stable tag on its release branch has diverged from main.
            return [{"status": "diverged", "commits": [{"sha": "abc"}]}]
        assert endpoint == "commits/abc/pulls?per_page=100"
        return [[{"number": 7, "title": "Fix clock", "merged_at": "d", "base": {"ref": "main"}}]]

    monkeypatch.setattr(preview, "github", api)
    monkeypatch.setattr(preview, "ROOT", tmp_path)
    monkeypatch.chdir(tmp_path)
    config = tmp_path / preview.SHELL / "tauri.conf.json"
    config.parent.mkdir(parents=True)
    config.write_text('{"version":"0.11.0"}')
    (tmp_path / "CHANGELOG.md").write_text("# Change Log\n\n## [Unreleased]\n")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    preview.plan("preview", head)
    summary = (tmp_path / "summary").read_text()
    if skipped_by:
        assert not (tmp_path / "output").exists()
        assert f"{skipped_by} is a release candidate under test" in summary
    else:
        result = dict(line.split("=", 1) for line in (tmp_path / "output").read_text().splitlines())
        assert result["tag"].startswith("v0.11.0-preview.")
        assert (tmp_path / "preview-notes.md").read_text() == "## Changes\n\n- Fix clock (#7)\n"
