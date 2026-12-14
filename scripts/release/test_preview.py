"""Check Preview numbering and gating independently of GitHub and signing keys."""

from __future__ import annotations

import json
import subprocess
import time
from datetime import UTC, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any, Self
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
    "tag", ["v0.07.0", "v0.7.0-preview.20260230.1", "v0.7.0-preview.20261203.01"]
)
def test_invalid_preview_identity_fails(tag: str) -> None:
    with pytest.raises(ValueError):
        preview.python_version(tag)


def test_patch_preview_version_and_reserved_numbers() -> None:
    assert preview.python_version("v0.3.1") == "0.3.1"
    assert preview.next_patch_tag("0.3.0", ["v0.3.0", "v0.3.2", "v0.4.10"]) == "v0.3.3"
    assert preview.next_patch_tag("1.1.9", []) == "v1.1.10"


# The upload job's download steps, as the Actions jobs API names them.
DOWNLOAD = "Run actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333"

# The one instant every test and the gate read as now. With the real clock, a run that crosses
# 00:00 UTC builds yesterday's tags at collection and gates them against today's date.
NOW = datetime(2026, 12, 6, 12, tzinfo=UTC)


class PinnedClock(datetime):
    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Self:
        return cls.fromtimestamp(NOW.timestamp(), tz)


@pytest.fixture(autouse=True)
def pinned_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(preview, "datetime", PinnedClock)


class Actions:
    """GitHub's tags, releases and Actions runs for the gate, without GitHub.

    A run attempt reads as queued, then in progress, then ends with its scripted conclusion.
    """

    def __init__(self, main: str, tags: dict[str, str], releases: list[dict[str, Any]]) -> None:
        self.main = main  # main's head when a workflow is dispatched
        self.tags = tags
        self.releases = releases
        self.runs: dict[int, dict[str, Any]] = {}
        self.endings: dict[int, list[str]] = {}
        # The conclusions of each attempt of the next dispatched run, per workflow.
        self.dispatched: dict[str, list[str]] = {}
        self.dispatches: list[str] = []
        self.reruns: list[int] = []
        self.queries: list[str] = []
        self.hidden_reads = 0
        self.visibility_misses: list[int] = []
        # The CI follow-up re-runs the next run first, so the gate's own re-run fails.
        self.follow_up_first = False
        # The job, and its step, that failed in a run's attempts, by run: one for every
        # attempt, or a list with one per attempt.
        self.failed_job: dict[int, tuple[str, str] | list[tuple[str, str]]] = {}

    def tag_inventory(self) -> tuple[dict[str, str], dict[str, str]]:
        return self.tags, {
            r["tag_name"]: r["preview_day"] for r in self.releases if r.get("preview_day")
        }

    def add(
        self,
        workflow: str,
        event: str,
        endings: list[str],
        *,
        branch: str = "main",
        head: str = "",
        done: bool = False,
        attempt: int = 1,
        title: str = "",
    ) -> int:
        number = len(self.runs) + 1
        self.runs[number] = {
            "id": number,
            "workflow": workflow,
            "event": event,
            "head_sha": head or self.main,
            "head_branch": branch,
            "run_attempt": attempt,
            "status": "completed" if done else "queued",
            "conclusion": endings[attempt - 1] if done else None,
            "html_url": f"https://runs/{number}",
            "created_at": f"2026-12-06T{number:02d}:00:00Z",
            # release.yml's run name: a Release run is a Preview run unless the test names it.
            "display_title": title or (preview.PREVIEW_RUN if workflow == "release.yml" else ""),
        }
        self.endings[number] = endings
        return number

    def __call__(
        self,
        endpoint: str,
        *,
        paginate: bool = False,
        method: str = "GET",
        fields: dict[str, Any] | None = None,
    ) -> Any:
        if endpoint == "tags?per_page=100":
            return [[{"name": name, "commit": {"sha": sha}} for name, sha in self.tags.items()]]
        if endpoint == "releases?per_page=100":
            return [self.releases]
        path, _, query = endpoint.partition("?")
        parts = path.split("/")
        if path.endswith("/runs"):
            self.queries.append(query)
            params = dict(item.split("=", 1) for item in query.split("&"))
            runs = [
                dict(run)
                for run in reversed(self.runs.values())
                if run["workflow"] == parts[2]
                and run["head_sha"] == params.get("head_sha", run["head_sha"])
                and run["head_branch"] == params.get("branch", run["head_branch"])
                and run["event"] == params.get("event", run["event"])
            ]
            return [{"workflow_runs": runs}]
        if path.endswith("/jobs"):
            failures = self.failed_job.get(int(parts[2]), ("Signed build (macos-15)", "Build"))
            if isinstance(failures, list):
                failures = failures[int(parts[4]) - 1]
            name, failed = failures
            names = [DOWNLOAD, preview.UPLOAD_STEP] if name == preview.UPLOAD_JOB else [failed]
            reached = names.index(failed)
            conclusions = ["success"] * reached + ["failure"] + ["skipped"] * len(names)
            steps = [
                {"name": step, "conclusion": c} for step, c in zip(names, conclusions, strict=False)
            ]
            return [{"jobs": [{"name": name, "conclusion": "failure", "steps": steps}]}]
        if path.endswith("/dispatches"):
            assert method == "POST" and fields == {"ref": "main", "return_run_details": True}
            self.dispatches.append(parts[2])
            number = self.add(parts[2], "workflow_dispatch", self.dispatched[parts[2]])
            if self.hidden_reads:
                self.visibility_misses.append(number)
            return {"workflow_run_id": number}
        run = self.runs[int(parts[2])]
        if path.endswith("/rerun-failed-jobs"):
            assert method == "POST" and run["status"] == "completed"
            run.update(run_attempt=run["run_attempt"] + 1, status="queued", conclusion=None)
            if self.follow_up_first:
                self.follow_up_first = False
                raise subprocess.CalledProcessError(1, "gh")
            self.reruns.append(run["id"])
            return None
        if self.hidden_reads and run["id"] in self.visibility_misses:
            self.hidden_reads -= 1
            raise preview.GitHubHTTPError(subprocess.CalledProcessError(1, "gh"), 404)
        if run["status"] == "queued":
            run["status"] = "in_progress"
        elif run["status"] == "in_progress":
            run["status"] = "completed"
            run["conclusion"] = self.endings[run["id"]][run["run_attempt"] - 1]
        return dict(run)


