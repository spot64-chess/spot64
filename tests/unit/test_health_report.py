"""Exercise evidence classification without accessing GitHub or running CI."""

import json
import subprocess
from pathlib import Path

import grimp
import pytest

from scripts import health_report
from scripts.health_report import (
    Finding,
    classify_findings,
    duplicate_findings,
    layer_findings,
    lock_findings,
    tracked_links,
    visual_findings,
)


def test_contract_separates_recorded_debt_new_upward_imports_and_legal_imports(
    tmp_path: Path,
) -> None:
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/health_report_allowlist.toml").write_text(
        '[layer_exceptions]\nreason = "Previously recorded debt"\n'
    )
    (tmp_path / "pyproject.toml").write_text(
        '[[tool.importlinter.contracts]]\ntype = "layers"\n'
        'layers = ["api", "chess : learning : coach"]\n'
        'ignore_imports = ["spot64.chess -> spot64.api"]\n'
    )
    graph = grimp.ImportGraph()
    for source, target, line in (
        ("chess", "api", 3),
        ("learning", "api", 7),
        ("api", "learning", 8),
        ("chess", "learning", 4),
        ("learning", "chess", 9),
        ("chess", "coach", 10),  # Legal one-way coupling must not be reported.
    ):
        graph.add_import(
            importer=f"spot64.{source}",
            imported=f"spot64.{target}",
            line_number=line,
            line_contents=f"import spot64.{target}",
        )
    package = tmp_path / "src/spot64/orphan"
    package.mkdir(parents=True)
    (package / "__init__.py").touch()
    graph.add_module("spot64.orphan")
    graph.add_module("spot64.orphan.detail")
    findings = {item.id: item for item in layer_findings(tmp_path, graph)}
    assert set(findings) == {
        "layer:spot64.chess:spot64.api",
        "layer:spot64.learning:spot64.api",
        "coupling:chess:learning",
        "layer:unclassified:spot64.orphan",
    }
    assert findings["layer:spot64.chess:spot64.api"].accepted == "Previously recorded debt"
    new = findings["layer:spot64.learning:spot64.api"]
    assert new.accepted is None and "src/spot64/learning.py:7" in new.evidence
    assert set(findings["coupling:chess:learning"].evidence[:2]) == {
        "src/spot64/chess.py:4",
        "src/spot64/learning.py:9",
    }
    assert findings["layer:unclassified:spot64.orphan"].evidence[0] == (
        "src/spot64/orphan/__init__.py"
    )


def test_only_substantial_cross_file_exact_function_duplicates(tmp_path: Path) -> None:
    source = tmp_path / "src/spot64"
    source.mkdir(parents=True)
    body = """def transform(rows):
    result = []
    for row in rows:
        if row > 0:
            value = row * 2
            result.append(value)
    return result
"""
    (source / "a.py").write_text(body)
    (source / "b.py").write_text("\n" + body.replace("transform", "other"))
    (source / "c.py").write_text(body.replace("row * 2", "row * 3"))
    findings = duplicate_findings(tmp_path)
    assert len(findings) == 1
    assert findings[0].evidence == ("src/spot64/a.py:1 (transform)", "src/spot64/b.py:2 (other)")
    assert findings[0].impact == "maintainer"


def test_duplication_requires_two_distinct_files(tmp_path: Path) -> None:
    source = tmp_path / "src/spot64"
    source.mkdir(parents=True)
    body = """def transform(rows):
    result = []
    for row in rows:
        if row > 0:
            value = row * 2
            result.append(value)
    return result
"""
    (source / "only.py").write_text(body + body.replace("transform", "other"))
    assert duplicate_findings(tmp_path) == []


def test_duplication_ignores_both_short_and_trivial_bodies(tmp_path: Path) -> None:
    source = tmp_path / "src/spot64"
    source.mkdir(parents=True)
    body = """def short(rows):
    return [x * 2 if x > 0 else -x for x in rows if x != 0]

def sparse():
    pass
    pass
    pass
    pass
    pass
"""
    for filename in ("a.py", "b.py"):
        (source / filename).write_text(body)
    assert duplicate_findings(tmp_path) == []


