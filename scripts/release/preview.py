"""Gate, plan and stamp a Preview build, and write release notes, without writing history.

Only `gate` and `retry` write to GitHub: they start and re-run CI, Desktop and Release runs,
and open or comment on an issue about runs that keep failing.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]
SHELL = Path("apps/spot64-desktop/src-tauri")
STABLE_VERSION = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
PREVIEW_TAG = re.compile(rf"v({STABLE_VERSION})-preview\.([0-9]{{8}})\.([1-9][0-9]?)")
# A Preview build of a commit needs a passing run of each, created on its UTC day.
PREREQUISITES = (("ci.yml", "CI"), ("desktop.yml", "Desktop"))
# A failing run gets this many attempts in all before the Preview build is skipped.
ATTEMPTS = 3
POLL_SECONDS = 60
# The run ID returned by a dispatch may not immediately be visible to the runs API.
VISIBILITY_READS = 6
VISIBILITY_SECONDS = 10
# main can move between choosing its head and starting a run for it; the newer head is gated.
MOVES = 5
# Events whose runs have their failed jobs re-run. A push run is replaced by a dispatched run
# instead: re-running it would cancel any newer push run of main in its concurrency group.
RERUNNABLE = {"schedule", "workflow_dispatch"}
PREREQUISITE_ISSUE = "Nightly Preview skipped: CI or Desktop failed three times on main"
RELEASE_ISSUE = "Nightly Preview build failed"
# release.yml's job and step names. A failed gate already retried the runs it waits for, and a
# re-run of it could wait longer than the Release follow-up job may run. Only the upload job's
# upload step writes tags, releases and the feed: once it ran, the run may have created its tag
# and release, which only its own re-run finishes.
GATE_JOB = "Wait for CI and Desktop to pass on main"
UPLOAD_JOB = "Publish verified assets and update the Preview feed"
UPLOAD_STEP = "Upload verified installers, bundles, signatures and manifest"
# release.yml's `run-name` for a run that may publish a Preview build, scheduled or dispatched.
PREVIEW_RUN = "Preview build"


def preview_parts(tag: str) -> tuple[str, str, int]:
    match = PREVIEW_TAG.fullmatch(tag)
    if not match:
        raise ValueError(f"Invalid Preview tag: {tag}")
    base, day, sequence = match.groups()
    datetime.strptime(day, "%Y%m%d")
    return base, day, int(sequence)


def python_version(tag: str) -> str:
    base, day, sequence = preview_parts(tag)
    return f"{base}.dev{day}{sequence:02d}"


def next_tag(base: str, tags: list[str], now: datetime) -> str:
    if not re.fullmatch(STABLE_VERSION, base):
        raise ValueError(f"Expected next Stable version, got {base}")
    day = now.astimezone(UTC).strftime("%Y%m%d")
    sequences = [
        int(match[3]) for tag in tags if (match := PREVIEW_TAG.fullmatch(tag)) and match[2] == day
    ]
    sequence = max(sequences, default=0) + 1
    if sequence > 99:
        raise ValueError("Preview version sequence exhausted for this UTC day")
    return f"v{base}-preview.{day}.{sequence}"


def version_order(tag: str) -> tuple[int, ...]:
    if PREVIEW_TAG.fullmatch(tag):
        base, day, sequence = preview_parts(tag)
        return (*map(int, base.split(".")), 0, int(day), sequence)
    if not re.fullmatch(rf"v{STABLE_VERSION}", tag):
        raise ValueError(f"Invalid release tag: {tag}")
    return (*map(int, tag[1:].split(".")), 1)


def stamp(root: Path, tag: str) -> None:
    base, _, _ = preview_parts(tag)
    config_path = root / SHELL / "tauri.conf.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    source = config["version"]
    # While main's own version is released, Preview builds take the next minor version.
    if version_order(f"v{base}") < version_order(f"v{source}"):
        raise ValueError("Preview tag is older than the source Tauri version")
    config["version"] = tag[1:]
    # Update just the root project and crate versions, including their frozen locks.
    changes = {config_path: json.dumps(config, indent=2) + "\n"}
    for relative, name, version in (
        (Path("pyproject.toml"), "spot64", python_version(tag)),
        (Path("uv.lock"), "spot64", python_version(tag)),
        (SHELL / "Cargo.toml", "spot64-desktop", tag[1:]),
        (SHELL / "Cargo.lock", "spot64-desktop", tag[1:]),
    ):
        path = root / relative
        pattern = rf'(?m)(^name = "{name}"\nversion = "){re.escape(source)}("$)'
        content, count = re.subn(pattern, rf"\g<1>{version}\g<2>", path.read_text(encoding="utf-8"))
        if count != 1:
            raise ValueError(f"Expected exactly one {name} version {source} in {relative}")
        changes[path] = content
    for path, content in changes.items():
        path.write_text(content, encoding="utf-8")


class GitHubHTTPError(subprocess.CalledProcessError):
    """A failed gh API request with a status read from its HTTP response."""

    def __init__(self, error: subprocess.CalledProcessError, status: int) -> None:
        super().__init__(error.returncode, error.cmd, error.output, error.stderr)
        self.status = status


def github(
    path: str,
    *,
    paginate: bool = False,
    method: str = "GET",
    fields: dict[str, str | bool] | None = None,
) -> Any:
    args = ["gh", "api", "--method", method]
    if paginate:
        args.extend(["--paginate", "--slurp"])
    include_status = method == "GET" and not paginate
    if include_status:
        args.append("--include")
    for name, value in (fields or {}).items():
        # -F sends true and false as JSON booleans; -f sends text unchanged.
        if isinstance(value, bool):
            args.extend(["-F", f"{name}={str(value).lower()}"])
        else:
            args.extend(["-f", f"{name}={value}"])
    endpoint = f"repos/{os.environ['GH_REPO']}/{path}"
    try:
        text = subprocess.check_output([*args, endpoint], text=True)
    except subprocess.CalledProcessError as error:
        if include_status:
            status = re.match(r"HTTP/\S+ (\d{3})\b", error.output or "")
            if status:
                raise GitHubHTTPError(error, int(status[1])) from error
        raise
    if include_status:
        _, separator, text = text.partition("\n\n")
        if not separator:
            raise ValueError(f"Missing HTTP response headers for {endpoint}")
    return json.loads(text) if text.strip() else None


def main_pull_requests(commit: str) -> dict[int, str]:
    """The merged pull requests into main that contain `commit`, by number, with their titles."""
    return {
        pr["number"]: " ".join(pr["title"].splitlines())
        for page in github(f"commits/{commit}/pulls?per_page=100", paginate=True)
        for pr in page
        if pr["merged_at"] and pr["base"]["ref"] == "main"
    }


def merged_pr_notes(previous: str | None, head: str, shipped: Collection[int]) -> str:
    """The pull requests merged into main after `previous` up to `head`, as a `## Changes` list.

    Pull requests in `shipped` were already released and are left out.
    """
    if previous is None:
        pages = github(f"commits?sha={head}&per_page=100", paginate=True)
        commits = [commit for page in pages for commit in page]
    else:
        pages = github(f"compare/{previous}...{head}?per_page=100", paginate=True)
        # `previous` is a commit on main (notes_start), so head is ahead of it or the same.
        if pages[0]["status"] not in {"ahead", "identical"}:
            raise ValueError(f"{previous} is not an ancestor of {head}")
        commits = [commit for page in pages for commit in page["commits"]]
    prs = {
        number: title
        for commit in commits
        for number, title in main_pull_requests(commit["sha"]).items()
        if number not in shipped
    }
    if not prs:
        return "No pull requests merged since the previous build.\n"
    return "## Changes\n\n" + "".join(
        f"- {title} (#{number})\n" for number, title in sorted(prs.items())
    )


def previous_stable(releases: list[dict[str, Any]], version: str) -> str | None:
    """The newest Stable release older than `version`, as `X.Y.Z`, or None before the first."""
    order = version_order(f"v{version}")
    stable = [
        r["tag_name"]
        for r in releases
        if not r["draft"]
        and r["published_at"]
        and not r["prerelease"]
        and re.fullmatch(rf"v{STABLE_VERSION}", r["tag_name"])
        and version_order(r["tag_name"]) < order
    ]
    newest = max(stable, key=version_order, default=None)
    return newest[1:] if newest else None


def stable_on_main(stable: str, head: str) -> tuple[str, set[int]]:
    """Where the Stable release commit `stable` left main, and the pull requests picked onto it.

    A Stable release is tagged on its `release/X.Y` branch, which starts at the release
    preparation merge on main (rule 32); a patch release adds fixes from main, each picked with
    `git cherry-pick -x`, whose `(cherry picked from commit <sha>)` line names the commit on main
    and survives the squash merge into the branch. The merge base with `head` is that start.
    """
    pages = github(f"compare/{head}...{stable}?per_page=100", paginate=True)
    start: str = pages[0]["merge_base_commit"]["sha"]
    sources = {
        source
        for page in pages
        for commit in page["commits"]
        for source in re.findall(
            r"^\(cherry picked from commit ([0-9a-f]{7,40})\)$", commit["commit"]["message"], re.M
        )
    }
    return start, {number for source in sources for number in main_pull_requests(source)}


def notes_start(preview: str | None, stable: str | None, head: str) -> tuple[str | None, set[int]]:
    """Where a Preview build's pull request list starts, and the pull requests already released.

    The list starts after whichever is newer on main: the last Preview build `preview` or the
    point where the previous Stable release `stable` left main. Either may be None.
    """
    if stable is None:
        return preview, set()
    start, picked = stable_on_main(stable, head)
    if preview is None or preview == start:
        return start, picked
    status = github(f"compare/{preview}...{start}")["status"]
    if status == "ahead":
        return start, picked
    if status in {"behind", "identical"}:
        return preview, picked
    raise ValueError(f"The last Preview build {preview} and main at {start} have diverged")


def changelog_notes(changelog: str, start: str | None, previous: str | None) -> str:
    """Every change log entry since the previous Stable release, as a `## Change log` section.

    The entries run from the `## [start]` section (a Stable release) or from the top of the
    file (a Preview build of `main`, whose newest entries are under `## [Unreleased]`) down to
    the first version that is not newer than `previous`; without a previous Stable release, to
    the end. Each version keeps its own heading; versions without entries are left out.
    """
    lines = changelog.splitlines()
    starts = [index for index, line in enumerate(lines) if line.startswith("## [")]
    if start:
        first = next((i for i in starts if lines[i].startswith(f"## [{start}]")), None)
        if first is None:
            raise ValueError(f"CHANGELOG.md has no [{start}] section")
    else:
        first = starts[0] if starts else len(lines)

    def released(index: int) -> bool:
        match = re.match(rf"## \[({STABLE_VERSION})\]", lines[index])
        return bool(
            previous and match and version_order(f"v{match[1]}") <= version_order(f"v{previous}")
        )

    stop = next((index for index in starts if index >= first and released(index)), len(lines))
    parts: list[str] = []
    for index in [index for index in starts if first <= index < stop]:
        end = next((later for later in starts if later > index), len(lines))
        body = "\n".join(lines[index + 1 : end]).strip()
        if body:
            heading = lines[index].removeprefix("## [").replace("]", "", 1)
            demoted = "\n".join(
                f"#{line}" if line.startswith("#") else line for line in body.splitlines()
            )
            parts.append(f"### {heading}\n\n{demoted}\n\n")
    return "## Change log\n\n" + "".join(parts) if parts else ""


def stable_notes(tag: str) -> None:
    """Writes a Stable release's notes: the change log since the previous Stable release."""
    if not re.fullmatch(rf"v{STABLE_VERSION}", tag):
        raise ValueError(f"Invalid Stable tag: {tag}")
    pages = github("releases?per_page=100", paginate=True)
    releases = [release for page in pages for release in page]
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    notes = changelog_notes(changelog, tag[1:], previous_stable(releases, tag[1:]))
    Path("release-notes.md").write_text(notes, encoding="utf-8")