def stable(*tags: str) -> list[dict[str, Any]]:
    return [
        {"tag_name": tag, "draft": False, "published_at": "d", "prerelease": False} for tag in tags
    ]


def today_preview(number: int = 1) -> str:
    return f"v0.8.0-preview.{NOW:%Y%m%d}.{number}"


def results(tmp_path: Path) -> dict[str, str] | None:
    output = tmp_path / "output"
    if not output.exists():
        return None
    return dict(line.split("=", 1) for line in output.read_text().splitlines())


def run_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    actions: Actions,
    head: str,
    *,
    version: str = "0.8.0",
) -> list[tuple[str, str]]:
    """Runs the gate on `head`, and returns the issue reports it made."""
    reports: list[tuple[str, str]] = []
    monkeypatch.setattr(preview, "github", actions)
    monkeypatch.setattr(preview, "tag_inventory", actions.tag_inventory)
    monkeypatch.setattr(preview, "wait", lambda: None)
    monkeypatch.setattr(preview, "report", lambda title, body: reports.append((title, body)))
    monkeypatch.setattr(preview, "ROOT", tmp_path)
    config = tmp_path / preview.SHELL / "tauri.conf.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps({"version": version}))
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    preview.gate(head)
    return reports


def test_gate_waits_for_a_run_in_progress_and_starts_a_missing_desktop_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # An earlier gate started CI for main's head, but that day's Desktop run tested an older
    # commit, so main's head had none.
    actions = Actions("head", {"v0.7.0": "released"}, stable("v0.7.0"))
    actions.add("ci.yml", "push", ["failure"], done=True)
    started = actions.add("ci.yml", "workflow_dispatch", ["success"])
    actions.add("desktop.yml", "workflow_dispatch", ["success"], head="older", done=True)
    actions.dispatched["desktop.yml"] = ["success"]
    assert run_gate(tmp_path, monkeypatch, actions, "head", version="0.7.0") == []
    assert results(tmp_path) == {
        "sha": "head",
        "ready": "true",
        "day": f"{NOW:%Y%m%d}",
    }
    assert actions.dispatches == ["desktop.yml"]
    assert actions.reruns == []
    summary = (tmp_path / "summary").read_text()
    assert f"CI https://runs/{started}, Desktop https://runs/4" in summary
    # Only runs of main created since 00:00 UTC that day count.
    day = f"{NOW:%Y-%m-%d}"
    assert all(f"branch=main&head_sha=head&created=%3E%3D{day}&" in q for q in actions.queries)


