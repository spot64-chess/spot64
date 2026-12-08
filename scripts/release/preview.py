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

from change_notes import range_notes

ROOT = Path(__file__).resolve().parents[2]
SHELL = Path("apps/spot64-desktop/src-tauri")
STABLE_VERSION = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
PREVIEW_TAG = re.compile(rf"v({STABLE_VERSION})-preview\.([0-9]{{8}})\.([1-9][0-9]?)")
# Existing Preview installations already carry 0.3.0-preview.*. Do not number
# them below that train or above its candidate before 0.3.0 becomes Stable.
PATCH_PREVIEW_FROM = "v0.3.0"
PREVIEW_RESERVATION = re.compile(r"^<!-- spot64-preview: (\d{8}) (\d+) -->$", re.M)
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
    if re.fullmatch(rf"v{STABLE_VERSION}", tag):
        return tag[1:]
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


def next_patch_tag(base: str, tags: Collection[str]) -> str:
    """Reserve the next number above every used patch in the Stable series."""
    major, minor, patch, *_ = version_order(f"v{base}")
    series = (major, minor)
    used = [
        order[2]
        for tag in tags
        if re.fullmatch(rf"v{STABLE_VERSION}", tag) and (order := version_order(tag))[:2] == series
    ]
    return f"v{major}.{minor}.{max([patch, *used]) + 1}"


def version_order(tag: str) -> tuple[int, ...]:
    if PREVIEW_TAG.fullmatch(tag):
        base, day, sequence = preview_parts(tag)
        return (*map(int, base.split(".")), 0, int(day), sequence)
    if not re.fullmatch(rf"v{STABLE_VERSION}", tag):
        raise ValueError(f"Invalid release tag: {tag}")
    return (*map(int, tag[1:].split(".")), 1)


def stamp(root: Path, tag: str) -> None:
    base = preview_parts(tag)[0] if PREVIEW_TAG.fullmatch(tag) else python_version(tag)
    config_path = root / SHELL / "tauri.conf.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    source = config["version"]
    # Stamp only the build checkout; the release preparation owns source versions.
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


def automatic_preview(release: dict[str, Any]) -> bool:
    return bool(PREVIEW_TAG.fullmatch(release["tag_name"]) or release.get("preview_day"))


def is_published(release: dict[str, Any]) -> bool:
    return not release["draft"] and bool(release["published_at"])


def promoted_stable(release: dict[str, Any]) -> bool:
    return (
        is_published(release)
        and not release["prerelease"]
        and not automatic_preview(release)
        and bool(re.fullmatch(rf"v{STABLE_VERSION}", release["tag_name"]))
    )


def latest_stable(releases: list[dict[str, Any]]) -> str | None:
    return max(
        (r["tag_name"] for r in releases if promoted_stable(r)),
        key=version_order,
        default=None,
    )


def patch_previews(releases: list[dict[str, Any]]) -> bool:
    newest = latest_stable(releases)
    return newest is not None and version_order(newest) >= version_order(PATCH_PREVIEW_FROM)


def previous_stable(releases: list[dict[str, Any]], version: str) -> str | None:
    """The newest Stable release older than `version`, as `X.Y.Z`, or None before the first."""
    order = version_order(f"v{version}")
    stable = [
        r["tag_name"]
        for r in releases
        if promoted_stable(r) and version_order(r["tag_name"]) < order
    ]
    newest = max(stable, key=version_order, default=None)
    return newest[1:] if newest else None


def write_notes(previous: str | None, head: str) -> None:
    notes = range_notes(ROOT, previous, head)
    Path("release-notes.md").write_text(
        "## Change log\n\n" + (notes or "No change log entries since the previous build.\n"),
        encoding="utf-8",
    )


def stable_notes(tag: str, head: str) -> None:
    """Write exactly the changes since the preceding promoted Stable release."""
    if not re.fullmatch(rf"v{STABLE_VERSION}", tag):
        raise ValueError(f"Invalid Stable tag: {tag}")
    if version_order(tag) >= version_order(PATCH_PREVIEW_FROM):
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        if re.search(r"^## \[Unreleased\]", changelog, re.M):
            raise ValueError("Stable preparation must replace the legacy Unreleased section")
        if not re.search(rf"^## \[{re.escape(tag[1:])}\](?: |$)", changelog, re.M):
            raise ValueError(f"Stable preparation must add the change log section for {tag}")
    tags, reservations = tag_inventory()
    releases, _ = published_releases(reservations)
    previous = previous_stable(releases, tag[1:])
    write_notes(tags[f"v{previous}"] if previous else None, head)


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
    stable = [
        r
        for r in releases
        if is_published(r)
        and re.fullmatch(rf"v{STABLE_VERSION}", r["tag_name"])
        and not automatic_preview(r)
    ]
    newest = max(stable, key=lambda r: version_order(r["tag_name"]), default=None)
    if newest is None or not newest["prerelease"]:
        return None
    tag = newest["tag_name"]
    if published and version_order(published[0]) > version_order(tag):
        return None
    branch = "refs/heads/release/" + ".".join(tag[1:].split(".")[:2])
    refs = github(f"git/matching-refs/{branch.removeprefix('refs/')}")
    return tag if any(ref["ref"] == branch for ref in refs) else None