def output(**values: str) -> None:
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as handle:
        for name, value in values.items():
            handle.write(f"{name}={value}\n")


def summary(line: str) -> None:
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def candidate_under_test(releases: list[dict[str, Any]], published: list[str]) -> str | None:
    """The Stable candidate that Preview players receive while it is tested, if any.

    It is the newest `vX.Y.Z` release, still a pre-release, with its `release/X.Y` branch
    (a pre-release from before release branches is never under test), and newer than every
    published Preview build, which would otherwise keep Preview players from receiving it.
    """
    stable = [r for r in releases if re.fullmatch(rf"v{STABLE_VERSION}", r["tag_name"])]
    newest = max(stable, key=lambda r: version_order(r["tag_name"]), default=None)
    if newest is None or not newest["prerelease"]:
        return None
    tag = newest["tag_name"]
    if published and version_order(published[0]) > version_order(tag):
        return None
    branch = "refs/heads/release/" + ".".join(tag[1:].split(".")[:2])
    refs = github(f"git/matching-refs/{branch.removeprefix('refs/')}")
    return tag if any(ref["ref"] == branch for ref in refs) else None


def tag_commits() -> dict[str, str]:
    pages = github("tags?per_page=100", paginate=True)
    return {tag["name"]: tag["commit"]["sha"] for page in pages for tag in page}


