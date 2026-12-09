#!/usr/bin/env python3
"""Read-only CI reliability report for recent Spot64 main and PR workflow runs."""

from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlencode

REPO = "repos/spot64-chess/spot64"
WORKFLOWS = ("ci.yml", "desktop.yml")
SUPERSESSION = re.compile(r"Canceling since a higher priority waiting request for .+ exists")
INFRA_FAILURE = re.compile(
    r"The job was (?:not started because of|cancell?ed due to) an infrastructure failure\b",
    re.IGNORECASE,
)
UNACQUIRED = "was not acquired by Runner"
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
LOG_TIMESTAMP = re.compile(r"^\d{4}-\d\d-\d\dT\S+Z\s+")
PYTEST_FAILURE = re.compile(r"^FAILED (\S+::.+?)(?: - .*|$)")
PYTEST_DURATION = re.compile(r"^(\d+(?:\.\d+)?)s (setup|call|teardown)\s+(\S+::.+)$")
VITEST_DURATION = re.compile(r"^[✓✔]\s+(\S+\.(?:test|spec)\.[jt]sx?)\s+\(.*\)\s+(\d+(?:\.\d+)?)ms$")
VITEST_FAILURE = re.compile(r"^FAIL\s+(\S+\.(?:test|spec)\.[jt]sx?)\s+>\s+(.+)$")
TEST_PREFIXES = (
    "Run Python tests",
    "Build, lint, unit tests",
    "UI layout checks",
    "UI access checks",
    "Verify token boundary",
    "Prove tokened",
    "Install artifacts and verify",
    "Prove signed",
    "Cargo format, Clippy and tests",
)
SETUP_PREFIXES = (
    "Set up job",
    "Run actions/checkout@",
    "Run actions/setup-",
    "Run astral-sh/setup-uv@",
    "Run pnpm/action-setup@",
    "Run dtolnay/rust-toolchain@",
    "Run Swatinem/rust-cache@",
    "Run msys2/setup-msys2@",
    "Sync Python dependencies",
    "Install pinned Stockfish",
    "Install frontend dependencies",
    "Install Playwright",
    "Install Linux",
    "Install source server",
    "Install locked dependencies",
    "Set reproducible build environment",
    "Expose UCRT64 tools",
)
Record = dict[str, Any]


def duration(start: object, end: object) -> float | None:
    if not isinstance(start, str) or not isinstance(end, str):
        return None
    try:
        before, after = datetime.fromisoformat(start), datetime.fromisoformat(end)
    except ValueError:
        return None
    if before.tzinfo is None or after.tzinfo is None or after < before:
        return None
    return (after - before).total_seconds()


def annotation_causes(annotations: list[Record] | None) -> set[str]:
    evidence = set()
    for annotation in annotations or []:
        if annotation.get("annotation_level") != "failure":
            continue
        message = str(annotation.get("message") or "").strip()
        if SUPERSESSION.fullmatch(message):
            evidence.add("supersession")
        elif INFRA_FAILURE.match(message) or UNACQUIRED in message:
            evidence.add("infrastructure")
    return evidence


def cancellation_cause(annotations: list[Record] | None) -> str:
    evidence = annotation_causes(annotations)
    return evidence.pop() if len(evidence) == 1 else "unknown"


@dataclass
class TestLog:
    failures: set[str] = field(default_factory=set)
    durations: dict[str, float] = field(default_factory=dict)


def parse_log(log: str) -> TestLog:
    result = TestLog()
    for raw in log.splitlines():
        line = LOG_TIMESTAMP.sub("", ANSI.sub("", raw)).strip()
        if match := PYTEST_FAILURE.fullmatch(line):
            result.failures.add(match[1])
        elif match := VITEST_FAILURE.fullmatch(line):
            result.failures.add(f"{match[1]} > {match[2]}")
        elif match := PYTEST_DURATION.fullmatch(line):
            # pytest reports phases separately; retain phase identity, not a partial sum.
            label = f"pytest {match[2]}: {match[3]}"
            result.durations[label] = max(result.durations.get(label, 0), float(match[1]))
        elif match := VITEST_DURATION.fullmatch(line):
            label = f"vitest file: {match[1]}"
            result.durations[label] = max(result.durations.get(label, 0), float(match[2]) / 1000)
    return result


