#!/usr/bin/env python3
"""Read-only, advisory observations from the checkout and supplied CI evidence."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tomllib
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import grimp

ROOT = Path(__file__).resolve().parents[1]
REPO = "spot64-chess/spot64"
PROJECTS = ("light-desktop", "light-phone", "dark-desktop", "dark-phone")
LAYER_DOC = "docs/system-design.md#package-layers"
UI_DOC = "docs/ui-standard.md#layout"


@dataclass(frozen=True)
class Finding:
    id: str
    category: str
    priority: str
    impact: str
    message: str
    evidence: tuple[str, ...]
    accepted: str | None = None


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def line_ref(root: Path, path: Path, needle: str) -> str:
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if needle in line:
            return f"{path.relative_to(root)}:{number}"
    return str(path.relative_to(root))


def run(root: Path, command: list[str]) -> subprocess.CompletedProcess[str] | None:
    if shutil.which(command[0]) is None:
        return None
    try:
        return subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None


def module_path(root: Path, module: str) -> Path:
    base = root / "src" / module.replace(".", "/")
    return base / "__init__.py" if base.is_dir() else base.with_suffix(".py")


def accepted_layer_reason(root: Path) -> str:
    """Use the existing gate's exact edge list, never a second copy of its exceptions."""
    policy = root / "scripts/health_report_allowlist.toml"
    reason = tomllib.loads(policy.read_text(encoding="utf-8"))["layer_exceptions"]["reason"]
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("Missing reason for existing layer exceptions")
    return reason


def layer_findings(root: Path, graph: grimp.ImportGraph) -> list[Finding]:
    config_path = root / "pyproject.toml"
    config = tomllib.loads(config_path.read_text(encoding="utf-8"))
    contract = next(c for c in config["tool"]["importlinter"]["contracts"] if c["type"] == "layers")
    levels = {
        name.strip().strip("()"): level
        for level, row in enumerate(contract["layers"])
        for name in row.split(":")
    }
    ignored = set(contract.get("ignore_imports", []))
    reason = accepted_layer_reason(root)
    findings = []
    cross_component: dict[tuple[str, str], list[str]] = defaultdict(list)
    for importer in sorted(graph.modules):
        source = importer.split(".")[1:2]
        if not source:
            continue
        if source[0] not in levels:
            if importer == f"spot64.{source[0]}":
                findings.append(
                    Finding(
                        f"layer:unclassified:{importer}",
                        "boundary",
                        "P2",
                        "maintainer",
                        "Top-level module is not classified in the exhaustive layer contract.",
                        (str(module_path(root, importer).relative_to(root)), LAYER_DOC),
                    )
                )
            continue
        for imported in sorted(graph.find_modules_directly_imported_by(importer)):
            target = imported.split(".")[1:2]
            if not target or target[0] not in levels or source == target:
                continue
            path = module_path(root, importer).relative_to(root)
            refs = tuple(
                f"{path}:{item['line_number']}"
                for item in graph.get_import_details(importer=importer, imported=imported)
            )
            if levels[source[0]] == levels[target[0]]:
                cross_component[source[0], target[0]].extend(refs)
                continue
            if levels[source[0]] < levels[target[0]]:
                continue
            edge = f"{importer} -> {imported}"
            accepted = None
            if edge in ignored:
                ref = line_ref(root, config_path, edge)
                refs += (ref,)
                accepted = reason
            findings.append(
                Finding(
                    f"layer:{importer}:{imported}",
                    "boundary",
                    "P2",
                    "maintainer",
                    f"{importer} depends on higher layer {imported}; changes can propagate uphill.",
                    (*refs, LAYER_DOC),
                    accepted,
                )
            )
    for (source_name, target_name), forward in sorted(cross_component.items()):
        reverse = cross_component.get((target_name, source_name))
        if source_name < target_name and reverse:
            findings.append(
                Finding(
                    f"coupling:{source_name}:{target_name}",
                    "coupling",
                    "P3",
                    "maintainer",
                    f"{source_name} and {target_name} import across both directions "
                    "within their shared layer; review their independent change boundaries.",
                    tuple(sorted(set(forward + reverse))) + (LAYER_DOC,),
                )
            )
    return findings