def published_releases() -> tuple[list[dict[str, Any]], list[str]]:
    """Every published release, and the Preview tags among them, newest first."""
    pages = github("releases?per_page=100", paginate=True)
    releases = [
        release
        for page in pages
        for release in page
        if not release["draft"] and release["published_at"]
    ]
    published = sorted(
        (release["tag_name"] for release in releases if PREVIEW_TAG.fullmatch(release["tag_name"])),
        key=version_order,
        reverse=True,
    )
    return releases, published


def preview_base(version: str, tags: Collection[str], releases: list[dict[str, Any]]) -> str | None:
    """The Stable version that Preview builds of `main` are numbered after, or None to wait.

    It is `main`'s version until that has a tag. After a Stable release, `main` keeps the
    released version until a pull request moves it; meanwhile Preview builds take the next minor
    version after the newest Stable release, so they stay newer than it. A tag that no Stable
    release covers is a release in progress, and Preview builds wait for it.
    """
    if f"v{version}" not in tags:
        return version
    stable = [
        release["tag_name"]
        for release in releases
        if not release["prerelease"] and re.fullmatch(rf"v{STABLE_VERSION}", release["tag_name"])
    ]
    newest = max(stable, key=version_order, default=None)
    if newest is None or version_order(newest) < version_order(f"v{version}"):
        return None
    major, minor, _ = newest[1:].split(".")
    base = f"{major}.{int(minor) + 1}.0"
    return None if f"v{base}" in tags else base