@pytest.mark.parametrize(
    ("statuses", "expected_reads", "error_status"),
    [
        ([404, 200], 2, None),
        ([404] * 6, 6, 404),
        ([403], 1, 403),
        ([500], 1, 500),
        ([404, 403], 2, 403),
    ],
)
def test_dispatch_reads_only_the_returned_id_with_bounded_404_retry(
    monkeypatch: pytest.MonkeyPatch,
    statuses: list[int],
    expected_reads: int,
    error_status: int | None,
) -> None:
    commands: list[list[str]] = []
    sleeps: list[int] = []
    responses = iter(statuses)

    def check_output(args: list[str], *, text: bool) -> str:
        commands.append(args)
        if args[3] == "POST":
            return '{"workflow_run_id": 42}'
        status = next(responses)
        if status != 200:
            raise subprocess.CalledProcessError(1, args, output=f"HTTP/2.0 {status} Error\n\n{{}}")
        return 'HTTP/2.0 200 OK\nContent-Type: application/json\n\n{"id": 42}'

    monkeypatch.setenv("GH_REPO", "owner/repo")
    monkeypatch.setattr(subprocess, "check_output", check_output)
    monkeypatch.setattr(time, "sleep", sleeps.append)
    if error_status is None:
        assert preview.dispatch("desktop.yml") == {"id": 42}
    else:
        with pytest.raises(preview.GitHubHTTPError) as exc:
            preview.dispatch("desktop.yml")
        assert exc.value.status == error_status
    assert [(args[3], args[-1]) for args in commands] == [
        ("POST", "repos/owner/repo/actions/workflows/desktop.yml/dispatches"),
        *[("GET", "repos/owner/repo/actions/runs/42")] * expected_reads,
    ]
    assert sleeps == [10] * (expected_reads - 1)


def test_dispatch_does_not_retry_failed_post(monkeypatch: pytest.MonkeyPatch) -> None:
    failed = Mock(side_effect=subprocess.CalledProcessError(1, "gh"))
    monkeypatch.setenv("GH_REPO", "owner/repo")
    monkeypatch.setattr(subprocess, "check_output", failed)
    with pytest.raises(subprocess.CalledProcessError):
        preview.dispatch("desktop.yml")
    assert failed.call_count == 1


@pytest.mark.parametrize(
    ("endings", "passed"),
    [(["failure", "failure", "success"], True), (["failure", "failure", "failure"], False)],
)
def test_gate_re_runs_a_failed_run_until_its_third_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, endings: list[str], passed: bool
) -> None:
    actions = Actions("head", {}, [])
    run = actions.add("ci.yml", "workflow_dispatch", endings, done=True)
    actions.add("desktop.yml", "workflow_dispatch", ["success"], done=True)
    reports = run_gate(tmp_path, monkeypatch, actions, "head")
    assert actions.reruns == [run, run]
    assert actions.dispatches == []
    if passed:
        assert results(tmp_path) == {
            "sha": "head",
            "ready": "true",
            "day": f"{NOW:%Y%m%d}",
        }
        assert reports == []
    else:
        assert results(tmp_path) is None
        assert "Preview skipped: CI failed 3 attempts on head" in (tmp_path / "summary").read_text()
        [(title, body)] = reports
        assert title == preview.PREREQUISITE_ISSUE
        assert f"https://runs/{run}" in body


@pytest.mark.parametrize("conclusion", ["failure", "cancelled"])
def test_gate_replaces_a_failed_push_run_instead_of_re_running_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, conclusion: str
) -> None:
    # Re-running a push run would cancel newer push runs of main in its concurrency group.
    actions = Actions("head", {}, [])
    actions.add("ci.yml", "push", [conclusion], done=True)
    actions.add("desktop.yml", "workflow_dispatch", ["success"], done=True)
    actions.dispatched["ci.yml"] = ["failure", "success"]
    assert run_gate(tmp_path, monkeypatch, actions, "head") == []
    assert results(tmp_path) == {
        "sha": "head",
        "ready": "true",
        "day": f"{NOW:%Y%m%d}",
    }
    assert actions.dispatches == ["ci.yml"]
    # The dispatched run's failure is its second attempt in all; it is re-run once.
    assert actions.reruns == [3]