def duplicate_findings(root: Path) -> list[Finding]:
    # Exact structural matches only: no guesses based on names, whitespace or similar code.
    groups: dict[tuple[int, str], list[tuple[str, str, int, int]]] = defaultdict(list)
    for path in sorted((root / "src/spot64").rglob("*.py")):
        if "migrations" in path.relative_to(root).parts:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            body = ast.Module(body=node.body, type_ignores=[])
            end = node.end_lineno or node.lineno
            size = sum(1 for _ in ast.walk(body))
            if end - node.lineno < 5 or size < 25:
                continue
            digest = hashlib.sha256(ast.dump(body).encode()).hexdigest()
            groups[-size, digest].append((str(path.relative_to(root)), node.name, node.lineno, end))
    findings = []
    reported: list[list[tuple[str, str, int, int]]] = []
    for (_, digest), matches in sorted(groups.items()):
        if len({path for path, _, _, _ in matches}) < 2:
            continue
        # Report the containing duplicate once. Keep a nested duplicate when it also
        # has independent occurrences outside that group of containing functions.
        if any(
            all(
                any(
                    p == path and outer_start < start and end <= outer_end
                    for p, _, outer_start, outer_end in outer
                )
                for path, _, start, end in matches
            )
            for outer in reported
        ):
            continue
        reported.append(matches)
        findings.append(
            Finding(
                f"duplicate:{digest[:16]}",
                "duplication",
                "P3",
                "maintainer",
                "Identical Python function bodies in separate files; "
                "consider whether changes must stay in sync.",
                tuple(f"{path}:{line} ({name})" for path, name, line, _ in matches),
            )
        )
    return findings


def pnpm_importers(text: str) -> dict[str, dict[str, dict[str, str]]]:
    """Read only the generated v9 importer/specifier records, not arbitrary YAML."""
    if not re.search(r"^lockfileVersion: ['\"]?9\.0['\"]?$", text, re.M):
        raise ValueError("unsupported pnpm lockfile format")
    block = text.partition("\nimporters:\n")[2].partition("\npackages:\n")[0]
    if not block:
        raise ValueError("importers missing")
    entries: dict[str, dict[str, dict[str, str]]] = {}
    project = section = dependency = ""
    for line in block.splitlines():
        match = re.fullmatch(r"( {2}| {4}| {6})(\S.*):", line)
        if match:
            key = match[2].strip("'\"")
            if len(match[1]) == 2:
                project = key
                entries[project] = {}
            elif len(match[1]) == 4:
                section = key
                entries[project][section] = {}
            else:
                dependency = key
        elif line.startswith("        specifier: "):
            entries[project][section][dependency] = line.split(": ", 1)[1].strip("'\"")
    return entries


def lock_findings(root: Path) -> tuple[list[Finding], dict[str, str]]:
    findings: list[Finding] = []
    coverage: dict[str, str] = {}
    for relative in ("uv.lock", "apps/spot64-desktop/src-tauri/Cargo.lock"):
        try:
            packages = tomllib.loads((root / relative).read_text(encoding="utf-8"))["package"]
            coverage[relative] = f"{len(packages)} locked package records (not an advisory scan)"
        except (OSError, ValueError, KeyError):
            coverage[relative] = "unavailable: lockfile inventory"
            findings.append(
                Finding(
                    f"lock:{relative}",
                    "dependency",
                    "P2",
                    "maintainer",
                    "Lockfile is missing or unreadable.",
                    (relative,),
                )
            )
    relative = "pnpm-lock.yaml"
    try:
        text = (root / relative).read_text(encoding="utf-8")
        importers = pnpm_importers(text)
        for workspace in sorted((root / "apps").glob("*/package.json")):
            project = str(workspace.parent.relative_to(root))
            manifest = read_json(workspace)
            for section in ("dependencies", "devDependencies", "optionalDependencies"):
                expected = manifest.get(section, {})
                locked = importers.get(project, {}).get(section, {})
                for name in sorted(expected.keys() | locked.keys()):
                    if expected.get(name) != locked.get(name):
                        findings.append(
                            Finding(
                                f"lock:pnpm:{project}:{section}:{name}",
                                "dependency",
                                "P2",
                                "maintainer",
                                f"Manifest and root lock disagree for {name} ({section}).",
                                (line_ref(root, workspace, f'"{name}"'), relative),
                            )
                        )
        coverage[relative] = f"Checked direct dependency specifiers for {len(importers)} importers"
    except (OSError, ValueError, KeyError, TypeError):
        coverage[relative] = "unavailable: cannot read workspace manifests/importers"
    return findings, coverage