@dataclass
class Tracked:
    """A workflow run that a Preview build waits for, and how many attempts of it failed."""

    name: str
    workflow: str
    run: dict[str, Any] | None = None
    failures: int = 0
    # The run attempt whose result counts next; earlier attempts were already counted.
    awaited: int = 1
    passed: bool = False
    # The run cannot be re-run, so a new one is started instead.
    replace: bool = False

    @property
    def settled(self) -> bool:
        return self.passed or self.failures >= ATTEMPTS

    @property
    def link(self) -> str:
        return str(self.run["html_url"]) if self.run else "no run"


def wait() -> None:
    time.sleep(POLL_SECONDS)


def rerun(run: dict[str, Any]) -> None:
    try:
        github(f"actions/runs/{run['id']}/rerun-failed-jobs", method="POST")
    except subprocess.CalledProcessError:
        # The CI follow-up re-runs jobs that no runner picked up, and may have been first.
        if github(f"actions/runs/{run['id']}")["run_attempt"] == run["run_attempt"]:
            raise


def advance(job: Tracked, run: dict[str, Any]) -> None:
    """Counts the awaited attempt of `run` once it has finished, and re-runs it if it failed."""
    job.run = run
    if run["status"] != "completed" or run["run_attempt"] < job.awaited:
        return
    if run["conclusion"] == "success":
        job.passed = True
        return
    job.failures += 1
    if job.failures >= ATTEMPTS:
        return
    if run["event"] in RERUNNABLE and run["conclusion"] != "cancelled":
        rerun(run)
        job.awaited = run["run_attempt"] + 1
    else:
        job.replace = True


