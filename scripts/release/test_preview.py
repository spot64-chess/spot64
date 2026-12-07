"""Check Preview numbering and gating independently of GitHub and signing keys."""

from __future__ import annotations

import json
import subprocess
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


# The upload job's download steps, as the Actions jobs API names them.
DOWNLOAD = "Run actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333"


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
    return f"v0.8.0-preview.{datetime.now(UTC):%Y%m%d}.{number}"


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
    assert run_gate(tmp_path, monkeypatch, actions, "head") == []
    assert results(tmp_path) == {"sha": "head", "ready": "true"}
    assert actions.dispatches == ["desktop.yml"]
    assert actions.reruns == []
    summary = (tmp_path / "summary").read_text()
    assert f"CI https://runs/{started}, Desktop https://runs/4" in summary
    # Only runs of main created since 00:00 UTC that day count.
    day = f"{datetime.now(UTC):%Y-%m-%d}"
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
    monkeypatch.setattr(preview.subprocess, "check_output", check_output)
    monkeypatch.setattr(preview.time, "sleep", sleeps.append)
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
    monkeypatch.setattr(preview.subprocess, "check_output", failed)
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
        assert results(tmp_path) == {"sha": "head", "ready": "true"}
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
    assert results(tmp_path) == {"sha": "head", "ready": "true"}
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
    monkeypatch.setattr(preview.time, "sleep", lambda _: None)
    assert run_gate(tmp_path, monkeypatch, actions, "older") == []
    assert results(tmp_path) == {"sha": "newer", "ready": "true"}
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
    assert results(tmp_path) == {"sha": "head", "ready": "true"}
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
    assert actions.reruns == actions.dispatches == []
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
        ({"v0.8.0": "tagged"}, [], "v0.8.0 is tagged but not released as Stable"),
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
    yesterday = f"v0.8.0-preview.{datetime.now(UTC) - timedelta(days=1):%Y%m%d}.1"
    actions = Actions("head", {yesterday: "older"}, stable(yesterday))
    for workflow in ("ci.yml", "desktop.yml"):
        actions.add(workflow, "workflow_dispatch", ["success"], done=True)
    assert run_gate(tmp_path, monkeypatch, actions, "head") == []
    assert results(tmp_path) == {"sha": "head", "ready": "true"}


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
        # main carries the next version: it numbers Preview builds.
        ("0.8.0", ["v0.7.0"], stable("v0.7.0"), "0.8.0"),
        # 2026-12-04: main still carried the released 0.2.0, so Preview builds take 0.3.0.
        ("0.2.0", ["v0.1.0", "v0.2.0"], stable("v0.2.0"), "0.3.0"),
        # A failed candidate's version, after a patch release was promoted.
        ("0.7.0", ["v0.7.0", "v0.7.1"], stable("v0.7.1"), "0.8.0"),
        # A tag without a Stable release is a release in progress, as is a promoted
        # release's next minor version that is already tagged.
        ("0.7.0", ["v0.7.0"], [], None),
        ("0.7.0", ["v0.7.0"], [{**stable("v0.7.0")[0], "prerelease": True}], None),
        ("0.7.0", ["v0.7.0", "v0.8.0"], stable("v0.7.0"), None),
    ],
)
def test_preview_base_follows_main_or_the_newest_stable_release(
    version: str, tags: list[str], releases: list[dict[str, Any]], base: str | None
) -> None:
    assert preview.preview_base(version, tags, releases) == base


@pytest.mark.parametrize("mode", ["preview", "preview-dry-run"])
def test_a_build_of_main_carrying_a_released_version_takes_the_next_minor_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    head = "main-head"
    responses: dict[str, Any] = {
        "tags?per_page=100": [[{"name": "v0.7.0", "commit": {"sha": "released"}}]],
        "releases?per_page=100": [stable("v0.7.0")],
        # v0.7.0 was tagged on main, so main left it at the tag itself.
        f"compare/{head}...released?per_page=100": [
            {"status": "behind", "merge_base_commit": {"sha": "released"}, "commits": []}
        ],
        f"compare/released...{head}?per_page=100": [{"status": "ahead", "commits": []}],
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
        "# Change Log\n\n## [Unreleased]\n\n- New.\n\n## [0.7.0] - 2026-12-01\n\n- Old.\n"
    )
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    preview.plan(mode, head)
    result = results(tmp_path)
    assert result is not None and result["tag"].startswith("v0.8.0-preview.")
    assert "numbered after 0.8.0" in (tmp_path / "summary").read_text()
    if mode == "preview":
        # v0.7.0 is the previous Stable release of 0.8.0, so its entries stay out.
        assert (tmp_path / "release-notes.md").read_text() == (
            "## Change log\n\n### Unreleased\n\n- New.\n\n"
            "No pull requests merged since the previous build.\n"
        )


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
        # The previous Stable release is older than the last Preview build: the list still
        # starts at the last Preview build.
        f"compare/{head}...sha-for-{stable}?per_page=100": [
            {"status": "behind", "merge_base_commit": {"sha": f"sha-for-{stable}"}, "commits": []}
        ],
        f"compare/sha-for-{previous}...sha-for-{stable}": {"status": "behind"},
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
    # v0.6.0 is the previous Stable release, so its entries stay out.
    assert (tmp_path / "release-notes.md").read_text() == (
        "## Change log\n\n### Unreleased\n\n#### Added\n\n- Training plans.\n\n"
        "## Changes\n\n- Improve training (#7)\n"
    )