@dataclass
class Job:
    row: Record
    annotations: list[Record] | None = None
    log: TestLog | None = None

    @property
    def name(self) -> str:
        return str(self.row["name"])

    @property
    def outcome(self) -> str:
        return str(self.row.get("conclusion") or "incomplete")

    @property
    def steps(self) -> list[Record]:
        return cast(list[Record], self.row.get("steps") or [])

    @property
    def test_steps(self) -> list[Record]:
        return [step for step in self.steps if str(step["name"]).startswith(TEST_PREFIXES)]

    @property
    def unacquired(self) -> bool:
        return any(
            annotation.get("annotation_level") == "failure"
            and UNACQUIRED in str(annotation.get("message") or "")
            for annotation in self.annotations or []
        )

    @property
    def classification(self) -> str:
        cause = cancellation_cause(self.annotations)
        if self.outcome == "cancelled":
            return f"cancellation/{cause}"
        if self.outcome not in {"failure", "timed_out", "startup_failure"}:
            return self.outcome
        if cause == "infrastructure":
            return "infrastructure/runner unacquired" if self.unacquired else "infrastructure"
        if annotation_causes(self.annotations):
            return "failure/unknown"
        if self.name == "Gate":
            return "gate failure (derived)"
        if self.log and self.log.failures:
            return "source/test failure evidence"
        return "failure/unknown"


@dataclass
class Attempt:
    row: Record
    jobs: list[Job] | None
    areas: tuple[str, ...] | None = None

    @property
    def number(self) -> int:
        return int(self.row["run_attempt"])

    @property
    def run_id(self) -> int:
        return int(self.row["id"])

    @property
    def identity(self) -> tuple[str, str]:
        return str(self.row["name"]), str(self.row["head_sha"])

    @property
    def scope(self) -> str:
        return "PR" if self.row["event"] == "pull_request" else "main"

    @property
    def label(self) -> str:
        return f"{self.run_id}/{self.number}"

    @property
    def enqueued(self) -> str:
        return str(self.row.get("created_at" if self.number == 1 else "run_started_at") or "")

    @property
    def cancellation(self) -> str:
        jobs = [job for job in self.jobs or [] if job.outcome == "cancelled"]
        if not jobs or any(job.annotations is None for job in jobs):
            return "unknown"
        return cancellation_cause(
            [annotation for job in jobs for annotation in job.annotations or []]
        )


def selected_areas(jobs: list[Job] | None, run: Record) -> tuple[str, ...] | None:
    # Use the actually selected job roster, rather than today's mapping over old changes.
    if not jobs or not any(job.name == "Select areas" and job.outcome == "success" for job in jobs):
        return None
    # A cancelled or unfinished run can omit downstream jobs.
    if run.get("conclusion") not in {"success", "failure"} or any(
        job.outcome == "incomplete" for job in jobs
    ):
        return None
    if run["name"] == "CI" and not any(
        job.name == "Gate" and job.outcome in {"failure", "success"} for job in jobs
    ):
        return None
    return tuple(
        sorted(
            job.name
            for job in jobs
            if job.name not in {"Select areas", "Gate"} and job.outcome != "skipped"
        )
    )


class Reader:
    def __init__(self) -> None:
        self.missing: list[str] = []

    def text(self, endpoint: str, *, paginate: bool = False) -> str | None:
        args = ["gh", "api", "--method", "GET", "--allow-escape-sequences"]
        if paginate:
            args += ["--paginate", "--slurp"]
        try:
            return subprocess.run(
                [*args, endpoint],
                text=True,
                capture_output=True,
                check=True,
                timeout=60,
                errors="replace",
            ).stdout
        except (subprocess.SubprocessError, OSError):
            # Do not print remote response bodies or logs, even on error.
            self.missing.append(endpoint)
            return None

    def json(self, endpoint: str, *, paginate: bool = False) -> Any:
        text = self.text(endpoint, paginate=paginate)
        if text is None:
            return None
        try:
            return json.loads(text)
        except ValueError:
            self.missing.append(endpoint)
            return None

    def pages(self, endpoint: str, key: str | None = None) -> list[Record] | None:
        pages = self.json(endpoint, paginate=True)
        if pages is None:
            return None
        return [row for page in pages for row in (page[key] if key else page)]