def test_gate_follows_main_when_a_dispatched_run_tests_a_newer_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    actions = Actions("newer", {}, [])
    for head in ("older", "newer"):
        actions.add("ci.yml", "push", ["success"], head=head, done=True)
    actions.dispatched["desktop.yml"] = ["success"]
    actions.hidden_reads = 1
    monkeypatch.setattr(time, "sleep", lambda _: None)
    assert run_gate(tmp_path, monkeypatch, actions, "older") == []
    assert results(tmp_path) == {
        "sha": "newer",
        "ready": "true",
        "day": f"{NOW:%Y%m%d}",
    }
    # The run started for the older head tested the newer one, and counts for it.
    assert actions.dispatches == ["desktop.yml"]
    assert actions.visibility_misses == [3]
    assert "main moved from older to newer" in (tmp_path / "summary").read_text()


def test_gate_counts_a_re_run_that_the_ci_follow_up_started_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    actions = Actions("head", {}, [])
    run = actions.add(
        "desktop.yml", "workflow_dispatch", ["failure", "failure", "success"], done=True
    )
    actions.add("ci.yml", "workflow_dispatch", ["success"], done=True)
    actions.follow_up_first = True
    assert run_gate(tmp_path, monkeypatch, actions, "head") == []
    assert results(tmp_path) == {
        "sha": "head",
        "ready": "true",
        "day": f"{NOW:%Y%m%d}",
    }
    assert actions.reruns == [run]


def test_a_later_gate_counts_the_attempts_that_failed_earlier_that_day(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The nightly gate replaced a failed push run and re-ran its dispatched run once; a
    # fallback schedule's gate finds three failed attempts and starts no fourth.
    actions = Actions("head", {}, [])
    actions.add("ci.yml", "push", ["failure"], done=True)
    dispatched = actions.add("ci.yml", "workflow_dispatch", ["failure"] * 2, done=True, attempt=2)
    actions.add("desktop.yml", "workflow_dispatch", ["success"], done=True)
    [(title, body)] = run_gate(tmp_path, monkeypatch, actions, "head")
    assert title == preview.PREREQUISITE_ISSUE and f"https://runs/{dispatched}" in body
    assert not actions.reruns and not actions.dispatches
    assert results(tmp_path) is None


@pytest.mark.parametrize(
    ("tags", "releases", "reason"),
    [
        # main is the last Preview build's commit.
        ({today_preview(): "head"}, stable(today_preview()), "main has not changed"),
        # A UTC day gets at most one Preview build, however many runs start.
        ({today_preview(): "older"}, stable(today_preview()), "today already has a Preview"),
        # An upload that failed after tagging is finished by its own re-run, not a second tag.
        ({today_preview(): "older"}, [], "today already has a Preview"),
        # A tag without a Stable release is a release in progress.
        ({"v0.8.0": "tagged"}, [], "awaiting Stable publication"),
    ],
)
def test_gate_skips_without_starting_or_waiting_for_runs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tags: dict[str, str],
    releases: list[dict[str, Any]],
    reason: str,
) -> None:
    actions = Actions("head", tags, releases)
    assert run_gate(tmp_path, monkeypatch, actions, "head") == []
    assert results(tmp_path) is None
    assert reason in (tmp_path / "summary").read_text()
    assert actions.queries == actions.dispatches == []


def test_gate_builds_when_the_last_preview_build_is_from_an_earlier_day(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    yesterday = f"v0.8.0-preview.{NOW - timedelta(days=1):%Y%m%d}.1"
    actions = Actions("head", {yesterday: "older"}, stable(yesterday))
    for workflow in ("ci.yml", "desktop.yml"):
        actions.add(workflow, "workflow_dispatch", ["success"], done=True)
    assert run_gate(tmp_path, monkeypatch, actions, "head") == []
    assert results(tmp_path) == {
        "sha": "head",
        "ready": "true",
        "day": f"{NOW:%Y%m%d}",
    }


@pytest.mark.parametrize(
    ("endings", "reported"),
    [(["failure", "success"], False), (["failure", "failure", "failure"], True)],
)
def test_retry_re_runs_a_failed_nightly_release_run_until_its_third_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, endings: list[str], reported: bool
) -> None:
    actions = Actions("head", {}, [])
    run = actions.add("release.yml", "schedule", endings, done=True)
    titles = [title for title, _ in retry(tmp_path, monkeypatch, actions, run)]
    assert titles == ([preview.RELEASE_ISSUE] if reported else [])
    assert actions.reruns == [run] * (len(endings) - 1)