def latest_run(workflow: str, head: str, day: datetime) -> tuple[dict[str, Any] | None, int]:
    """The run of `head` on main created on `day` (UTC) or later to wait for, and its failures.

    The run is a passing one, else the newest. The failures are every failed attempt of that
    day's runs of `head` before the run's current attempt, so a later gate continues the count
    instead of starting another three attempts.
    """
    created = quote(f">={day:%Y-%m-%d}")
    pages = github(
        f"actions/workflows/{workflow}/runs?branch=main&head_sha={head}"
        f"&created={created}&per_page=100",
        paginate=True,
    )
    runs: list[dict[str, Any]] = [
        run
        for page in pages
        for run in page["workflow_runs"]
        if run["event"] == "push" or run["event"] in RERUNNABLE
    ]
    chosen = next(
        (run for run in runs if run["conclusion"] == "success"), runs[0] if runs else None
    )
    if chosen is None:
        return None, 0
    earlier = sum(
        run["run_attempt"]
        for run in runs
        if run is not chosen and run["status"] == "completed" and run["conclusion"] != "success"
    )
    # Each earlier attempt of the chosen run was re-run because it failed.
    return chosen, earlier + chosen["run_attempt"] - 1


def dispatch(workflow: str) -> dict[str, Any]:
    """Starts `workflow` once on main's current head and waits for its run to be visible."""
    started = github(
        f"actions/workflows/{workflow}/dispatches",
        method="POST",
        fields={"ref": "main", "return_run_details": True},
    )
    endpoint = f"actions/runs/{started['workflow_run_id']}"
    for _ in range(VISIBILITY_READS - 1):
        try:
            run: dict[str, Any] = github(endpoint)
            return run
        except GitHubHTTPError as error:
            if error.status != 404:
                raise
            time.sleep(VISIBILITY_SECONDS)
    run = github(endpoint)
    return run


def prerequisites(head: str, day: datetime) -> str | list[Tracked]:
    """Waits until `head` has a passing CI and Desktop run created on `day` or later.

    Each uses a run that passed, else the newest run, else starts one. A failed run has its
    failed jobs re-run, or is replaced by a new run, until ATTEMPTS attempts failed. Returns
    main's newer head if a started run tested it, otherwise every prerequisite once settled.
    """
    jobs = [Tracked(name, workflow) for workflow, name in PREREQUISITES]
    while True:
        for job in jobs:
            if job.settled:
                continue
            if job.run is None or job.replace:
                run, earlier = (None, 0) if job.replace else latest_run(job.workflow, head, day)
                if run is None:
                    run = dispatch(job.workflow)
                    job.replace = False
                    if run["head_sha"] != head:
                        return str(run["head_sha"])
                else:
                    job.failures = earlier
                job.awaited = run["run_attempt"]
            else:
                run = github(f"actions/runs/{job.run['id']}")
            advance(job, run)
        if all(job.settled for job in jobs):
            return jobs
        wait()


def report(title: str, body: str) -> None:
    """Comments on the open bug issue called `title`, or opens it."""
    repository = os.environ["GH_REPO"]
    issues = json.loads(
        subprocess.check_output(
            [
                *("gh", "issue", "list", "--repo", repository, "--state", "open", "--label"),
                *("bug", "--search", f'in:title "{title}"', "--json", "number,title"),
            ],
            text=True,
        )
    )
    number = next((issue["number"] for issue in issues if issue["title"] == title), None)
    if number is None:
        command = ["gh", "issue", "create", "--title", title, "--label", "bug"]
    else:
        command = ["gh", "issue", "comment", str(number)]
    subprocess.run([*command, "--repo", repository, "--body", body], check=True)


def main_version() -> str:
    version: str = json.loads((ROOT / SHELL / "tauri.conf.json").read_text(encoding="utf-8"))[
        "version"
    ]
    return version