def execution_key(job: Job) -> tuple[str, str, str, str] | None:
    started = job.row.get("started_at")
    completed = job.row.get("completed_at")
    runner = job.row.get("runner_name")
    if not all(isinstance(value, str) and value for value in (started, completed, runner)):
        return None
    return job.name, str(started), str(completed), str(runner)


def actual_jobs(
    jobs: list[Job] | None, attempt: Record, earlier: set[tuple[str, str, str, str]]
) -> tuple[list[Job] | None, int]:
    """Discard GitHub's carry-forward copies, which have fresh IDs and creation times."""
    if jobs is None:
        return None, 0
    current = []
    for job in jobs:
        key = execution_key(job)
        before_attempt = duration(job.row.get("completed_at"), attempt.get("run_started_at"))
        if attempt["run_attempt"] > 1 and (
            (key is not None and key in earlier)
            or (before_attempt is not None and before_attempt > 0)
        ):
            continue
        current.append(job)
    earlier.update(key for job in current if (key := execution_key(job)) is not None)
    return current, len(jobs) - len(current)


def collect(
    reader: Reader, cutoff: datetime, limit: int, log_limit: int
) -> tuple[list[Attempt], list[str]]:
    attempts: list[Attempt] = []
    coverage: list[str] = []
    carried = 0
    for workflow in WORKFLOWS:
        runs: dict[int, Record] = {}
        for scope, filters in (("PR", {"event": "pull_request"}), ("main", {"branch": "main"})):
            params = urlencode(
                {
                    **filters,
                    "created": f">={cutoff.isoformat(timespec='seconds')}",
                    "per_page": limit,
                }
            )
            result = reader.json(f"{REPO}/actions/workflows/{workflow}/runs?{params}")
            if result is None:
                coverage.append(f"{workflow} {scope}: unavailable")
                continue
            rows = result["workflow_runs"]
            coverage.append(
                f"{workflow} {scope}: {len(rows)}/{result['total_count']} matching runs"
            )
            for row in rows:
                if (row["event"] == "pull_request") == (scope == "PR"):
                    runs[row["id"]] = row
        for run in runs.values():
            base = f"{REPO}/actions/runs/{run['id']}/attempts"
            areas = None
            earlier: set[tuple[str, str, str, str]] = set()
            for number in range(1, int(run["run_attempt"]) + 1):
                row = run if number == run["run_attempt"] else reader.json(f"{base}/{number}")
                if row is None:
                    continue
                raw_jobs = reader.pages(f"{base}/{number}/jobs?per_page=100", "jobs")
                jobs = [Job(job) for job in raw_jobs] if raw_jobs is not None else None
                if number == 1:
                    areas = selected_areas(jobs, row)
                jobs, copies = actual_jobs(jobs, row, earlier)
                carried += copies
                for job in jobs or []:
                    if job.outcome in {"failure", "cancelled", "timed_out", "startup_failure"}:
                        job.annotations = reader.pages(
                            f"{REPO}/check-runs/{job.row['id']}/annotations?per_page=100"
                        )
                attempts.append(Attempt(row, jobs, areas))
    coverage.append(f"Carried-over job rows excluded from all execution metrics: {carried}")
    # Failures first for diagnosis; then comparable passing jobs before other test logs.
    test_jobs = [
        (attempt, job)
        for attempt in attempts
        for job in attempt.jobs or []
        if any(step.get("conclusion") in {"success", "failure"} for step in job.test_steps)
    ]
    failed_keys = {
        (attempt.identity, attempt.scope, attempt.areas, job.name)
        for attempt, job in test_jobs
        if job.outcome == "failure"
    }
    test_jobs.sort(
        key=lambda pair: (
            pair[1].outcome != "failure",
            (pair[0].identity, pair[0].scope, pair[0].areas, pair[1].name) not in failed_keys,
            pair[0].run_id,
            pair[0].number,
            pair[1].name,
        )
    )
    for _, job in test_jobs[:log_limit]:
        text = reader.text(f"{REPO}/actions/jobs/{job.row['id']}/logs")
        if text is not None:
            job.log = parse_log(text)
    coverage.append(
        f"Test job logs: {sum(job.log is not None for _, job in test_jobs)}/{len(test_jobs)} "
        f"eligible (requested {min(log_limit, len(test_jobs))}; "
        "unavailable or capped logs do not prove absence)"
    )
    return attempts, coverage