@pytest.mark.parametrize("published_by_later_run", [False, True])
@pytest.mark.parametrize("later_event", ["schedule", "workflow_dispatch"])
def test_retry_leaves_a_run_that_failed_before_publishing_to_a_later_preview_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, published_by_later_run: bool, later_event: str
) -> None:
    # Both would publish the same tag; the later run's gate starts the night over. A Preview
    # build the later run already published is not this run's, which failed in a build.
    release = {
        "tag_name": "v0.8.0-preview.20261206.1",
        "draft": False,
        "published_at": "2026-12-06T03:00:00Z",
        "prerelease": True,
    }
    actions = Actions("head", {}, [release] if published_by_later_run else [])
    run = actions.add("release.yml", "workflow_dispatch", ["failure", "failure"], done=True)
    later = actions.add("release.yml", later_event, ["success"], done=True)
    assert retry(tmp_path, monkeypatch, actions, run) == []
    assert actions.reruns == []
    assert f"https://runs/{later} takes over" in (tmp_path / "summary").read_text()


@pytest.mark.parametrize("viable", [False, True])
def test_retry_skips_cancelled_successors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, viable: bool
) -> None:
    actions = Actions("head", {}, [])
    run = actions.add("release.yml", "schedule", ["failure", "success"], done=True)
    later = actions.add("release.yml", "workflow_dispatch", ["success"], done=True) if viable else 0
    cancelled = actions.add("release.yml", "schedule", ["cancelled"], done=True)
    assert retry(tmp_path, monkeypatch, actions, run) == []
    assert actions.reruns == ([] if viable else [run])
    summary = (tmp_path / "summary").read_text()
    assert f"https://runs/{cancelled} takes over" not in summary
    if viable:
        assert f"https://runs/{later} takes over" in summary


def test_retry_ignores_successors_from_another_day_or_branch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    actions = Actions("head", {}, [])
    run = actions.add("release.yml", "schedule", ["failure", "success"], done=True)
    tomorrow = actions.add("release.yml", "schedule", ["success"], done=True)
    actions.runs[tomorrow]["created_at"] = "2026-12-07T01:00:00Z"
    actions.add("release.yml", "workflow_dispatch", ["success"], done=True, branch="feature")
    assert retry(tmp_path, monkeypatch, actions, run) == []
    assert actions.reruns == [run]


@pytest.mark.parametrize(
    ("event", "title"),
    # A dry-run dispatch and a pull request run publish nothing, so they take nothing over.
    [("workflow_dispatch", "Release"), ("pull_request", preview.PREVIEW_RUN)],
)
def test_retry_re_runs_a_failed_run_when_only_a_non_preview_run_started_later(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, event: str, title: str
) -> None:
    actions = Actions("head", {}, [])
    run = actions.add("release.yml", "workflow_dispatch", ["failure", "success"], done=True)
    actions.add("release.yml", event, ["success"], done=True, title=title)
    assert retry(tmp_path, monkeypatch, actions, run) == []
    assert actions.reruns == [run]


@pytest.mark.parametrize(
    ("failed_step", "re_run"),
    [
        # The upload step may have created the tag and release before failing on the feed.
        # The later run would skip as main is unchanged, so only this run's re-run finishes it.
        (preview.UPLOAD_STEP, True),
        # Downloading the verified assets failed before anything was published.
        (DOWNLOAD, False),
    ],
)
def test_retry_re_runs_a_failed_upload_only_once_its_upload_step_ran(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failed_step: str, re_run: bool
) -> None:
    actions = Actions("head", {}, [])
    run = actions.add("release.yml", "schedule", ["failure", "success"], done=True)
    actions.failed_job[run] = (preview.UPLOAD_JOB, failed_step)
    later = actions.add("release.yml", "schedule", ["success"])
    assert retry(tmp_path, monkeypatch, actions, run) == []
    assert actions.reruns == ([run] if re_run else [])
    handed_over = f"https://runs/{later} takes over" in (tmp_path / "summary").read_text()
    assert handed_over is not re_run


