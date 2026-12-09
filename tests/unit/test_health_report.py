"""Exercise evidence classification without accessing GitHub or running CI."""

import json
import subprocess
from pathlib import Path

import grimp
import pytest

from scripts import health_report
from scripts.health_report import (
    Finding,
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
        'layers = ["api", "chess : learning"]\n'
        'ignore_imports = ["spot64.chess -> spot64.api"]\n'
    )
    graph = grimp.ImportGraph()
    for source, target, line in (
        ("chess", "api", 3),
        ("learning", "api", 7),
        ("api", "learning", 8),
        ("chess", "learning", 4),
        ("learning", "chess", 9),
    ):
        graph.add_import(
            importer=f"spot64.{source}",
            imported=f"spot64.{target}",
            line_number=line,
            line_contents=f"import spot64.{target}",
        )
    findings = {item.id: item for item in layer_findings(tmp_path, graph)}
    assert set(findings) == {
        "layer:spot64.chess:spot64.api",
        "layer:spot64.learning:spot64.api",
        "coupling:chess:learning",
    }
    assert findings["layer:spot64.chess:spot64.api"].accepted == "Previously recorded debt"
    new = findings["layer:spot64.learning:spot64.api"]
    assert new.accepted is None and "src/spot64/learning.py:7" in new.evidence
    assert set(findings["coupling:chess:learning"].evidence[:2]) == {
        "src/spot64/chess.py:4",
        "src/spot64/learning.py:9",
    }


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
    ]
    assert tracked_links(finding, issues) == ["one"]