@dataclass
class Samples:
    values: list[float] = field(default_factory=list)
    missing: int = 0

    def add(self, value: float | None) -> None:
        if value is None:
            self.missing += 1
        else:
            self.values.append(value)

    def summary(self) -> str:
        timing = (
            f"median={statistics.median(self.values):.1f}s max={max(self.values):.1f}s"
            if self.values
            else "unavailable"
        )
        return f"{timing} (n={len(self.values)}, missing={self.missing})"


def group_label(attempt: Attempt) -> str:
    selection = (
        ", ".join(attempt.areas)
        if attempt.areas
        else ("none" if attempt.areas == () else "unknown selection; not comparable")
    )
    return f"{attempt.identity[0]}/{attempt.scope} [{selection}]"


def report(attempts: list[Attempt], coverage: list[str], missing: list[str]) -> str:
    lines = ["CI reliability — advisory, observed lower bounds", *coverage]
    outcomes: Counter[str] = Counter()
    run_outcomes: Counter[str] = Counter()
    repeats: Counter[tuple[str, str]] = Counter()
    run_ids: dict[tuple[str, str], set[int]] = defaultdict(set)
    attempt_outcomes: dict[tuple[str, str], list[str]] = defaultdict(list)
    timings: dict[tuple[str, str, str], Samples] = defaultdict(Samples)
    duplicate_setup: dict[tuple[str, str, str, str], Samples] = defaultdict(Samples)
    log_samples: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    histories: dict[
        tuple[tuple[str, str], str, tuple[str, ...], str], list[tuple[Attempt, Job]]
    ] = defaultdict(list)
    evidence: list[str] = []
    lines.append("\nObserved failed tests (not necessarily flaky):")
    for attempt in sorted(attempts, key=lambda item: (item.enqueued, item.run_id, item.number)):
        repeats[attempt.identity] += 1
        run_ids[attempt.identity].add(attempt.run_id)
        outcome = str(attempt.row.get("conclusion") or "incomplete")
        run_outcomes[
            f"cancellation/{attempt.cancellation}" if outcome == "cancelled" else outcome
        ] += 1
        attempt_outcomes[attempt.identity].append(f"{attempt.label}={outcome}")
        setup: dict[tuple[str, str], list[tuple[str, float]]] = defaultdict(list)
        for job in attempt.jobs or []:
            outcomes[job.classification] += 1
            if job.classification.startswith(("infrastructure", "cancellation/")):
                evidence.append(
                    f"- {attempt.label} {job.name}: {job.classification}"
                    f"{' (runner not acquired)' if job.unacquired else ''}; job {job.row['id']}"
                )
            if job.log:
                for test in sorted(job.log.failures):
                    lines.append(f"- {attempt.label} {job.name} (job {job.row['id']}): {test}")
            if job.outcome == "skipped":
                continue
            label = group_label(attempt)
            if attempt.areas is not None:
                histories[(attempt.identity, attempt.scope, attempt.areas, job.name)].append(
                    (attempt, job)
                )
            if any(step.get("conclusion") in {"success", "failure"} for step in job.test_steps):
                counts = log_samples[label, job.name]
                counts["eligible"] += 1
                if job.log is not None:
                    counts["fetched"] += 1
                    counts["durations"] += bool(job.log.durations)
            # Never invent elapsed time for a job that never got a runner.
            timings[label, job.name, f"queue ({job.outcome})"].add(
                None
                if job.unacquired
                else duration(job.row.get("created_at"), job.row.get("started_at"))
            )
            timings[label, job.name, f"execution ({job.outcome})"].add(
                None
                if job.unacquired
                else duration(job.row.get("started_at"), job.row.get("completed_at"))
            )
            for step in job.steps:
                if step.get("conclusion") == "skipped":
                    continue
                step_name = str(step["name"])
                elapsed = duration(step.get("started_at"), step.get("completed_at"))
                kind = (
                    "test"
                    if step in job.test_steps
                    and job.outcome == "success"
                    and step.get("conclusion") == "success"
                    and attempt.areas is not None
                    else "step"
                )
                timings[
                    label,
                    job.name,
                    f"{kind}: {step_name} ({step.get('conclusion') or 'incomplete'})",
                ].add(elapsed)
                if (
                    step_name.startswith(SETUP_PREFIXES)
                    and step.get("conclusion") == "success"
                    and elapsed is not None
                ):
                    # Compare same exact step and runner label, within one attempt.
                    runner = ",".join(sorted(job.row.get("labels") or []))
                    if runner:
                        setup[runner, step_name].append((job.name, elapsed))
            if job.log and attempt.areas is not None:
                for test, elapsed in job.log.durations.items():
                    timings[label, job.name, f"logged: {test} ({job.outcome})"].add(elapsed)
        for (runner, step_name), costs in setup.items():
            participants = sorted({job_name for job_name, _ in costs})
            if attempt.areas is not None and len(participants) > 1:
                duplicate_setup[
                    group_label(attempt), runner, step_name, ", ".join(participants)
                ].add(sum(cost for _, cost in costs))
    lines.extend(
        [
            "\nAttempt outcomes: " + str(dict(sorted(run_outcomes.items()))),
            "Job outcomes: " + str(dict(sorted(outcomes.items()))),
            f"Runs={sum(map(len, run_ids.values()))}; observed attempts={len(attempts)}; "
            f"rerun attempts={sum(attempt.number > 1 for attempt in attempts)}; "
            f"extra same-workflow/head attempts={sum(count - 1 for count in repeats.values())}; "
            "additional distinct runs on same workflow/head="
            f"{sum(len(ids) - 1 for ids in run_ids.values())}",
            f"Jobs unavailable for {sum(attempt.jobs is None for attempt in attempts)} attempts; "
            f"unknown job selection for {sum(attempt.areas is None for attempt in attempts)} "
            "attempts (excluded from comparable groups).",
        ]
    )
    for identity, count in sorted(repeats.items()):
        if count > 1:
            lines.append(
                f"- {identity[0]} {identity[1]}: {count} attempts / "
                f"{len(run_ids[identity])} distinct runs"
            )
            lines.append(f"  Attempts: {', '.join(attempt_outcomes[identity])}")
    lines.extend(["\nInfrastructure and cancellation evidence (exact attempt and job):", *evidence])
    lines.append(
        "\nFlaky-outcome candidates (same head and observed selection, failure before success):"
    )
    found = 0
    for history in histories.values():
        for index, (attempt, job) in enumerate(history):
            if job.outcome != "failure" or annotation_causes(job.annotations) or not job.test_steps:
                continue
            failed_steps = {
                str(step["name"]) for step in job.test_steps if step.get("conclusion") == "failure"
            }
            for later, passed in history[index + 1 :]:
                passed_steps = {
                    str(step["name"])
                    for step in passed.test_steps
                    if step.get("conclusion") == "success"
                }
                if (
                    not failed_steps
                    or not failed_steps <= passed_steps
                    or passed.outcome != "success"
                    or duration(job.row.get("completed_at"), passed.row.get("started_at")) is None
                ):
                    continue
                found += 1
                lines.append(
                    f"- {attempt.identity[0]} {attempt.identity[1]} {job.name}: "
                    f"{attempt.label} failed → {later.label} passed; "
                    f"test step(s) {', '.join(sorted(failed_steps))}"
                )
                if job.log:
                    lines.extend(
                        f"  failed test candidate: {test} "
                        "(later step passed; individual execution not proven)"
                        for test in sorted(job.log.failures)
                    )
                break
    if not found:
        lines.append("- None observed in comparable fetched attempts; not proof of stability.")
    lines.append(
        "\nJob and step timings (job queue = created→started; "
        "execution = started→completed; seconds):"
    )
    for key, samples in sorted(timings.items()):
        if not key[2].startswith("logged:"):
            lines.append(f"- {' / '.join(key)}: {samples.summary()}")
    lines.append(
        "\nSlowest test groups by median step duration (includes non-test commands in mixed steps):"
    )
    slow = sorted(
        (
            (key, samples)
            for key, samples in timings.items()
            if key[2].startswith("test:") and samples.values
        ),
        key=lambda pair: (-statistics.median(pair[1].values), pair[0]),
    )
    for key, samples in slow[:15]:
        lines.append(f"- {' / '.join(key)}: {samples.summary()}")
    lines.append(
        "\nSlowest logged pytest phases / Vitest files (only observations printed by the runner):"
    )
    logged = sorted(
        ((key, samples) for key, samples in timings.items() if key[2].startswith("logged:")),
        key=lambda pair: (-statistics.median(pair[1].values), pair[0]),
    )
    for key, samples in logged[:15]:
        lines.append(f"- {' / '.join(key)}: {samples.summary()}")
    if not logged:
        lines.append(
            "- No recognized per-test/file durations in fetched logs; use job/step granularity."
        )
    lines.append("\nTest log coverage by comparable group (other timing is job/step only):")
    for (label, job_name), counts in sorted(log_samples.items()):
        lines.append(
            f"- {label} / {job_name}: {counts['fetched']}/{counts['eligible']} fetched; "
            f"{counts['durations']} with recognized durations"
        )
    lines.append(
        "\nRepeated setup across jobs in one attempt "
        "(summed observed runner-seconds, not elapsed or guaranteed savings):"
    )
    for setup_key, samples in sorted(
        duplicate_setup.items(), key=lambda pair: (-statistics.median(pair[1].values), pair[0])
    )[:15]:
        lines.append(f"- {' / '.join(setup_key)}: {samples.summary()}")
    lines.extend(
        [
            "\nSuggestions: profile the largest comparable completed test steps; investigate "
            "observed failed→passed pairs with their exact job logs; investigate infrastructure "
            "annotations before touching source; evaluate whether repeated dependency setup "
            "can be cached without removing platform or real-component coverage.",
            "Missing data is not zero. Job timing includes failed/incomplete jobs when "
            "timestamps exist; jobs and steps may run in parallel. Rerun-failed-jobs attempts "
            "inherit the first attempt's observed job selection. Same names/selection do not "
            "establish identical runner load, cache warmth or test inputs. Failure summaries "
            "establish a test failed, not its root cause. Cancellation causes require explicit "
            "annotations; unknown/conflicting evidence is not assigned to infrastructure or "
            "source. Setup totals only cover the named participating jobs with timings.",
            f"Unavailable fetches ({len(missing)}):",
            *[f"- {endpoint}" for endpoint in missing],
        ]
    )
    return "\n".join(lines)