def test_nested_duplicates_are_only_reported_for_independent_occurrences(tmp_path: Path) -> None:
    source = tmp_path / "src/spot64"
    source.mkdir(parents=True)
    nested = """def inner(rows):
    result = []
    for row in rows:
        if row > 0:
            value = row * 2
            result.append(value)
    return result
"""
    outer = "def outer():\n" + "".join(f"    {line}\n" for line in nested.splitlines())
    outer += "    return inner\n"
    (source / "a.py").write_text(outer)
    (source / "b.py").write_text(outer)
    findings = duplicate_findings(tmp_path)
    assert [item.evidence for item in findings] == [
        ("src/spot64/a.py:1 (outer)", "src/spot64/b.py:1 (outer)")
    ]

    (source / "c.py").write_text(nested)
    findings = duplicate_findings(tmp_path)
    assert {item.evidence for item in findings} == {
        ("src/spot64/a.py:1 (outer)", "src/spot64/b.py:1 (outer)"),
        ("src/spot64/a.py:2 (inner)", "src/spot64/b.py:2 (inner)", "src/spot64/c.py:1 (inner)"),
    }


def test_workspace_lock_mismatch_not_installed_packages(tmp_path: Path) -> None:
    for lock in ("uv.lock", "apps/spot64-desktop/src-tauri/Cargo.lock"):
        path = tmp_path / lock
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('[[package]]\nname = "sample"\nversion = "1"\n')
    workspace = tmp_path / "apps/spot64-web"
    workspace.mkdir()
    (workspace / "package.json").write_text(
        json.dumps({"dependencies": {"good": "^1", "bad": "^2"}})
    )
    (tmp_path / "pnpm-lock.yaml").write_text("""lockfileVersion: '9.0'

importers:

  apps/spot64-web:
    dependencies:
      good:
        specifier: ^1
        version: 1.0.0
      bad:
        specifier: ^1
        version: 1.0.0

packages:
""")
    findings, coverage = lock_findings(tmp_path)
    assert [item.id for item in findings] == ["lock:pnpm:apps/spot64-web:dependencies:bad"]
    assert "1 locked package records" in coverage["uv.lock"]


def test_picture_measurements_report_only_positive_observations(tmp_path: Path) -> None:
    path = tmp_path / "measurements.json"
    path.write_text(
        json.dumps(
            {
                "play-light-phone": {
                    "sidewaysScroll": 12,
                    "smallTargets": ["Move"],
                    "lowContrast": [],
                },
                "play-dark-phone": {"sidewaysScroll": 0, "smallTargets": [], "lowContrast": None},
                "unknown-project": {"sidewaysScroll": 100},
            }
        )
    )
    findings, status = visual_findings(path, False)
    assert {item.id for item in findings} == {
        "ui:play:light-phone:sidewaysScroll",
        "ui:play:light-phone:smallTargets",
    }
    assert all(item.impact == "player" and str(path) in item.evidence[0] for item in findings)
    assert "unverified provenance" in status
    assert visual_findings(tmp_path / "missing.json", False)[1].startswith("unavailable")


def test_visual_report_ignores_unavailable_or_wrong_checkout(tmp_path: Path) -> None:
    path = tmp_path / "report.json"
    path.write_text(
        json.dumps(
            {
                "head": {
                    "commit": "head-sha",
                    "projects": {
                        "dark-phone": {
                            "available": True,
                            "checkout": "head-sha",
                            "artifact": "artifact-one",
                        },
                        "dark-desktop": {
                            "available": True,
                            "checkout": "other-sha",
                            "artifact": "artifact-two",
                        },
                        "light-phone": {
                            "available": False,
                            "checkout": "head-sha",
                            "artifact": "artifact-three",
                        },
                    },
                },
                "rows": [
                    {
                        "screen": "review",
                        "project": project,
                        "afterMeasurement": {"lowContrast": 2},
                        "status": "incomparable",
                    }
                    for project in ("dark-phone", "dark-desktop", "light-phone")
                ],
            }
        )
    )
    findings, status = visual_findings(path, True)
    assert [item.id for item in findings] == ["ui:review:dark-phone:lowContrast"]
    assert "artifact-one" in findings[0].evidence[0]
    assert "report head head-sha" in status
    assert "not verified WCAG failures" in findings[0].message