def held(
    head: str,
    version: str,
    tags: dict[str, str],
    releases: list[dict[str, Any]],
    published: list[str],
    today: str,
) -> str | None:
    """Why main's `head`, carrying `version`, gets no Preview build `today` (UTC, YYYYMMDD)."""
    if published and tags[published[0]] == head:
        return "main has not changed since the last Preview build."
    # A tag counts too: an upload that failed after creating it is finished by its own re-run.
    if today_tags := [t for t in tags if (match := PREVIEW_TAG.fullmatch(t)) and match[2] == today]:
        return f"today already has a Preview build, {max(today_tags, key=version_order)}."
    if candidate := candidate_under_test(releases, published):
        return (
            f"{candidate} is a release candidate under test; "
            "publication resumes when it is promoted to Stable."
        )
    if preview_base(version, tags, releases) is None:
        return (
            f"v{version} is tagged but not released as Stable; "
            "publication resumes once it is, or once main moves to the next version."
        )
    return None


def gate(head: str) -> None:
    """Decides whether main's `head` gets a Preview build, once its CI and Desktop runs pass.

    Writes `sha` and `ready=true` for the plan, or a summary line saying why it skips. However
    late the run started, it waits as long as the runs' attempts take, up to the gate job's
    timeout. A UTC day gets at most one Preview build, however many runs start.
    """
    now = datetime.now(UTC)
    tags = tag_commits()
    releases, published = published_releases()
    if reason := held(head, main_version(), tags, releases, published, f"{now:%Y%m%d}"):
        summary(f"Preview skipped: {reason}")
        return
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    for _ in range(MOVES):
        jobs = prerequisites(head, day)
        if isinstance(jobs, str):
            summary(f"main moved from {head} to {jobs} while a run was started; gating {jobs}.")
            head = jobs
            continue
        runs = ", ".join(f"{job.name} {job.link}" for job in jobs)
        if failed := " and ".join(job.name for job in jobs if not job.passed):
            summary(f"Preview skipped: {failed} failed {ATTEMPTS} attempts on {head} ({runs}).")
            report(
                PREREQUISITE_ISSUE,
                f"No Preview build tonight: {failed} failed {ATTEMPTS} attempts on `{head}`, "
                f"counting re-runs of failed jobs. Runs: {runs}",
            )
            return
        summary(f"CI and Desktop passed on {head}: {runs}.")
        output(sha=head, ready="true")
        return
    summary(f"Preview skipped: main moved {MOVES} times while CI or Desktop runs were started.")


def later_preview(run: dict[str, Any]) -> str | None:
    """A non-cancelled publishing Preview run created after `run` on its UTC day, if any."""
    day = run["created_at"][:10]
    pages = github(
        f"actions/workflows/release.yml/runs?branch=main&created={day}&per_page=100",
        paginate=True,
    )
    return next(
        (
            str(other["html_url"])
            for page in pages
            for other in page["workflow_runs"]
            if other["display_title"] == PREVIEW_RUN
            and other["event"] in {"schedule", "workflow_dispatch"}
            and other["head_branch"] == "main"
            and other["conclusion"] != "cancelled"
            and other["created_at"][:10] == day
            and other["created_at"] > run["created_at"]
        ),
        None,
    )


def failed_jobs(run: dict[str, Any], attempt: int) -> dict[str, dict[str, Any]]:
    """The jobs that did not pass in `attempt` of `run`, by name."""
    pages = github(f"actions/runs/{run['id']}/attempts/{attempt}/jobs?per_page=100", paginate=True)
    return {
        job["name"]: job
        for page in pages
        for job in page["jobs"]
        if job["conclusion"] in {"failure", "cancelled", "timed_out"}
    }


def began_publishing(failed: dict[str, dict[str, Any]]) -> bool:
    """Whether a failed upload job reached its upload step; before it, nothing was published."""
    upload = failed.get(UPLOAD_JOB)
    return upload is not None and any(
        step["name"] == UPLOAD_STEP and step["conclusion"] not in {None, "skipped"}
        for step in upload["steps"]
    )


