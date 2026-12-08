"""Collect an advisory release receipt from public metadata and recorded checks."""

import argparse
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from preview import GATE_JOB, PREVIEW_RESERVATION, PREVIEW_TAG, STABLE_VERSION, UPLOAD_JOB

REPO = "spot64-chess/spot64"
URL = f"https://github.com/{REPO}"
WORKFLOW = ".github/workflows/release.yml"
MACHINES = ("mac", "linux-5090", "windows-4080", "mac-old", "integration")
JOBS = (
    "Select exact commit and release version",
    GATE_JOB,
    "Signed build (macos-15)",
    "Signed build (ubuntu-22.04)",
    "Signed build (windows-latest)",
    "Verify signatures and updater manifest",
    "Attest verified assets",
    UPLOAD_JOB,
)
OUTCOMES = {"passed", "failed", "unavailable", "not_applicable"}
REQUIRED_ASSETS = (
    "latest.json",
    "-darwin-aarch64.cdx.json",
    "-linux-x86_64.cdx.json",
    "-windows-x86_64.cdx.json",
    ".app.tar.gz",
    ".app.tar.gz.sig",
    ".dmg",
    ".AppImage",
    ".AppImage.sig",
    "-setup.exe",
    "-setup.exe.sig",
)


def api(path: str, *, pages: bool = False) -> Any:
    flags = ["--paginate", "--slurp"] if pages else []
    return json.loads(subprocess.check_output(["gh", "api", *flags, f"repos/{REPO}/{path}"]))


def result(status: str, **fields: Any) -> dict[str, Any]:
    return {"status": status, **fields}


def public_link(link: Any) -> bool:
    # Only public, numeric evidence locators, never arbitrary URLs or comment bodies.
    return isinstance(link, str) and bool(
        re.fullmatch(
            re.escape(URL) + r"/(?:issues/\d+(?:#issuecomment-\d+)?|actions/runs/\d+(?:/job/\d+)?)",
            link,
        )
    )


def lookup_issue(number: int | None) -> dict[str, Any] | None:
    if number is None:
        return None
    try:
        row = api(f"issues/{number}")
    except (subprocess.CalledProcessError, OSError, ValueError):
        return {"number": number, "lookup_failed": True}
    if not isinstance(row, dict) or row.get("number") != number:
        return {"number": number, "lookup_failed": True}
    return row


def observe_issue(
    tag: str,
    row: dict[str, Any] | None,
    role: str,
    *,
    applicable: bool = True,
) -> dict[str, Any]:
    """Observe only public issue identity/state; check its release association."""
    if not applicable:
        return result("not_applicable", role=role)
    if row is None:
        return result("unavailable", role=role, reason="issue_not_supplied")
    number = row["number"]
    if row.get("lookup_failed"):
        return result("unavailable", role=role, number=number, reason="issue_lookup_failed")
    pull_request = row.get("pull_request")
    kind = "pull_request" if pull_request is not None else "issue"
    state = "merged" if pull_request and pull_request.get("merged_at") else row.get("state")
    if state not in {"open", "closed", "merged"}:
        return result("unavailable", role=role, number=number, reason="issue_state_unavailable")
    title = row.get("title", "")
    if role == "candidate":
        matched = kind == "issue" and title == f"Test {tag}"
    elif role == "release":
        matched = kind == "issue" and title in {f"Release {tag[1:]}", f"Release {tag}"}
    else:
        # A supplied follow-up needs an explicit version in its title or a link
        # to this immutable release, never a general milestone or historical fix.
        matched = bool(
            re.search(rf"(?<![\w.]){re.escape(tag)}(?![\w.-])", title)
            or re.search(
                rf"{re.escape(URL)}/releases/tag/{re.escape(tag)}(?![\w./-])",
                row.get("body") or "",
            )
        )
    fields = {
        "role": role,
        "number": number,
        "kind": kind,
        "state": state,
        "url": f"{URL}/{'pull' if kind == 'pull_request' else 'issues'}/{number}",
        "basis": "issue_metadata",
    }
    return (
        result("passed", **fields)
        if matched
        else result("unavailable", reason="issue_release_mismatch", **fields)
    )