def measurement_findings(
    screen: str, project: str, raw: dict[str, Any], evidence: str
) -> list[Finding]:
    findings = []
    for field, label, priority in (
        ("sidewaysScroll", "horizontal overflow pixels", "P2"),
        ("smallTargets", "controls below the picture probe's 24px target size", "P3"),
        ("lowContrast", "CSS low-contrast candidates (not verified WCAG failures)", "P2"),
    ):
        value = raw.get(field)
        if field != "sidewaysScroll" and isinstance(value, list):
            value = len(value)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
            findings.append(
                Finding(
                    f"ui:{screen}:{project}:{field}",
                    "ui",
                    priority,
                    "player",
                    f"{screen} ({project}): {value} {label} observed; inspect the capture.",
                    (evidence, "apps/spot64-web/tests/design/photo.ts", UI_DOC),
                )
            )
    return findings


def visual_findings(path: Path, visual: bool) -> tuple[list[Finding], str]:
    findings: list[Finding] = []
    measured = 0
    try:
        data = read_json(path)
        if visual:
            # Only measured head observations with the producer's exact-artifact provenance.
            for row in data["rows"]:
                project, screen = row["project"], row["screen"]
                item = data["head"]["projects"][project]
                raw = row.get("afterMeasurement")
                if (
                    project not in PROJECTS
                    or not item["available"]
                    or item["checkout"] != data["head"]["commit"]
                    or not item.get("artifact")
                    or not isinstance(raw, dict)
                ):
                    continue
                measured += 1
                findings.extend(
                    measurement_findings(
                        screen,
                        project,
                        raw,
                        f"{item['artifact']} ({screen}; {data['head']['commit']})",
                    )
                )
        else:
            for name, raw in sorted(data.items()):
                for project in PROJECTS:
                    suffix = f"-{project}"
                    if name.endswith(suffix) and isinstance(raw, dict):
                        measured += 1
                        findings.extend(
                            measurement_findings(
                                name[: -len(suffix)], project, raw, f"{path} ({name})"
                            )
                        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return [], f"unavailable: invalid or unreadable input {path}"
    return findings, (
        f"{measured} measurements from {path} (partial picture probe; "
        f"{'report head ' + data['head']['commit'] if visual else 'unverified provenance'})"
        if measured
        else f"unavailable: no usable measurements in {path}"
    )


def open_issues(root: Path) -> tuple[list[dict[str, Any]] | None, str]:
    result = run(
        root, ["gh", "api", "--paginate", "--slurp", f"repos/{REPO}/issues?state=open&per_page=100"]
    )
    if result is None or result.returncode:
        return None, "unavailable: read-only gh lookup failed"
    try:
        pages = json.loads(result.stdout)
        if not isinstance(pages, list) or any(not isinstance(page, list) for page in pages):
            raise ValueError("Invalid issue pages")
        issues = [item for page in pages for item in page if "pull_request" not in item]
        if any(
            not isinstance(item, dict) or not isinstance(item.get("html_url"), str)
            for item in issues
        ):
            raise ValueError("Invalid issue records")
        return issues, f"{len(issues)} open issues examined"
    except (ValueError, TypeError, KeyError):
        return None, "unavailable: invalid issue response"


def advisory_coverage(root: Path) -> str:
    """Optional online count only: GitHub's repository alert view is not a local scan."""
    result = run(
        root,
        ["gh", "api", "--paginate", "--slurp", f"repos/{REPO}/dependabot/alerts?state=open"],
    )
    if result is None or result.returncode:
        return "unavailable: read-only repository advisory lookup failed or is not authorised"
    try:
        pages = json.loads(result.stdout)
        if not isinstance(pages, list) or any(not isinstance(page, list) for page in pages):
            raise ValueError("Invalid advisory response")
        return (
            f"{sum(len(page) for page in pages)} open repository alerts (online; not aligned "
            f"to checkout): https://github.com/{REPO}/security/dependabot"
        )
    except (ValueError, TypeError):
        return "unavailable: invalid repository advisory response"


def tracked_links(finding: Finding, issues: list[dict[str, Any]]) -> list[str]:
    # Exact stable IDs or the complete cross-file evidence for a duplicate. Never
    # infer tracking from one broadly related ticket or a single common filename.
    marker = re.compile(rf"(?<![\w:.-]){re.escape(finding.id)}(?![\w:.-])")
    duplicate_sites = (
        {ref.partition(":")[0] for ref in finding.evidence}
        if finding.category == "duplication"
        else set()
    )
    edge = ""
    if finding.category == "boundary" and finding.id.count(":") == 2:
        _, importer, imported = finding.id.split(":")
        if importer.startswith("spot64.") and imported.startswith("spot64."):
            edge = f"{importer} -> {imported}"

    def matches(issue: dict[str, Any]) -> bool:
        text = f"{issue.get('title', '')}\n{issue.get('body') or ''}"
        return (
            bool(marker.search(text))
            or bool(edge and re.search(rf"(?<![\w.]){re.escape(edge)}(?![\w.])", text))
            or (
                len(duplicate_sites) > 1
                and all(path in text for path in duplicate_sites)
                and "duplicat" in text.lower()
            )
        )

    return sorted({str(issue["html_url"]) for issue in issues if matches(issue)})


def classify_findings(
    findings: list[Finding],
    issues: list[dict[str, Any]] | None,
) -> dict[str, list[dict[str, Any]]]:
    data: dict[str, list[dict[str, Any]]] = {
        "new": [],
        "unverified": [],
        "tracked": [],
        "accepted": [],
    }
    # Merge repeated evidence from overlapping picture inputs; preserve each evidence link.
    for finding in sorted(findings, key=lambda item: (item.priority, item.id)):
        links = tracked_links(finding, issues) if issues is not None else []
        group = (
            "accepted"
            if finding.accepted
            else "tracked"
            if links
            else ("new" if issues is not None else "unverified")
        )
        existing = next((item for item in data[group] if item["id"] == finding.id), None)
        if existing:
            existing["evidence"] = sorted(set(existing["evidence"]) | set(finding.evidence))
            if finding.message not in existing["observations"]:
                existing["observations"].append(finding.message)
        else:
            data[group].append(
                {**asdict(finding), "open_issues": links, "observations": [finding.message]}
            )
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--issues", action="store_true", help="Opt in to read-only gh open-issue lookup"
    )
    parser.add_argument(
        "--advisories",
        action="store_true",
        help="Opt in to an online, read-only GitHub repository advisory count",
    )
    parser.add_argument("--visual-report", type=Path, help="Existing visual-report.mjs report.json")
    parser.add_argument(
        "--measurements",
        type=Path,
        action="append",
        default=[],
        help="Existing picture measurements.json (repeatable; unverified provenance)",
    )
    args = parser.parse_args()
    coverage = {
        "CI reliability": "unavailable: #260 input not delivered",
        "Live dependency advisories": "unavailable: not queried (offline analysis)",
    }
    if args.advisories:
        coverage["Live dependency advisories"] = advisory_coverage(ROOT)
    findings = layer_findings(ROOT, grimp.build_graph("spot64", cache_dir=None))
    findings.extend(duplicate_findings(ROOT))
    dependencies, dep_coverage = lock_findings(ROOT)
    findings.extend(dependencies)
    coverage.update(dep_coverage)
    for title, command, evidence in (
        ("Import-linter", ["lint-imports", "--no-cache", "--no-logo"], "pyproject.toml"),
        (
            "Required notices",
            [sys.executable, "scripts/check_licenses.py"],
            "THIRD_PARTY_NOTICES.md",
        ),
        ("Python lock freshness", ["uv", "lock", "--offline", "--check"], "uv.lock"),
    ):
        result = run(ROOT, command)
        if result is None:
            coverage[title] = "unavailable: tool missing or timed out"
        else:
            coverage[title] = "passed" if result.returncode == 0 else "check did not pass"
            if result.returncode:
                findings.append(
                    Finding(
                        f"check:{title}",
                        "dependency" if title != "Import-linter" else "boundary",
                        "P2",
                        "maintainer",
                        (result.stdout + result.stderr).strip(),
                        (evidence,),
                    )
                )
    coverage["UI"] = "unavailable: no picture measurements or visual report supplied"
    sources = [(path, False) for path in args.measurements]
    if args.visual_report:
        sources.append((args.visual_report, True))
    for path, visual in sources:
        observations, status = visual_findings(path, visual)
        coverage[f"UI: {path}"] = status
        findings.extend(observations)
    if sources:
        del coverage["UI"]
    issues, coverage["Open issues"] = (
        open_issues(ROOT)
        if args.issues
        else (None, "unavailable: offline (use --issues to opt in)")
    )
    data = {"advisory": True, "coverage": coverage, **classify_findings(findings, issues)}
    print(json.dumps(data, indent=2, sort_keys=True))
    return 0  # Never a gate; findings do not change CI, the checkout or issues.


if __name__ == "__main__":
    raise SystemExit(main())