def retry(run_id: str) -> None:
    """Re-runs a failed Preview run's failed jobs until it passes or had ATTEMPTS.

    While attempts remain, it leaves the night to a later Preview run, scheduled or
    dispatched, since both would publish the same tag, unless an attempt of this run reached
    its upload step: it may have created the run's tag and release, and only the run's own
    re-run finishes them. A failed gate is reported at once instead of re-run.
    """
    run = github(f"actions/runs/{run_id}")
    # Earlier attempts of the run were re-run because they failed.
    job = Tracked(
        "Release", "release.yml", failures=run["run_attempt"] - 1, awaited=run["run_attempt"]
    )
    publishing = False
    checked = 0  # the attempts whose jobs were read
    while True:
        completed = run["status"] == "completed" and run["run_attempt"] >= job.awaited
        if completed and run["conclusion"] != "success":
            # A later attempt that failed before the upload step leaves what an earlier one
            # published, so every attempt counts.
            for attempt in range(checked + 1, run["run_attempt"]):
                publishing = publishing or began_publishing(failed_jobs(run, attempt))
            failed = failed_jobs(run, run["run_attempt"])
            publishing = publishing or began_publishing(failed)
            checked = run["run_attempt"]
            if GATE_JOB in failed:
                summary(f"Release run {run['html_url']} is not re-run: its gate failed.")
                report(
                    RELEASE_ISSUE,
                    "The nightly Release run's gate failed, so this run published no Preview "
                    "build; a scheduled Release run tries again later that day if it had not "
                    f"started yet: {run['html_url']}",
                )
                return
            if run["run_attempt"] < ATTEMPTS and not publishing and (later := later_preview(run)):
                summary(f"Release run {run['html_url']} is not re-run: {later} takes over.")
                return
        advance(job, run)
        if job.settled or job.replace:
            break
        wait()
        run = github(f"actions/runs/{run_id}")
    if job.passed:
        summary(f"Release run {job.link} passed on attempt {run['run_attempt']}.")
    elif job.replace:
        summary(f"Release run {job.link} was cancelled; it is not retried.")
    else:
        summary(f"Release run {job.link} failed {ATTEMPTS} attempts.")
        if publishing:
            outcome = (
                "while publishing: its Preview release may exist, but the rolling `preview` "
                "feed may not point to it"
            )
        else:
            outcome = "so no Preview build was published"
        report(
            RELEASE_ISSUE,
            f"The nightly Release run failed {ATTEMPTS} attempts, counting re-runs of its "
            f"failed jobs, {outcome}: {job.link}",
        )


def plan(mode: str, head: str) -> None:
    """Plans a Preview build of `head`: its tag, release notes and the Preview builds to prune.

    A `preview` plan runs after the gate, which decided that `head` gets a Preview build.
    """
    now = datetime.now(UTC)
    tags = tag_commits()
    releases, published = published_releases()
    version = main_version()
    # The gate's checks again: a candidate can be published while the gate waits.
    if mode == "preview" and (
        reason := held(head, version, tags, releases, published, f"{now:%Y%m%d}")
    ):
        summary(f"Preview skipped: {reason}")
        return
    # A dry run publishes nothing, so it still proves the build of a release in progress.
    base = preview_base(version, tags, releases) or version
    if base != version:
        summary(
            f"main still carries the released version {version}, so this build is numbered "
            f"after {base}; the next release pull request moves main's version files."
        )
    tag = next_tag(base, list(tags), now)
    if mode == "preview":
        last_stable = previous_stable(releases, base)
        changelog = changelog_notes(
            (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), None, last_stable
        )
        start, shipped = notes_start(
            tags[published[0]] if published else None,
            tags[f"v{last_stable}"] if last_stable else None,
            head,
        )
        Path("release-notes.md").write_text(
            changelog + merged_pr_notes(start, head, shipped), encoding="utf-8"
        )
    output(tag=tag, ready="true", prune=json.dumps(published[9:] if mode == "preview" else []))
    action = "Preview publication" if mode == "preview" else "Preview dry run"
    summary(f"Planned {action}: {tag} at {head}.")


if __name__ == "__main__":
    if sys.argv[1] == "stamp":
        stamp(ROOT, sys.argv[2])
    elif sys.argv[1] == "gate":
        gate(sys.argv[2])
    elif sys.argv[1] == "plan" and sys.argv[2] in {"preview", "preview-dry-run"}:
        plan(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == "notes":
        stable_notes(sys.argv[2])
    elif sys.argv[1] == "retry":
        retry(sys.argv[2])
    else:
        raise ValueError(
            "Usage: preview.py stamp TAG | gate SHA | plan MODE SHA | notes TAG | retry RUN_ID"
        )