@pytest.mark.parametrize(
    ("failed_job", "outcome"),
    [
        (("Signed build (macos-15)", "Build"), "so no Preview build was published"),
        ((preview.UPLOAD_JOB, DOWNLOAD), "so no Preview build was published"),
        ((preview.UPLOAD_JOB, preview.UPLOAD_STEP), "the rolling `preview` feed may not point"),
    ],
)
def test_retry_reports_a_third_failed_attempt_even_after_a_later_run_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failed_job: tuple[str, str], outcome: str
) -> None:
    actions = Actions("head", {}, [])
    run = actions.add("release.yml", "schedule", ["failure"] * 3, done=True, attempt=3)
    actions.failed_job[run] = failed_job
    actions.add("release.yml", "schedule", ["success"])
    [(title, body)] = retry(tmp_path, monkeypatch, actions, run)
    assert title == preview.RELEASE_ISSUE and outcome in body
    assert actions.reruns == []


def test_retry_reports_a_failed_gate_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The gate already retried its runs, and its own wait outlasts the follow-up job.
    actions = Actions("head", {}, [])
    run = actions.add("release.yml", "schedule", ["failure", "success"], done=True)
    gate_step = "Wait for, start or re-run CI and Desktop on main's head"
    actions.failed_job[run] = (preview.GATE_JOB, gate_step)
    [(title, _)] = retry(tmp_path, monkeypatch, actions, run)
    assert title == preview.RELEASE_ISSUE
    assert actions.reruns == []


@pytest.mark.parametrize("watched_from", [1, 3])
def test_retry_remembers_an_attempt_that_reached_the_upload_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, watched_from: int
) -> None:
    # Attempt 1 may have created the tag and release before failing on the feed; attempts 2
    # and 3 failed downloading. The run is never handed over, and the issue says the release
    # may exist, whether the follow-up watched every attempt or only saw the last.
    actions = Actions("head", {}, [])
    run = actions.add("release.yml", "schedule", ["failure"] * 3, done=True, attempt=watched_from)
    actions.failed_job[run] = [(preview.UPLOAD_JOB, preview.UPLOAD_STEP)] + [
        (preview.UPLOAD_JOB, DOWNLOAD)
    ] * 2
    actions.add("release.yml", "schedule", ["success"])
    [(title, body)] = retry(tmp_path, monkeypatch, actions, run)
    assert title == preview.RELEASE_ISSUE and "may not point to it" in body
    assert actions.reruns == [run] * (3 - watched_from)


def retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, actions: Actions, run: int
) -> list[tuple[str, str]]:
    """Runs the Release follow-up on `run`, and returns the issue reports it made."""
    reports: list[tuple[str, str]] = []
    monkeypatch.setattr(preview, "github", actions)
    monkeypatch.setattr(preview, "wait", lambda: None)
    monkeypatch.setattr(preview, "report", lambda title, body: reports.append((title, body)))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    preview.retry(str(run))
    return reports


@pytest.mark.parametrize(
    ("version", "tags", "releases", "base"),
    [
        ("0.3.0", ["v0.2.0"], stable("v0.2.0"), "0.3.0"),
        ("0.2.0", ["v0.1.0", "v0.2.0"], stable("v0.2.0"), "0.3.0"),
        ("0.3.0", ["v0.3.0"], stable("v0.3.0"), "0.3.0"),
        ("0.3.0", ["v0.3.0", "v0.3.2"], stable("v0.3.2"), "0.3.2"),
        ("0.4.0", ["v0.3.0"], stable("v0.3.0"), None),
        ("1.0.0", ["v0.3.0"], stable("v0.3.0"), None),
        ("0.3.0", ["v0.3.0"], [], None),
    ],
)
def test_preview_base_follows_main_or_latest_stable(
    version: str, tags: list[str], releases: list[dict[str, Any]], base: str | None
) -> None:
    assert preview.preview_base(version, tags, releases) == base


def auto(tag: str, day: str = "20261208", assets: bool = True) -> dict[str, Any]:
    return {
        **stable(tag)[0],
        "prerelease": True,
        "body": f"## Change log\n\n<!-- spot64-preview: {day} 123 -->",
        "preview_day": day,
        "assets": [{"name": "latest.json"}] if assets else [],
    }