def tag_inventory() -> tuple[dict[str, str], dict[str, str]]:
    """Fetch peeled commit IDs and immutable Preview reservations in one paginated query."""
    owner, name = os.environ["GH_REPO"].split("/", 1)
    query = """
        query($owner: String!, $name: String!, $endCursor: String) {
          repository(owner: $owner, name: $name) {
            refs(refPrefix: "refs/tags/", first: 100, after: $endCursor) {
              nodes { name target {
                __typename oid ... on Tag { message target { __typename oid } }
              } }
              pageInfo { hasNextPage endCursor }
            }
          }
        }
    """
    pages = json.loads(
        subprocess.check_output(
            [
                "gh",
                "api",
                "graphql",
                "--paginate",
                "--slurp",
                "-f",
                f"owner={owner}",
                "-f",
                f"name={name}",
                "-f",
                f"query={query}",
            ],
            text=True,
        )
    )
    tags: dict[str, str] = {}
    reservations: dict[str, str] = {}
    for page in pages:
        for ref in page["data"]["repository"]["refs"]["nodes"]:
            tag = ref["name"]
            target = ref["target"]
            if target["__typename"] == "Tag":
                if re.fullmatch(rf"v{STABLE_VERSION}", tag):
                    marker = PREVIEW_RESERVATION.fullmatch(target["message"].strip())
                    if marker:
                        reservations[tag] = marker[1]
                target = target["target"]
            if target["__typename"] != "Commit":
                if re.fullmatch(rf"v{STABLE_VERSION}", tag) or PREVIEW_TAG.fullmatch(tag):
                    raise ValueError(f"Release tag {tag} must point to a commit")
                continue
            tags[tag] = target["oid"]
    return tags, reservations


def published_releases(reservations: dict[str, str]) -> tuple[list[dict[str, Any]], list[str]]:
    """Every visible release, classified by immutable tag identity, not its description."""
    pages = github("releases?per_page=100", paginate=True)
    releases = [
        {**release, "preview_day": reservations.get(release["tag_name"])}
        for page in pages
        for release in page
    ]
    published = sorted(
        (r["tag_name"] for r in releases if is_published(r) and automatic_preview(r)),
        key=version_order,
        reverse=True,
    )
    return releases, published


def previous_build(releases: list[dict[str, Any]]) -> str | None:
    """The latest published build by version, including the promoted Stable/candidate."""
    return max(
        (
            r["tag_name"]
            for r in releases
            if is_published(r)
            and (automatic_preview(r) or re.fullmatch(rf"v{STABLE_VERSION}", r["tag_name"]))
        ),
        key=version_order,
        default=None,
    )


def reserved_versions(tags: Collection[str], releases: list[dict[str, Any]]) -> set[str]:
    return set(tags) | {r["tag_name"] for r in releases}


def preview_base(version: str, tags: Collection[str], releases: list[dict[str, Any]]) -> str | None:
    """The Stable series anchor, or None while an owner prepares the next release.

    Before cutover, keep the legacy numbering based on main or the next minor
    after a promoted Stable. Afterwards, main must not outrun the Stable series.
    """
    newest = latest_stable(releases)
    if patch_previews(releases):
        assert newest is not None
        # An owner has begun the next Stable release; wait instead of outrunning
        # its candidate. A Stable patch ahead of main still anchors this series.
        return newest[1:] if version_order(f"v{version}") <= version_order(newest) else None
    if f"v{version}" not in tags:
        return version
    # Before the cutover, retain the existing legacy train.
    if newest is None or version_order(newest) < version_order(f"v{version}"):
        return None
    major, minor, _ = newest[1:].split(".")
    base = f"{major}.{int(minor) + 1}.0"
    return None if f"v{base}" in tags else base


