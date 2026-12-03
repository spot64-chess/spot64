"""Plan and stamp a Preview build, and write release notes, without writing to GitHub or history."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SHELL = Path("apps/spot64-desktop/src-tauri")
STABLE_VERSION = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
PREVIEW_TAG = re.compile(rf"v({STABLE_VERSION})-preview\.([0-9]{{8}})\.([1-9][0-9]?)")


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
    if config["version"] != base:
        raise ValueError("Preview tag does not match the source Tauri version")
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
        pattern = rf'(?m)(^name = "{name}"\nversion = "){re.escape(base)}("$)'
        content, count = re.subn(pattern, rf"\g<1>{version}\g<2>", path.read_text(encoding="utf-8"))
        if count != 1:
            raise ValueError(f"Expected exactly one {name} version {base} in {relative}")
        changes[path] = content
    for path, content in changes.items():
        path.write_text(content, encoding="utf-8")


def github(path: str, *, paginate: bool = False) -> Any:
    args = ["gh", "api"]
    if paginate:
        args.extend(["--paginate", "--slurp"])
    endpoint = f"repos/{os.environ['GH_REPO']}/{path}"
    return json.loads(subprocess.check_output([*args, endpoint], text=True))


def merged_pr_notes(previous: str | None, head: str) -> str:
    if previous is None:
        pages = github(f"commits?sha={head}&per_page=100", paginate=True)
        commits = [commit for page in pages for commit in page]
    else:
        pages = github(f"compare/{previous}...{head}?per_page=100", paginate=True)
        # A Stable patch release is tagged on its release/X.Y branch, so main has diverged
        # from it; the comparison then lists main's commits since the branch was cut.
        if pages[0]["status"] not in {"ahead", "identical", "diverged"}:
            raise ValueError("Previous release is not an ancestor of main or of its release branch")
        commits = [commit for page in pages for commit in page["commits"]]
    prs: dict[int, str] = {}
    for commit in commits:
        pages = github(f"commits/{commit['sha']}/pulls?per_page=100", paginate=True)
        for page in pages:
            for pr in page:
                if pr["merged_at"] and pr["base"]["ref"] == "main":
                    prs[pr["number"]] = " ".join(pr["title"].splitlines())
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


def plan(mode: str, head: str) -> None:
    pages = github("tags?per_page=100", paginate=True)
    tags = {tag["name"]: tag["commit"]["sha"] for page in pages for tag in page}
    published: list[str] = []
    releases: list[dict[str, Any]] = []
    if mode == "preview":
        pages = github("releases?per_page=100", paginate=True)
        releases = [
            release
            for page in pages
            for release in page
            if not release["draft"] and release["published_at"]
        ]
        published = sorted(
            (
                release["tag_name"]
                for release in releases
                if PREVIEW_TAG.fullmatch(release["tag_name"])
            ),
            key=version_order,
            reverse=True,
        )
        if published and tags[published[0]] == head:
            summary("Preview skipped: main has not changed since the last Preview build.")
            return
        for workflow, name in (("ci.yml", "CI"), ("desktop.yml", "Desktop")):
            runs = github(f"actions/workflows/{workflow}/runs?head_sha={head}&per_page=1")[
                "workflow_runs"
            ]
            if not runs or runs[0]["conclusion"] != "success":
                summary(f"Preview skipped: the latest {name} run for {head} has not succeeded.")
                return
    config = json.loads((ROOT / SHELL / "tauri.conf.json").read_text(encoding="utf-8"))
    if mode == "preview" and f"v{config['version']}" in tags:
        # A candidate or Stable release already owns this version; publication waits for the bump.
        summary(
            f"Preview skipped: v{config['version']} is already released; "
            "main must move to the next version first."
        )
        return
    if mode == "preview" and (candidate := candidate_under_test(releases, published)):
        summary(
            f"Preview skipped: {candidate} is a release candidate under test; "
            "publication resumes when it is promoted to Stable."
        )
        return
    tag = next_tag(config["version"], list(tags), datetime.now(UTC))
    if mode == "preview":
        stable_tags = [name for name in tags if re.fullmatch(rf"v{STABLE_VERSION}", name)]
        previous = published[0] if published else max(stable_tags, key=version_order, default=None)
        changelog = changelog_notes(
            (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"),
            None,
            previous_stable(releases, config["version"]),
        )
        Path("release-notes.md").write_text(
            changelog + merged_pr_notes(tags[previous] if previous else None, head),
            encoding="utf-8",
        )
    output(tag=tag, ready="true", prune=json.dumps(published[9:]))
    action = "Preview publication" if mode == "preview" else "Preview dry run"
    summary(f"Planned {action}: {tag} at {head}.")


if __name__ == "__main__":
    if sys.argv[1] == "stamp":
        stamp(ROOT, sys.argv[2])
    elif sys.argv[1] == "plan" and sys.argv[2] in {"preview", "preview-dry-run"}:
        plan(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == "notes":
        stable_notes(sys.argv[2])
    else:
        raise ValueError("Usage: preview.py stamp TAG | plan MODE SHA | notes TAG")
