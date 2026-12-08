import copy
import re
import subprocess
from pathlib import Path

from receipt import JOBS, MACHINES, REQUIRED_ASSETS, URL, asset_checks, build_receipt, lookup_issue


def fixture():
    tag = "v0.3.0"
    commit = "a" * 40
    assets = [
        {
            "name": f"spot64{suffix}" if suffix != "latest.json" else suffix,
            "id": i,
            "size": 10,
            "digest": "sha256:" + f"{i:064x}",
        }
        for i, suffix in enumerate((*REQUIRED_ASSETS, ".deb"), 1)
    ]
    release = {
        "tag_name": tag,
        "id": 8,
        "prerelease": False,
        "published_at": "2026-12-08T01:00:00Z",
        "assets": assets,
    }
    run = {
        "id": 7,
        "run_attempt": 1,
        "path": ".github/workflows/release.yml",
        "event": "release",
        "head_branch": tag,
        "head_sha": commit,
        "conclusion": "success",
    }
    jobs = [{"id": i, "name": name, "conclusion": "success"} for i, name in enumerate(JOBS)]
    jobs[1]["conclusion"] = "skipped"
    evidence = {
        "identity": {"tag": tag, "commit": commit, "run_id": 7, "run_attempt": 1, "release_id": 8},
        "checks": {},
    }
    for asset in assets:
        for check in asset_checks(asset["name"]):
            evidence["checks"][f"{asset['name']}:{check}"] = {
                "status": "passed",
                "url": f"{URL}/issues/90#issuecomment-1",
                "asset_id": asset["id"],
                "digest": asset["digest"],
                "private_note": "private",
            }
    for machine in MACHINES:
        evidence["checks"][f"acceptance:{machine}"] = {
            "status": "passed",
            "url": f"{URL}/issues/251#issuecomment-1",
        }
    candidate = {
        "number": 251,
        "title": f"Test {tag}",
        "state": "open",
        "body": "- [x] `mac`\n- [ ] `linux-5090`\nprivate",
    }
    source_runs = {
        name: [
            {
                "id": i,
                "head_sha": commit,
                "head_branch": "release/0.3",
                "event": "push",
                "run_attempt": 1,
                "conclusion": "success",
            }
        ]
        for i, name in enumerate(("ci", "desktop"), 100)
    }
    artifacts = [{"name": "verified-release-assets", "id": 42, "expired": False}]
    return release, commit, "", run, jobs, evidence, candidate, source_runs, artifacts


def test_complete_and_public_only():
    receipt = build_receipt(*fixture())
    assert receipt["status"] == "passed"
    assert receipt["candidate_issue"] == f"{URL}/issues/251"
    assert receipt["candidate_progress"]["mac"] == "checked"
    assert receipt["candidate_progress"]["linux-5090"] == "unchecked"
    assert receipt["source_workflow_checks"]["desktop"]["status"] == "passed"
    assert receipt["run_artifacts"][0]["id"] == 42
    assert receipt["acceptance"]["mac"]["basis"] == "recorded"
    assert receipt["workflow_checks"][JOBS[5]]["basis"] == "workflow_reported"
    assert "private" not in str(receipt)


def test_metadata_is_not_verification():
    release, commit, annotation, run, jobs, _, candidate, source_runs, artifacts = fixture()
    receipt = build_receipt(
        release, commit, annotation, run, jobs, {}, candidate, source_runs, artifacts
    )
    assert receipt["status"] == "unavailable"
    assert receipt["workflow_checks"][JOBS[5]]["status"] == "passed"
    assert receipt["assets"][0]["checks"]["sha256"]["status"] == "unavailable"
    assert receipt["acceptance"]["linux-5090"]["status"] == "unavailable"


def test_missing_asset_and_failed_run():
    args = fixture()
    args[0]["assets"].pop()
    assert build_receipt(*args)["asset_inventory"][".deb"]["status"] == "unavailable"
    assert build_receipt(*args)["status"] == "unavailable"
    args[3]["conclusion"] = "failure"
    assert build_receipt(*args)["status"] == "failed"


def test_mismatched_release_and_asset_evidence():
    args = fixture()
    args[5]["identity"]["commit"] = "b" * 40
    assert build_receipt(*args)["acceptance"]["mac"]["reason"] == "evidence_identity_mismatch"
    args = fixture()
    args[5]["checks"]["latest.json:sha256"]["asset_id"] = 999
    receipt = build_receipt(*args)
    assert receipt["status"] == "failed"
    assert (
        next(a for a in receipt["assets"] if a["name"] == "latest.json")["checks"]["sha256"][
            "reason"
        ]
        == "asset_identity_mismatch"
    )
    args = fixture()
    args[3]["head_sha"] = "b" * 40
    assert build_receipt(*args)["run"]["status"] == "failed"