def test_dedup_requires_exact_finding_or_complete_duplicate_evidence() -> None:
    finding = Finding(
        "duplicate:abc",
        "duplication",
        "P3",
        "maintainer",
        "same body",
        ("src/a.py:3", "src/b.py:4"),
    )
    issues = [
        {"html_url": "one", "body": "Health report `duplicate:abc`"},
        {"html_url": "two", "body": "Duplicated code in src/a.py and src/b.py"},
        {"html_url": "three", "body": "duplicate:abcd"},
        {"html_url": "four", "body": "Duplicate src/a.py"},
    ]
    assert tracked_links(finding, issues) == ["one", "two"]


def test_failed_online_lookup_never_means_no_open_issues_or_alerts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refused(root: Path, command: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 1, "", "HTTP 403")

    monkeypatch.setattr(health_report, "run", refused)
    issues, status = health_report.open_issues(tmp_path)
    assert issues is None and status.startswith("unavailable")
    assert health_report.advisory_coverage(tmp_path).startswith("unavailable")
    finding = Finding(
        "ui:play:light-phone:sidewaysScroll",
        "ui",
        "P2",
        "player",
        "horizontal overflow",
        ("measurement.json",),
    )
    report = classify_findings([finding], issues)
    assert report["new"] == []
    assert [item["id"] for item in report["unverified"]] == [finding.id]


def test_import_edge_issue_match_uses_exact_directed_edge() -> None:
    finding = Finding(
        "layer:spot64.chess:spot64.api",
        "boundary",
        "P2",
        "maintainer",
        "upward import",
        ("src/spot64/chess.py:3",),
    )
    issues = [
        {"html_url": "one", "body": "Move spot64.chess -> spot64.api to core"},
        {"html_url": "two", "body": "Move spot64.api -> spot64.chess to core"},
        {"html_url": "three", "body": "Move spot64.chess -> spot64.api_extra"},
        {"html_url": "four", "body": "Move other.spot64.chess -> spot64.api"},
        {"html_url": "five", "body": "Move spot64.chess -> spot64.api.detail"},
    ]
    assert tracked_links(finding, issues) == ["one"]


def test_classification_prioritises_accepted_and_merges_picture_evidence(tmp_path: Path) -> None:
    inputs = []
    for filename, overflow in (("first.json", 12), ("second.json", 20)):
        path = tmp_path / filename
        path.write_text(
            json.dumps(
                {
                    "play-light-phone": {"sidewaysScroll": overflow, "smallTargets": ["Move"]},
                }
            )
        )
        findings, _ = visual_findings(path, False)
        inputs.extend(findings)
    accepted = Finding(
        "layer:spot64.chess:spot64.api",
        "boundary",
        "P2",
        "maintainer",
        "upward import",
        ("src/spot64/chess.py:3",),
        "Already accepted",
    )
    tracked_id = "ui:play:light-phone:sidewaysScroll"
    new_id = "ui:play:light-phone:smallTargets"
    issues = [
        {"html_url": "one", "body": tracked_id},
        {"html_url": "two", "body": accepted.id},
    ]
    report = classify_findings([*inputs, accepted], issues)
    assert report["unverified"] == []
    assert [item["id"] for item in report["new"]] == [new_id]
    assert [item["id"] for item in report["tracked"]] == [tracked_id]
    assert [item["id"] for item in report["accepted"]] == [accepted.id]
    assert report["accepted"][0]["open_issues"] == ["two"]
    tracked = report["tracked"][0]
    assert tracked["open_issues"] == ["one"]
    assert {ref for ref in tracked["evidence"] if ref.startswith(str(tmp_path))} == {
        f"{tmp_path / 'first.json'} (play-light-phone)",
        f"{tmp_path / 'second.json'} (play-light-phone)",
    }
    assert len(tracked["observations"]) == 2
    assert "12 horizontal" in tracked["observations"][0]
    assert "20 horizontal" in tracked["observations"][1]
    assert len(report["new"][0]["observations"]) == 1
