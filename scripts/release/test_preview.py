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
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    preview.plan("preview", head)
    result = dict(line.split("=", 1) for line in (tmp_path / "output").read_text().splitlines())
    assert result["ready"] == "true"
    assert json.loads(result["prune"]) == [tags[1], tags[0]]
    assert (tmp_path / "preview-notes.md").read_text() == "## Changes\n\n- Improve training (#7)\n"


@pytest.mark.parametrize(
    ("releases", "skipped_by"),
    [
        # The first candidate of 0.7 is under test while main already carries 0.8.0.
        ({"v0.6.0": False, "v0.7.0": True}, "v0.7.0"),
        # 0.7.0 failed and keeps its pre-release; its fix 0.7.1 is under test.
        ({"v0.6.0": False, "v0.7.0": True, "v0.7.1": True}, "v0.7.1"),
        # 0.7.1 was promoted; the failed 0.7.0 candidate no longer holds Preview back.
        ({"v0.6.0": False, "v0.7.0": True, "v0.7.1": False}, None),
    ],
)
def test_publication_waits_while_a_release_candidate_is_under_test(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    releases: dict[str, bool],
    skipped_by: str | None,
) -> None:
    head = "main-head"
    responses: dict[str, Any] = {
        "tags?per_page=100": [
            [{"name": tag, "commit": {"sha": f"sha-for-{tag}"}} for tag in releases]
        ],
        "releases?per_page=100": [
            [
                {"tag_name": tag, "draft": False, "published_at": "d", "prerelease": prerelease}
                for tag, prerelease in releases.items()
            ]
        ],
        f"actions/workflows/ci.yml/runs?head_sha={head}&per_page=1": {
            "workflow_runs": [{"conclusion": "success"}]
        },
        f"actions/workflows/desktop.yml/runs?head_sha={head}&per_page=1": {
            "workflow_runs": [{"conclusion": "success"}]
        },
        # v0.7.1 is tagged on release/0.7, so main has diverged from it.
        f"compare/sha-for-v0.7.1...{head}?per_page=100": [
            {"status": "diverged", "commits": [{"sha": "abc"}]}
        ],
        "commits/abc/pulls?per_page=100": [
            [
                {
                    "number": 7,
                    "title": "Improve training",
                    "merged_at": "date",
                    "base": {"ref": "main"},
                }
            ]
        ],
    }
    monkeypatch.setattr(
        preview, "github", Mock(side_effect=lambda endpoint, **kw: responses[endpoint])
    )
    monkeypatch.setattr(preview, "ROOT", tmp_path)
    monkeypatch.chdir(tmp_path)
    config = tmp_path / preview.SHELL / "tauri.conf.json"
    config.parent.mkdir(parents=True)
    config.write_text('{"version":"0.8.0"}')
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    preview.plan("preview", head)
    if skipped_by:
        assert not (tmp_path / "output").exists()
        assert (
            f"{skipped_by} is a release candidate under test" in (tmp_path / "summary").read_text()
        )
    else:
        result = dict(line.split("=", 1) for line in (tmp_path / "output").read_text().splitlines())
        assert result["tag"].startswith("v0.8.0-preview.")
        assert (
            tmp_path / "preview-notes.md"
        ).read_text() == "## Changes\n\n- Improve training (#7)\n"