def checkout_revision() -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(Path(__file__).resolve().parent), "rev-parse", "HEAD"],
            text=True,
            capture_output=True,
            check=True,
            timeout=5,
        ).stdout.strip()
    except (subprocess.SubprocessError, OSError):
        return "unavailable"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--days", type=int, default=7, help="Run creation window in UTC days (1–90)"
    )
    parser.add_argument(
        "--limit", type=int, default=25, help="Maximum runs per workflow and scope (1–100)"
    )
    parser.add_argument(
        "--log-limit", type=int, default=50, help="Maximum test job logs to fetch (0–500)"
    )
    args = parser.parse_args()
    if not 1 <= args.days <= 90 or not 1 <= args.limit <= 100 or not 0 <= args.log_limit <= 500:
        parser.error("days must be 1–90, limit 1–100, log-limit 0–500")
    cutoff = datetime.now(UTC) - timedelta(days=args.days)
    reader = Reader()
    attempts, coverage = collect(reader, cutoff, args.limit, args.log_limit)
    print(
        report(
            attempts,
            [
                f"Checkout commit: {checkout_revision()} (working-tree edits not reflected)",
                f"Runs created since {cutoff.isoformat(timespec='seconds')} (UTC)",
                *coverage,
            ],
            reader.missing,
        )
    )


if __name__ == "__main__":
    main()