def recorded(
    evidence: dict[str, Any],
    identity: dict[str, Any],
    check: str,
    *,
    asset: dict[str, Any] | None = None,
    applicable: bool = True,
) -> dict[str, Any]:
    if not applicable:
        return result("not_applicable")
    entry = evidence.get("checks", {}).get(check)
    if entry is None:
        return result("unavailable")
    if not isinstance(entry, dict) or evidence.get("identity") != identity:
        return result("failed", reason="evidence_identity_mismatch")
    if asset is not None and (
        not asset["digest"]
        or entry.get("asset_id") != asset["id"]
        or entry.get("digest") != asset["digest"]
    ):
        return result("failed", reason="asset_identity_mismatch")
    status = entry.get("status")
    if (
        status not in OUTCOMES
        or (status == "not_applicable" and check != "acceptance:mac-old")
        or (status != "unavailable" and not public_link(entry.get("url")))
    ):
        return result("failed", reason="invalid_evidence")
    # Evidence from an operator is a recorded outcome, not a fresh verification.
    return result(
        status, basis="recorded", **({"url": entry["url"]} if public_link(entry.get("url")) else {})
    )


def asset_checks(name: str) -> tuple[str, ...]:
    checks = ["sha256"]
    if name.endswith((".app.tar.gz", ".AppImage", "-setup.exe")):
        checks.append("updater_signature")
    if (
        name.endswith((".app.tar.gz", ".AppImage", "-setup.exe", ".dmg", ".deb", ".cdx.json"))
        or name == "latest.json"
    ):
        checks.extend(("slsa", "selected_source"))
    if name.endswith((".app.tar.gz", ".AppImage", "-setup.exe", ".dmg", ".deb")):
        checks.append("cyclonedx")
    if name.endswith(".cdx.json"):
        checks.append("component_list")
    return tuple(checks)


