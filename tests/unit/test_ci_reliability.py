"""CI reliability reporting uses exact attempts and never invents missing evidence."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/ci_reliability.py"
spec = importlib.util.spec_from_file_location("ci_reliability", SCRIPT)
assert spec is not None and spec.loader is not None
ci = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = ci
spec.loader.exec_module(ci)

START = "2026-12-08T00:00:05Z"
END = "2026-12-08T00:01:05Z"
LATER = "2026-12-08T00:02:05Z"
TEST = "tests/test_analysis.py::test_deadline[timeout]"
JOB = "Python tests (ubuntu)"
Record = dict[str, Any]


def step(name: str, outcome: str = "success", start: str = START, end: str = END) -> Record:
    return {"name": name, "conclusion": outcome, "started_at": start, "completed_at": end}


def job_row(job_id: int, name: str, outcome: str, steps: list[Record]) -> Record:
    return {
        "id": job_id,
        "name": name,
        "conclusion": outcome,
        "labels": ["ubuntu-latest"],
        "created_at": "2026-12-08T00:00:00Z",
        "started_at": START,
        "completed_at": END,
        "steps": steps,
    }


def row(run_id: int, number: int, outcome: str, **fields: Any) -> Record:
    return {
        "id": run_id,
        "name": "CI",
        "event": "pull_request",
        "head_sha": "same-sha",
        "conclusion": outcome,
        "created_at": START,
        "run_started_at": START if number == 1 else LATER,
        "run_attempt": number,
        **fields,
    }


def annotation(message: str, level: str = "failure") -> Record:
    return {"annotation_level": level, "message": message}


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (START, END, 60.0),
        (START, START, 0.0),
        (END, START, None),
        (None, END, None),
        (START, None, None),
        ("2026-12-08T00:00:05", END, None),
        ("bad", END, None),
    ],
)
def test_duration(start: str | None, end: str | None, expected: float | None) -> None:
    assert ci.duration(start, end) == expected


def test_log_extracts_pytest_phases_and_vitest_file_durations() -> None:
    log = ci.parse_log(
        f"2026-12-08T00:00:10.123Z \x1b[31mFAILED {TEST} - AssertionError: assert 1 == 2\x1b[0m\n"
        f"1.23s call     {TEST}\n"
        f"0.50s setup    {TEST}\n"
        " ✓ src/components/Board.test.tsx (12 tests) 204ms\n"
        " FAIL src/components/Board.test.tsx > Board > keyboard handles moves\n"
        "12 passed in 9.0s\n"
    )
    assert log.failures == {TEST, "src/components/Board.test.tsx > Board > keyboard handles moves"}
    assert log.durations == {
        f"pytest call: {TEST}": 1.23,
        f"pytest setup: {TEST}": 0.5,
        "vitest file: src/components/Board.test.tsx": 0.204,
    }
    assert ci.parse_log("10 passed in 30s").durations == {}


def test_infrastructure_evidence_is_distinct_from_test_and_gate_failures() -> None:
    raw = job_row(1, JOB, "failure", [step("Run Python tests", "failure")])
    lost = ci.Job(raw, [annotation("The job was not acquired by Runner of type hosted")])
    assert lost.classification == "infrastructure/runner unacquired"
    assert lost.unacquired
    failed = ci.Job(
        raw,
        [annotation("Process completed with exit code 1.")],
        ci.parse_log(f"FAILED {TEST} - AssertionError"),
    )
    assert failed.classification == "source/test failure evidence"
    assert ci.Job(raw, []).classification == "failure/unknown"
    assert ci.Job(raw).classification == "failure/unknown"
    assert ci.Job(job_row(2, "Gate", "failure", [])).classification == "gate failure (derived)"
    assert (
        ci.Job(
            raw,
            [
                annotation("The job was cancelled due to an infrastructure failure."),
                annotation("Canceling since a higher priority waiting request for ci exists"),
            ],
            ci.parse_log(f"FAILED {TEST} - AssertionError"),
        ).classification
        == "failure/unknown"
    )


def test_cancellation_requires_explicit_non_conflicting_annotations() -> None:
    supersession = annotation("Canceling since a higher priority waiting request for ci exists")
    infrastructure = annotation("The job was cancelled due to an infrastructure failure.")
    assert ci.cancellation_cause([supersession]) == "supersession"
    assert ci.cancellation_cause([infrastructure]) == "infrastructure"
    assert ci.cancellation_cause([supersession, infrastructure]) == "unknown"
    assert ci.cancellation_cause([annotation(infrastructure["message"], "notice")]) == "unknown"
    assert ci.cancellation_cause(None) == "unknown"
    cancelled = job_row(1, JOB, "cancelled", [])
    a = ci.Attempt(row(1, 1, "cancelled"), [ci.Job(cancelled, [infrastructure]), ci.Job(cancelled)])
    assert a.cancellation == "unknown"


def test_report_same_head_and_selection_fail_then_pass_only() -> None:
    failed = ci.Job(
        job_row(1, JOB, "failure", [step("Run Python tests", "failure")]),
        [],
        ci.parse_log(f"FAILED {TEST} - AssertionError"),
    )
    passed = ci.Job(job_row(2, JOB, "success", [step("Run Python tests")]) | {"started_at": LATER})
    fail_attempt = ci.Attempt(row(10, 1, "failure"), [failed], (JOB,))
    true_rerun = ci.Attempt(row(10, 2, "success"), [passed], (JOB,))
    different_head = ci.Attempt(
        row(11, 1, "success", head_sha="different", created_at=LATER), [passed], (JOB,)
    )
    different_selection = ci.Attempt(
        row(12, 1, "success", created_at=LATER), [passed], (JOB, "Web client")
    )
    missing_selection = ci.Attempt(row(13, 1, "success", created_at=LATER), [passed])
    overlapping = ci.Attempt(
        row(14, 1, "success", created_at=LATER),
        [ci.Job(passed.row | {"started_at": START})],
        (JOB,),
    )
    no_match = ci.report(
        [fail_attempt, different_head, different_selection, missing_selection, overlapping], [], []
    )
    assert "None observed in comparable fetched attempts" in no_match
    output = ci.report([fail_attempt, true_rerun], [], [])
    assert "10/1 failed → 10/2 passed" in output
    assert "Attempts: 10/1=failure, 10/2=success" in output
    assert (
        f"failed test candidate: {TEST} (later step passed; individual execution not proven)"
        in output
    )
    assert (
        "Runs=1; observed attempts=2; rerun attempts=1; extra same-workflow/head attempts=1"
        in output
    )


def test_timing_missing_data_and_duplicated_setup_only_matching_jobs() -> None:
    a = ci.Job(
        job_row(1, JOB, "success", [step("Sync Python dependencies"), step("Run Python tests")])
    )
    b = ci.Job(job_row(2, "UI layout checks", "success", [step("Sync Python dependencies")]))
    c = ci.Job(
        job_row(3, "Python (macos-15)", "success", [step("Sync Python dependencies")])
        | {"labels": ["macos-15"], "created_at": None}
    )
    skipped = ci.Job(job_row(4, "Web client", "skipped", []))
    run = ci.Attempt(row(1, 1, "success"), [a, b, c, skipped], (JOB, b.name, c.name))
    output = ci.report([run, ci.Attempt(row(2, 1, "failure"), None)], [], ["missing jobs"])
    assert f"{JOB} / queue (success): median=5.0s max=5.0s (n=1, missing=0)" in output
    assert "Python (macos-15) / queue (success): unavailable (n=0, missing=1)" in output
    assert "Web client / queue" not in output
    assert (
        f"ubuntu-latest / Sync Python dependencies / {JOB}, UI layout checks: median=120.0s"
        in output
    )
    assert "macos-15 / Sync Python dependencies" not in output
    assert "Jobs unavailable for 1 attempts" in output
    assert "No recognized per-test/file durations" in output
    assert f"{JOB}: 0/1 fetched; 0 with recognized durations" in output
    assert "Unavailable fetches (1)" in output


def test_collector_fetches_numbered_attempts_and_inherits_selection() -> None:
    first = row(10, 1, "failure")
    latest = row(10, 2, "success")
    first_jobs = [
        job_row(1, "Select areas", "success", []),
        job_row(2, JOB, "failure", [step("Run Python tests", "failure")]),
        job_row(3, "Web client", "skipped", []),
        job_row(4, "Gate", "failure", []),
    ]
    base = f"{ci.REPO}/actions/runs/10/attempts"
    responses = {
        f"{base}/1": first,
        f"{base}/1/jobs?per_page=100": [{"jobs": first_jobs}],
        f"{base}/2/jobs?per_page=100": [
            {"jobs": [job_row(5, JOB, "success", [step("Run Python tests")])]}
        ],
        f"{ci.REPO}/check-runs/2/annotations?per_page=100": [
            [annotation("Process completed with exit code 1.")]
        ],
        f"{ci.REPO}/check-runs/4/annotations?per_page=100": [[]],
    }

    class FixtureReader(ci.Reader):  # type: ignore[misc, name-defined]
        def __init__(self) -> None:
            super().__init__()
            self.calls: list[tuple[str, bool]] = []

        def text(self, endpoint: str, *, paginate: bool = False) -> str | None:
            self.calls.append((endpoint, paginate))
            if "/workflows/" in endpoint:
                found = (
                    [latest] if "ci.yml" in endpoint and "event=pull_request" in endpoint else []
                )
                return json.dumps({"workflow_runs": found, "total_count": len(found)})
            if endpoint.endswith("/logs"):
                return f"FAILED {TEST} - AssertionError"
            return json.dumps(responses[endpoint])

    reader = FixtureReader()
    attempts, coverage = ci.collect(reader, datetime(2026, 12, 8, tzinfo=UTC), 5, 1)
    assert [(a.number, a.areas) for a in attempts] == [(1, (JOB,)), (2, (JOB,))]
    assert [job.name for job in attempts[1].jobs] == [JOB]
    assert (f"{base}/1/jobs?per_page=100", True) in reader.calls
    assert (f"{base}/2/jobs?per_page=100", True) in reader.calls
    assert (f"{ci.REPO}/actions/jobs/2/logs", False) in reader.calls
    assert (f"{ci.REPO}/actions/jobs/5/logs", False) not in reader.calls
    assert any("Test job logs: 1/2" in line for line in coverage)


def test_desktop_has_a_selection_without_ci_gate() -> None:
    jobs = [
        ci.Job(job_row(1, "Select areas", "success", [])),
        ci.Job(job_row(2, "Smoke (macos-15)", "success", [])),
    ]
    assert ci.selected_areas(jobs, row(1, 1, "success", name="Desktop")) == ("Smoke (macos-15)",)
    assert ci.selected_areas(jobs, row(1, 1, "cancelled", name="Desktop")) is None