@pytest.mark.parametrize(
    ("stable_tag", "published", "expected", "previous"),
    [
        (
            "v0.2.0",
            ["v0.3.0-preview.20261207.1"],
            "v0.3.0-preview.20261209.1",
            "sha-v0.3.0-preview.20261207.1",
        ),
        ("v0.3.0", ["v0.3.0-preview.20261207.1"], "v0.3.1", "sha-v0.3.0"),
        ("v0.3.0", ["v0.3.1", "v0.3.2"], "v0.3.3", "sha-v0.3.2"),
        ("v1.0.0", ["v0.3.2"], "v1.0.1", "sha-v1.0.0"),
    ],
)
def test_plan_uses_incremental_notes_and_cuts_over_only_after_stable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stable_tag: str,
    published: list[str],
    expected: str,
    previous: str,
) -> None:
    rows = stable(stable_tag) + [
        auto(tag) if "-preview." not in tag else {**stable(tag)[0], "prerelease": True}
        for tag in published
    ]
    actions = Actions("head", {r["tag_name"]: f"sha-{r['tag_name']}" for r in rows}, rows)
    monkeypatch.setattr(preview, "github", actions)
    monkeypatch.setattr(preview, "tag_inventory", actions.tag_inventory)
    monkeypatch.setattr(preview, "ROOT", tmp_path)
    monkeypatch.setattr(preview, "main_version", lambda: max("0.3.0", stable_tag[1:]))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    monkeypatch.setenv("GITHUB_RUN_ID", "987")
    notes = Mock(return_value="### Fixed\n\n- Clock.\n")
    monkeypatch.setattr(preview, "range_notes", notes)
    preview.plan("preview", "head", "20261209")
    result = results(tmp_path)
    assert result is not None and result["tag"] == expected and result["day"] == "20261209"
    notes.assert_called_once_with(tmp_path, previous, "head", include_released=False)
    body = (tmp_path / "release-notes.md").read_text()
    assert body.startswith("## Change log\n\n### Fixed\n\n- Clock.\n")
    assert ("<!-- spot64-preview: 20261209 987 -->" in body) == ("-preview." not in expected)


def test_patch_daily_guard_reserves_incomplete_tags_and_holds_owner_tag() -> None:
    rows = stable("v0.3.0")
    tags = {"v0.3.0": "stable", "v0.3.1": "older"}
    reservations = {"v0.3.1": "20261208"}
    assert "today already has" in str(
        preview.held("head", "0.3.0", tags, rows, [], reservations, "20261208")
    )
    assert preview.held("head", "0.3.0", tags, rows, [], reservations, "20261209") is None
    assert "owner release tag" in str(preview.held("head", "0.3.0", tags, rows, [], {}, "20261209"))


def test_published_preview_identity_comes_only_from_annotated_tags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def annotated(tag: str, message: str) -> dict[str, Any]:
        return {
            "name": tag,
            "target": {
                "__typename": "Tag",
                "oid": f"object-{tag}",
                "message": message,
                "target": {"__typename": "Commit", "oid": f"sha-{tag}"},
            },
        }

    def page(*nodes: dict[str, Any]) -> dict[str, Any]:
        return {"data": {"repository": {"refs": {"nodes": nodes}}}}

    monkeypatch.setenv("GH_REPO", "spot64-chess/spot64")
    monkeypatch.setattr(
        preview.subprocess,
        "check_output",
        Mock(
            return_value=json.dumps(
                [
                    page(annotated("v0.3.0", "Owner Stable\n")),
                    page(
                        annotated("v0.3.1", " <!-- spot64-preview: 20261208 123 -->\n"),
                        annotated("v0.3.2", "Owner candidate"),
                    ),
                ]
            )
        ),
    )
    tags, reservations = preview.tag_inventory()
    assert tags == {f"v0.3.{n}": f"sha-v0.3.{n}" for n in range(3)}
    assert reservations == {"v0.3.1": "20261208"}
    # Editing the release description or clearing its prerelease flag cannot promote it.
    rows = stable("v0.3.0", "v0.3.1")
    rows[1]["body"] = "Edited release notes"
    monkeypatch.setattr(preview, "github", Actions("head", tags, rows))
    releases, published = preview.published_releases(reservations)
    assert published == ["v0.3.1"]
    assert preview.latest_stable(releases) == "v0.3.0"
    assert "today already has" in str(
        preview.held("head", "0.3.0", tags, releases, published, reservations, "20261208")
    )
    # A marker copied into an owner release description does not make it automatic.
    rows.append({**stable("v0.3.2")[0], "body": "<!-- spot64-preview: 20261208 123 -->"})
    releases, published = preview.published_releases(reservations)
    assert published == ["v0.3.1"]
    assert preview.latest_stable(releases) == "v0.3.2"