def test_preview_acceptance_and_deb_not_applicable():
    release, commit, _, run, jobs, evidence, candidate, source_runs, artifacts = copy.deepcopy(
        fixture()
    )
    release.update(tag_name="v0.3.1", prerelease=True)
    release["assets"].pop()
    run.update(event="schedule", head_branch="main", head_sha="c" * 40)
    evidence["identity"]["tag"] = "v0.3.1"
    jobs[1]["conclusion"] = "success"
    for rows in source_runs.values():
        rows[0]["head_branch"] = "main"
    receipt = build_receipt(
        release,
        commit,
        "<!-- spot64-preview: 20261209 7 -->",
        run,
        jobs,
        evidence,
        candidate,
        source_runs,
        artifacts,
    )
    assert receipt["status"] == "passed"
    assert receipt["channel"] == "preview"
    assert receipt["asset_inventory"][".deb"]["status"] == "not_applicable"
    assert receipt["acceptance"]["mac"]["status"] == "not_applicable"
    assert receipt["candidate_issue"] is None
    assert receipt["candidate_tracking"]["status"] == "not_applicable"


def test_release_bound_issue_states():
    tag = "v0.3.0"
    release = {"number": 249, "title": "Release 0.3.0", "state": "open"}
    follow_ups = (
        {"number": 1, "title": f"Fix {tag} on Linux", "state": "open"},
        {"number": 2, "title": f"Fixed {tag}", "state": "closed"},
        {
            "number": 3,
            "title": f"Patch {tag}",
            "state": "closed",
            "pull_request": {"merged_at": "2026-12-08T01:00:00Z"},
        },
        {"number": 4, "title": "Patch v0.3.01", "state": "open"},
        {"number": 5, "lookup_failed": True},
        {
            "number": 6,
            "title": "Install defect",
            "state": "open",
            "body": f"Observed on {URL}/releases/tag/{tag}",
        },
        {"number": 7, "title": f"Patch {tag}", "state": "open", "pull_request": {}},
        {
            "number": 8,
            "title": "Issue on a preview",
            "state": "open",
            "body": f"Observed on {URL}/releases/tag/{tag}-preview.20261208.1",
        },
    )
    receipt = build_receipt(*fixture(), release_issue=release, follow_ups=follow_ups)
    assert set(receipt["follow_up_issues"]) == {f"{URL}/issues/{n}" for n in (1, 6, 249, 251)}
    assert receipt["release_tracking"]["state"] == "open"
    observations = {row["number"]: row for row in receipt["follow_up_tracking"]["issues"]}
    assert observations[2]["state"] == "closed"
    assert observations[3]["state"] == "merged"
    assert observations[3]["kind"] == "pull_request"
    assert observations[4]["reason"] == observations[8]["reason"] == "issue_release_mismatch"
    assert observations[5]["reason"] == "issue_lookup_failed"
    assert receipt["follow_up_tracking"]["status"] == "unavailable"


def test_candidate_tracking_unavailable():
    args = fixture()
    args[6]["title"] = "Test v0.4.0"
    receipt = build_receipt(*args)
    assert receipt["candidate_issue"] is None
    assert receipt["candidate_tracking"]["reason"] == "issue_release_mismatch"
    assert receipt["candidate_progress"]["mac"] == "unavailable"
    assert receipt["release_tracking"]["reason"] == "issue_not_supplied"
    assert receipt["follow_up_issues"] == []
    args[6]["lookup_failed"] = True
    assert build_receipt(*args)["candidate_tracking"]["reason"] == "issue_lookup_failed"


def test_issue_lookup_failure(monkeypatch):
    def fail(path):
        raise subprocess.CalledProcessError(1, path)

    monkeypatch.setattr("receipt.api", fail)
    assert lookup_issue(251) == {"number": 251, "lookup_failed": True}


def test_receipt_workflow_job_name_contract():
    workflow = (Path(__file__).resolve().parents[2] / ".github/workflows/release.yml").read_text()
    names = set(re.findall(r"(?m)^    name: (.+)$", workflow))
    matrix_name = next(name for name in names if "${{ matrix.os }}" in name)
    names.remove(matrix_name)
    for os in re.findall(r"(?m)^          - os: (.+)$", workflow):
        names.add(matrix_name.replace("${{ matrix.os }}", os))
    assert set(JOBS) == names