def test_preview_notes_leave_out_pull_requests_of_a_stable_release_newer_than_the_last_preview(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    head = "main-head"
    last_preview = "v0.2.0-preview.20261203.1"
    tag_rows = [
        {"name": last_preview, "commit": {"sha": "preview-commit"}},
        {"name": "v0.2.0", "commit": {"sha": "stable-commit"}},
    ]
    rows = [
        {"tag_name": last_preview, "draft": False, "published_at": "d", "prerelease": True},
        *stable("v0.2.0"),
    ]

    def pr(number: int) -> list[list[dict[str, Any]]]:
        return [
            [
                {
                    "number": number,
                    "title": f"Change {number}",
                    "merged_at": "d",
                    "base": {"ref": "main"},
                }
            ]
        ]

    responses: dict[str, Any] = {
        "tags?per_page=100": [tag_rows],
        "releases?per_page=100": [rows],
        # v0.2.0's release branch left main at the release preparation merge, after the last
        # Preview build, and then took #110 from main: a cherry-pick (`-x`) merged by squash
        # as #111, whose title carries both numbers.
        f"compare/{head}...stable-commit?per_page=100": [
            {
                "status": "diverged",
                "merge_base_commit": {"sha": "release-prep"},
                "commits": [
                    {
                        "sha": "stable-commit",
                        "commit": {
                            "message": "fix: keep the clock (#110) (#111)\n\n"
                            "* fix: keep the clock (#110)\n\nKeeps the clock running.\n\n"
                            "(cherry picked from commit 0a1b2c3d)\n"
                            "Signed-off-by: Tom <tom@example.com>"
                        },
                    }
                ],
            }
        ],
        "compare/preview-commit...release-prep": {"status": "ahead"},
        "commits/0a1b2c3d/pulls?per_page=100": pr(110),
        # #105 and #106 merged before the release preparation merge, so they are not listed.
        f"compare/release-prep...{head}?per_page=100": [
            {"status": "ahead", "commits": [{"sha": "c108"}, {"sha": "c110"}]}
        ],
        "commits/c108/pulls?per_page=100": pr(108),
        "commits/c110/pulls?per_page=100": pr(110),
    }
    monkeypatch.setattr(
        preview, "github", Mock(side_effect=lambda endpoint, **kw: responses[endpoint])
    )
    monkeypatch.setattr(preview, "ROOT", tmp_path)
    monkeypatch.chdir(tmp_path)
    config = tmp_path / preview.SHELL / "tauri.conf.json"
    config.parent.mkdir(parents=True)
    config.write_text('{"version":"0.3.0"}')
    (tmp_path / "CHANGELOG.md").write_text(
        "# Change Log\n\n## [Unreleased]\n\n- New.\n\n## [0.2.0] - 2026-12-03\n\n- Released.\n"
    )
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    preview.plan("preview", head)
    assert (tmp_path / "release-notes.md").read_text() == (
        "## Change log\n\n### Unreleased\n\n- New.\n\n## Changes\n\n- Change 108 (#108)\n"
    )


def test_preview_notes_refuse_a_last_preview_that_main_does_not_contain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses: dict[str, Any] = {
        "compare/main-head...stable-commit?per_page=100": [
            {"status": "behind", "merge_base_commit": {"sha": "stable-commit"}, "commits": []}
        ],
        "compare/preview-commit...stable-commit": {"status": "diverged"},
    }
    monkeypatch.setattr(
        preview, "github", Mock(side_effect=lambda endpoint, **kw: responses[endpoint])
    )
    with pytest.raises(ValueError, match="have diverged"):
        preview.notes_start("preview-commit", "stable-commit", "main-head")


CHANGELOG = """# Change Log

## [Unreleased]

### Fixed

- On main only.

## [0.7.2] - 2026-12-09

- Second fix.

## [0.7.1] - 2026-12-05

- First fix, in a failed candidate.

## [0.7.0] - 2026-12-01

### Added

- Prepared for 0.7.0.

## [0.7.01] - 2026-11-30

- Not 0.7.0.

## [0.6.0] - 2026-11-30

- Old.
"""


def versions(notes: str) -> list[str]:
    return [line.removeprefix("### ") for line in notes.splitlines() if line.startswith("### ")]


@pytest.mark.parametrize(
    ("start", "previous", "expected"),
    [
        # A Preview build of main: everything above the previous Stable release.
        (None, "0.7.0", ["Unreleased", "0.7.2 - 2026-12-09", "0.7.1 - 2026-12-05"]),
        # After a patch is promoted to Stable, its fixes, moved into their own sections on
        # main (rule 32), leave Preview notes: only main's new entries remain.
        (None, "0.7.2", ["Unreleased"]),
        # A newer patch (0.7.2) still a candidate, not yet Stable: its fixes stay in the notes.
        (None, "0.7.1", ["Unreleased", "0.7.2 - 2026-12-09"]),
        # A Stable patch candidate after a failed one: both patch versions, not main's entries.
        ("0.7.2", "0.7.0", ["0.7.2 - 2026-12-09", "0.7.1 - 2026-12-05"]),
        # The first Stable release: every version down to the end of the file.
        ("0.7.0", None, ["0.7.0 - 2026-12-01", "0.7.01 - 2026-11-30", "0.6.0 - 2026-11-30"]),
        # The previous Stable release has no section here (not yet copied to main):
        # the first older version ends the entries.
        (
            None,
            "0.6.5",
            [
                "Unreleased",
                "0.7.2 - 2026-12-09",
                "0.7.1 - 2026-12-05",
                "0.7.0 - 2026-12-01",
                "0.7.01 - 2026-11-30",
            ],
        ),
    ],
)
def test_release_notes_hold_every_change_since_the_previous_stable_release(
    start: str | None, previous: str | None, expected: list[str]
) -> None:
    assert versions(preview.changelog_notes(CHANGELOG, start, previous)) == expected


def test_release_notes_keep_each_version_heading_above_its_own_entries() -> None:
    assert preview.changelog_notes(CHANGELOG, "0.7.0", "0.6.0") == (
        "## Change log\n\n### 0.7.0 - 2026-12-01\n\n#### Added\n\n- Prepared for 0.7.0.\n\n"
        "### 0.7.01 - 2026-11-30\n\n- Not 0.7.0.\n\n"
    )


def test_release_notes_leave_out_empty_versions_and_reject_a_missing_release() -> None:
    empty = "# Change Log\n\n## [Unreleased]\n\n## [0.7.0]\n\n- Old.\n"
    assert preview.changelog_notes(empty, None, "0.7.0") == ""
    with pytest.raises(ValueError, match=r"no \[0\.8\.0\] section"):
        preview.changelog_notes(empty, "0.8.0", "0.7.0")
    # A heading that only starts with the version is another version.
    with pytest.raises(ValueError, match=r"no \[0\.8\.0\] section"):
        preview.changelog_notes("## [0.8.01]\n\n- Other.\n", "0.8.0", None)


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
        if endpoint.startswith("git/matching-refs/heads/release/"):
            prefix = "refs/" + endpoint.removeprefix("git/matching-refs/")
            refs = [f"refs/heads/release/{name}" for name in branches]
            return [{"ref": ref} for ref in refs if ref.startswith(prefix)]
        if endpoint.startswith(f"compare/{head}..."):
            # Every Stable release here left main at `fork`, before any Preview build.
            return [{"status": "behind", "merge_base_commit": {"sha": "fork"}, "commits": []}]
        if endpoint.endswith("...fork"):
            return {"status": "behind"}
        if endpoint.startswith("compare/"):
            return [{"status": "ahead", "commits": [{"sha": "abc"}]}]
        if endpoint == f"commits?sha={head}&per_page=100":
            # No promoted Stable release and no Preview build: every commit of main.
            return [[{"sha": "abc"}]]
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
    monkeypatch.setattr(
        preview,
        "prerequisites",
        lambda head, day: [
            preview.Tracked(name, workflow, {"html_url": name}, passed=True)
            for workflow, name in preview.PREREQUISITES
        ],
    )
    preview.gate(head)
    if skipped_by:
        assert results(tmp_path) is None
        assert (
            f"{skipped_by} is a release candidate under test" in (tmp_path / "summary").read_text()
        )
        # A candidate published while the gate waited also stops the plan.
        preview.plan("preview", head)
        assert results(tmp_path) is None
    else:
        preview.plan("preview", head)
        result = results(tmp_path)
        assert result is not None and result["sha"] == head
        assert result["tag"].startswith("v0.11.0-preview.")
        assert (tmp_path / "release-notes.md").read_text() == "## Changes\n\n- Fix clock (#7)\n"


def test_stable_notes_come_from_the_tagged_change_log_since_the_previous_stable_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [
        {"tag_name": tag, "draft": False, "published_at": "d", "prerelease": prerelease}
        for tag, prerelease in {"v0.7.0": False, "v0.7.1": True, "v0.7.2": True}.items()
    ]
    monkeypatch.setattr(preview, "github", Mock(return_value=[rows]))
    monkeypatch.setattr(preview, "ROOT", tmp_path)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG)
    preview.stable_notes("v0.7.2")
    assert versions((tmp_path / "release-notes.md").read_text()) == [
        "0.7.2 - 2026-12-09",
        "0.7.1 - 2026-12-05",
    ]
    with pytest.raises(ValueError, match="Invalid Stable tag"):
        preview.stable_notes("v0.7.2-preview.20261209.1")