def test_pruning_preserves_patch_numbers_and_notes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = stable("v0.3.0") + [auto(f"v0.3.{n}", "20261207", assets=n != 1) for n in range(1, 12)]
    tags = {r["tag_name"]: f"sha-{r['tag_name']}" for r in rows}
    actions = Actions("head", tags, rows)
    monkeypatch.setattr(preview, "github", actions)
    monkeypatch.setattr(preview, "tag_inventory", actions.tag_inventory)
    monkeypatch.setattr(preview, "ROOT", tmp_path)
    monkeypatch.setattr(preview, "main_version", lambda: "0.3.0")
    monkeypatch.setattr(preview, "range_notes", Mock(return_value=""))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    preview.plan("preview", "head", "20261209")
    result = results(tmp_path)
    assert result is not None and result["tag"] == "v0.3.12"
    assert json.loads(result["prune"]) == ["v0.3.2"]


def test_previous_stable_is_the_newest_promoted_release_older_than_the_version() -> None:
    rows = [
        {
            "tag_name": tag,
            "draft": kind == "draft",
            "published_at": "d",
            "prerelease": kind != "stable",
        }
        for tag, kind in {
            "v0.9.0": "stable",
            "v0.10.0": "stable",
            "v0.10.1": "candidate",
            "v0.10.2": "draft",
            "v0.11.0": "stable",
            "v0.10.0-preview.20261201.1": "candidate",
        }.items()
    ]
    assert preview.previous_stable(rows, "0.10.3") == "0.10.0"
    assert preview.previous_stable(rows, "0.9.0") is None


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
    monkeypatch: pytest.MonkeyPatch,
    releases: dict[str, str],
    previews: list[str],
    branches: list[str],
    skipped_by: str | None,
) -> None:
    rows = [
        {**stable(tag)[0], "draft": kind == "draft", "prerelease": kind != "stable"}
        for tag, kind in releases.items()
    ] + [{**stable(tag)[0], "prerelease": True} for tag in previews]
    monkeypatch.setattr(
        preview, "github", lambda endpoint: [{"ref": f"refs/heads/release/{b}"} for b in branches]
    )
    assert preview.candidate_under_test(rows, previews) == skipped_by


def test_patch_previews_are_not_stable_candidates(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = stable("v0.3.0") + [auto("v0.3.1")]
    assert preview.candidate_under_test(rows, ["v0.3.1"]) is None
    candidate = {**stable("v0.4.0")[0], "prerelease": True}
    monkeypatch.setattr(preview, "github", lambda endpoint: [{"ref": "refs/heads/release/0.4"}])
    assert preview.candidate_under_test([*rows, candidate], ["v0.3.1"]) == "v0.4.0"
    assert preview.latest_stable(rows) == "v0.3.0"


def test_stable_notes_compare_only_previous_promoted_stable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = stable("v0.7.0") + [auto("v0.7.1"), auto("v0.7.2")]
    rows += [{**stable("v0.8.0")[0], "prerelease": True}]
    tags = {r["tag_name"]: f"sha-{r['tag_name']}" for r in rows}
    actions = Actions("head", tags, rows)
    monkeypatch.setattr(preview, "github", actions)
    monkeypatch.setattr(preview, "tag_inventory", actions.tag_inventory)
    monkeypatch.setattr(preview, "ROOT", tmp_path)
    monkeypatch.chdir(tmp_path)
    notes = Mock(return_value="### Fixed\n\n- Clock.\n")
    monkeypatch.setattr(preview, "range_notes", notes)
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text("## [Unreleased]\n\n### Fixed\n\n- Clock.\n")
    with pytest.raises(ValueError, match="add the change log section"):
        preview.stable_notes("v0.8.0", "head")
    changelog.write_text("## [0.7.0]\n\n### Added\n\n- Old.\n")
    with pytest.raises(ValueError, match="add the change log section"):
        preview.stable_notes("v0.8.0", "head")
    changelog.write_text("## [Unreleased]\n\n## [0.8.0] - 2026-12-09\n\n### Fixed\n\n- Clock.\n")
    preview.stable_notes("v0.8.0", "head")
    notes.assert_called_once_with(tmp_path, "sha-v0.7.0", "head", include_released=True)
    assert (tmp_path / "release-notes.md").read_text() == "## Change log\n\n### Fixed\n\n- Clock.\n"
    with pytest.raises(ValueError, match="Invalid Stable tag"):
        preview.stable_notes("v0.7.2-preview.20261209.1", "head")