def preview_reservations(
    tags: Collection[str], releases: list[dict[str, Any]], reservations: dict[str, str]
) -> tuple[dict[str, str], list[str]]:
    """Map automatic tags to UTC days and find owner tags awaiting publication."""
    known = {r["tag_name"]: r for r in releases}
    days = dict(reservations)
    pending: list[str] = []
    patch = patch_previews(releases)
    for tag in tags:
        if legacy := PREVIEW_TAG.fullmatch(tag):
            days[tag] = legacy[2]
            continue
        if not patch or not re.fullmatch(rf"v{STABLE_VERSION}", tag) or tag in reservations:
            continue
        if tag not in known or not is_published(known[tag]):
            pending.append(tag)
    return days, pending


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
    reservations: dict[str, str],
    today: str,
) -> str | None:
    """Why main's `head`, carrying `version`, gets no Preview build `today` (UTC, YYYYMMDD)."""
    previous = previous_build(releases)
    if previous and tags.get(previous) == head:
        return "main has not changed since the last published build."
    days, pending = preview_reservations(tags, releases, reservations)
    # An incomplete publication owns its UTC day too.
    if today_tags := [tag for tag, day in days.items() if day == today]:
        return f"today already has a Preview build, {max(today_tags, key=version_order)}."
    if previous and any(version_order(tag) > version_order(previous) for tag in pending):
        return "An owner release tag awaits publication; Preview waits for its Stable promotion."
    if candidate := candidate_under_test(releases, published):
        return (
            f"{candidate} is a release candidate under test; "
            "publication resumes when it is promoted to Stable."
        )
    if preview_base(version, tags, releases) is None:
        return (
            f"main's v{version} is awaiting Stable publication; "
            "publication resumes after that release is promoted."
        )
    return None


def gate(head: str) -> None:
    """Decides whether main's `head` gets a Preview build, once its CI and Desktop runs pass.

    Writes `sha` and `ready=true` for the plan, or a summary line saying why it skips. However
    late the run started, it waits as long as the runs' attempts take, up to the gate job's
    timeout. A UTC day gets at most one Preview build, however many runs start.
    """
    now = datetime.now(UTC)
    tags, reservations = tag_inventory()
    releases, published = published_releases(reservations)
    if reason := held(
        head, main_version(), tags, releases, published, reservations, f"{now:%Y%m%d}"
    ):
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
        output(sha=head, ready="true", day=f"{now:%Y%m%d}")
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


def plan(mode: str, head: str, day: str | None = None) -> None:
    """Plans a Preview build of `head`: its tag, release notes and the Preview builds to prune.

    A `preview` plan runs after the gate, which decided that `head` gets a Preview build.
    """
    now = datetime.strptime(day, "%Y%m%d").replace(tzinfo=UTC) if day else datetime.now(UTC)
    tags, reservations = tag_inventory()
    releases, published = published_releases(reservations)
    version = main_version()
    # The gate's checks again: a candidate can be published while the gate waits.
    if mode == "preview" and (
        reason := held(head, version, tags, releases, published, reservations, f"{now:%Y%m%d}")
    ):
        summary(f"Preview skipped: {reason}")
        return
    # A dry run publishes nothing, so it still proves the build of a release in progress.
    base = preview_base(version, tags, releases) or version
    patch = patch_previews(releases)
    if patch:
        tag = next_patch_tag(base, reserved_versions(tags, releases))
    else:
        tag = next_tag(base, list(tags), now)
    if base != version:
        summary(f"main carries {version}, so this build is numbered after {base}.")
    if mode == "preview":
        previous = previous_build(releases)
        write_notes(tags[previous] if previous else None, head)
        if patch:
            with Path("release-notes.md").open("a", encoding="utf-8") as notes:
                notes.write(
                    f"\n<!-- spot64-preview: {now:%Y%m%d} {os.environ['GITHUB_RUN_ID']} -->\n"
                )
    # Patch tags and their release notes remain immutable forever. Keep only the
    # latest ten builds' downloads; legacy releases can still be pruned entirely.
    rows = {r["tag_name"]: r for r in releases}
    prune = (
        [old for old in published[9:] if PREVIEW_TAG.fullmatch(old) or rows[old].get("assets")]
        if mode == "preview"
        else []
    )
    output(tag=tag, ready="true", day=f"{now:%Y%m%d}", prune=json.dumps(prune))
    action = "Preview publication" if mode == "preview" else "Preview dry run"
    summary(f"Planned {action}: {tag} at {head}.")


if __name__ == "__main__":
    if sys.argv[1] == "stamp":
        stamp(ROOT, sys.argv[2])
    elif sys.argv[1] == "gate":
        gate(sys.argv[2])
    elif sys.argv[1] == "plan" and sys.argv[2] in {"preview", "preview-dry-run"}:
        plan(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 and sys.argv[4] else None)
    elif sys.argv[1] == "notes":
        stable_notes(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == "retry":
        retry(sys.argv[2])
    else:
        raise ValueError(
            "Usage: preview.py stamp TAG | gate SHA | plan MODE SHA [DAY] | "
            "notes TAG SHA | retry RUN_ID"
        )