def build_receipt(
    release: dict[str, Any],
    commit: str,
    annotation: str,
    run: dict[str, Any],
    jobs: list[dict[str, Any]],
    evidence: dict[str, Any],
    candidate: dict[str, Any] | None,
    source_runs: dict[str, list[dict[str, Any]]],
    artifacts: list[dict[str, Any]],
    release_issue: dict[str, Any] | None = None,
    follow_ups: tuple[dict[str, Any], ...] = (),
) -> dict[str, Any]:
    tag = release["tag_name"]
    reservation = PREVIEW_RESERVATION.fullmatch(annotation.strip())
    preview = bool(PREVIEW_TAG.fullmatch(tag) or reservation)
    identity = {
        "tag": tag,
        "commit": commit,
        "run_id": run["id"],
        "run_attempt": run["run_attempt"],
        "release_id": release["id"],
    }
    bound = run["path"] == WORKFLOW and (
        (
            preview
            and run["event"] in {"schedule", "workflow_dispatch"}
            and (int(reservation[2]) == run["id"] if reservation else run["head_sha"] == commit)
        )
        or (
            not preview
            and run["event"] == "release"
            and run["head_branch"] == tag
            and run["head_sha"] == commit
        )
    )
    run_status = (
        "failed"
        if not bound
        else {"success": "passed", None: "unavailable"}.get(run["conclusion"], "failed")
    )
    assets = []
    for row in sorted(release["assets"], key=lambda item: item["name"]):
        asset = {
            "name": row["name"],
            "id": row["id"],
            "digest": row.get("digest"),
            "size": row["size"],
        }
        asset["checks"] = {
            check: recorded(evidence, identity, f"{asset['name']}:{check}", asset=asset)
            for check in asset_checks(asset["name"])
        }
        assets.append(asset)
    inventory = {}
    for suffix in (*REQUIRED_ASSETS, ".deb"):
        matches = [asset for asset in assets if asset["name"].endswith(suffix)]
        inventory[suffix] = result(
            "not_applicable"
            if suffix == ".deb" and preview and not matches
            else "unavailable"
            if not matches
            else "failed"
            if len(matches) != 1 or (suffix == ".deb" and preview)
            else "passed"
            if matches[0]["digest"]
            else "unavailable",
            basis="release_inventory",
        )
    observed_jobs = {}
    for name in JOBS:
        rows = [job for job in jobs if job["name"] == name]
        if not bound:
            observed_jobs[name] = result("unavailable", reason="run_identity_mismatch")
        elif not rows:
            observed_jobs[name] = result("unavailable")
        else:
            job = rows[-1]
            conclusion = job["conclusion"]
            status = {
                "success": "passed",
                "skipped": "not_applicable" if name == JOBS[1] and not preview else "unavailable",
                None: "unavailable",
            }.get(conclusion, "failed")
            observed_jobs[name] = result(
                status,
                basis="workflow_reported",
                conclusion=conclusion,
                url=f"{URL}/actions/runs/{run['id']}/job/{job['id']}",
            )
    candidate_tracking = observe_issue(tag, candidate, "candidate", applicable=not preview)
    candidate_link = (
        candidate_tracking.get("url") if candidate_tracking["status"] == "passed" else None
    )
    release_tracking = observe_issue(tag, release_issue, "release")
    follow_up_tracking = [observe_issue(tag, row, "follow_up") for row in follow_ups]
    observed_issues = [release_tracking, candidate_tracking, *follow_up_tracking]
    open_issues = sorted(
        {
            row["url"]
            for row in observed_issues
            if row["status"] == "passed" and row["kind"] == "issue" and row["state"] == "open"
        }
    )
    # Never interpret a checked tracking box as verified acceptance.
    candidate_progress = dict.fromkeys(MACHINES, "not_applicable" if preview else "unavailable")
    if candidate_link and candidate:
        for machine in MACHINES:
            box = re.search(
                rf"(?m)^-\s+\[([ xX])\]\s+`?{machine}`?(?:\s|:|$)", candidate.get("body") or ""
            )
            candidate_progress[machine] = (
                "checked"
                if box and box[1].lower() == "x"
                else "unchecked"
                if box
                else "unavailable"
            )
    branch = "main" if preview else f"release/{tag[1:].rsplit('.', 1)[0]}"
    source_checks = {}
    for name in ("ci", "desktop"):
        matches = [
            row
            for row in source_runs.get(name, [])
            if row["head_sha"] == commit
            and row["head_branch"] == branch
            and row["event"] in {"push", "workflow_dispatch"}
        ]
        if not matches:
            source_checks[name] = result("unavailable")
        else:
            latest = max(matches, key=lambda row: row["id"])
            source_checks[name] = result(
                {"success": "passed", None: "unavailable"}.get(latest["conclusion"], "failed"),
                basis="workflow_reported",
                url=f"{URL}/actions/runs/{latest['id']}",
                conclusion=latest["conclusion"],
                run_attempt=latest["run_attempt"],
            )
    artifact_links = [
        {
            "name": row["name"],
            "id": row["id"],
            "expired": row["expired"],
            "url": f"{URL}/actions/runs/{run['id']}/artifacts/{row['id']}",
        }
        for row in artifacts
        if bound
        and row["name"]
        in {
            "release-notes",
            "verified-release-assets",
            "release-bundles-macos-15",
            "release-bundles-ubuntu-22.04",
            "release-bundles-windows-latest",
        }
    ]
    acceptance = {
        machine: recorded(evidence, identity, f"acceptance:{machine}", applicable=not preview)
        for machine in MACHINES
    }
    checks = [
        result(run_status),
        *inventory.values(),
        *observed_jobs.values(),
        *source_checks.values(),
        *acceptance.values(),
        *(check for asset in assets for check in asset["checks"].values()),
    ]
    status = (
        "failed"
        if not bound or any(check["status"] == "failed" for check in checks)
        else "unavailable"
        if not assets or any(check["status"] == "unavailable" for check in checks)
        else "passed"
    )
    return {
        "schema_version": 1,
        "identity": identity,
        "channel": "preview" if preview else "candidate" if release["prerelease"] else "stable",
        "published_at": release["published_at"],
        "release_url": f"{URL}/releases/tag/{tag}",
        "run": {
            "status": run_status,
            "trigger_commit": run["head_sha"],
            "conclusion": run["conclusion"],
            "url": f"{URL}/actions/runs/{run['id']}",
        },
        "status": status,
        "assets": assets,
        "asset_inventory": inventory,
        "workflow_checks": observed_jobs,
        "candidate_issue": candidate_link,
        "candidate_tracking": candidate_tracking,
        "candidate_progress": candidate_progress,
        "source_workflow_checks": source_checks,
        "run_artifacts": artifact_links,
        "acceptance": acceptance,
        "release_tracking": release_tracking,
        "follow_up_tracking": result(
            "passed"
            if follow_ups and all(row["status"] == "passed" for row in follow_up_tracking)
            else "unavailable",
            issues=follow_up_tracking,
            **({"reason": "additional_issues_not_supplied"} if not follow_ups else {}),
        ),
        "follow_up_issues": open_issues,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("run", type=int, help="Exact publishing workflow run ID")
    parser.add_argument("--candidate-issue", type=int)
    parser.add_argument("--release-issue", type=int, help="Exact version's release tracking issue")
    parser.add_argument(
        "--follow-up-issue",
        type=int,
        action="append",
        default=[],
        help="Known release-specific follow-up issue or PR (repeatable)",
    )
    parser.add_argument(
        "--evidence", type=Path, help="Existing recorded outcomes, including exact identity"
    )
    args = parser.parse_args()
    if not (PREVIEW_TAG.fullmatch(args.tag) or re.fullmatch(rf"v{STABLE_VERSION}", args.tag)):
        parser.error("Expected an immutable release version, not the rolling Preview feed")
    release = api(f"releases/tags/{args.tag}")
    if release["draft"] or not release["published_at"]:
        parser.error("Expected a published release")
    target = api(f"git/ref/tags/{args.tag}")["object"]
    annotation = ""
    while target["type"] == "tag":
        tagged = api(f"git/tags/{target['sha']}")
        annotation = tagged["message"]
        target = tagged["object"]
    if target["type"] != "commit":
        parser.error("Release tag does not resolve to a commit")
    run = api(f"actions/runs/{args.run}")
    jobs = [
        job
        for page in api(
            f"actions/runs/{args.run}/attempts/{run['run_attempt']}/jobs?per_page=100", pages=True
        )
        for job in page["jobs"]
    ]
    candidate = lookup_issue(args.candidate_issue)
    release_issue = lookup_issue(args.release_issue)
    follow_ups = tuple(
        row
        for number in sorted(set(args.follow_up_issue))
        if (row := lookup_issue(number)) is not None
    )
    evidence = json.loads(args.evidence.read_text()) if args.evidence else {}
    source_runs = {
        name: [
            row
            for page in api(
                f"actions/workflows/{name}.yml/runs?head_sha={target['sha']}&per_page=100",
                pages=True,
            )
            for row in page["workflow_runs"]
        ]
        for name in ("ci", "desktop")
    }
    artifacts = [
        row
        for page in api(f"actions/runs/{args.run}/artifacts?per_page=100", pages=True)
        for row in page["artifacts"]
    ]
    print(
        json.dumps(
            build_receipt(
                release,
                target["sha"],
                annotation,
                run,
                jobs,
                evidence,
                candidate,
                source_runs,
                artifacts,
                release_issue,
                follow_ups,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
