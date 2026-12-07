"""Render release notes from exact Git snapshots, never the working tree.

Fragments stay in the tree after publication; their names identify changes.
Use ``stable-section PREVIOUS HEAD VERSION DATE`` before editing CHANGELOG.md
for a Stable release (use ``-`` for PREVIOUS for the first release).
"""

from __future__ import annotations

import argparse
import re
import subprocess
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATEGORIES = ("Added", "Changed", "Deprecated", "Removed", "Fixed", "Security")


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, check=check)


def _shallow(root: Path) -> bool:
    return _git(root, "rev-parse", "--is-shallow-repository").stdout.strip() == b"true"


def _commit(root: Path, sha: str, *, fetch_missing: bool = False) -> None:
    if not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", sha):
        raise ValueError(f"Expected an exact commit SHA, got {sha}")
    if _git(root, "cat-file", "-t", sha, check=False).stdout.strip() == b"commit":
        return
    if fetch_missing and _shallow(root):
        _git(root, "fetch", "--no-tags", "--no-write-fetch-head", "origin", sha)
        if _git(root, "cat-file", "-t", sha, check=False).stdout.strip() == b"commit":
            return
    raise ValueError(f"Commit not available: {sha}")


def _tree(root: Path, sha: str, path: str) -> dict[str, str]:
    blobs: dict[str, str] = {}
    for row in _git(root, "ls-tree", "-rz", sha, "--", path).stdout.split(b"\0"):
        if not row:
            continue
        metadata, name = row.decode("utf-8").split("\t", 1)
        mode, kind, oid = metadata.split()
        if not name.endswith(".md"):
            continue
        if path == "changelog.d" and "/" in name.removeprefix("changelog.d/"):
            raise ValueError(f"Expected a direct change fragment: {name}")
        if mode != "100644" or kind != "blob":
            raise ValueError(f"Expected a regular Markdown file: {name} at {sha}")
        blobs[name] = oid
    return blobs


def _blob(root: Path, oid: str) -> str:
    return _git(root, "cat-file", "blob", oid).stdout.decode("utf-8")


def _fragment(root: Path, name: str, oid: str) -> tuple[str, str]:
    lines = [line for line in _blob(root, oid).splitlines() if line.strip()]
    if (
        len(lines) != 2
        or not lines[0].startswith("### ")
        or lines[0][4:] not in CATEGORIES
        or not lines[1].startswith("- ")
        or not lines[1][2:].strip()
    ):
        raise ValueError(
            f"Invalid change fragment {name}: expected a change type heading and one bullet"
        )
    return lines[0][4:], lines[1].rstrip()


def _legacy(root: Path, sha: str) -> list[tuple[str, str]]:
    oid = _tree(root, sha, "CHANGELOG.md").get("CHANGELOG.md")
    if oid is None:
        return []
    category = ""
    entries = []
    for line in _blob(root, oid).splitlines():
        if line.startswith("### "):
            category = line[4:].strip()
        elif line.startswith("## "):
            category = ""
        elif line.startswith("- ") and category:
            entries.append((category, line.rstrip()))
    return entries


def _validate_fragments(
    root: Path, previous: str, head: str, old: dict[str, str], new: dict[str, str]
) -> None:
    for name in sorted(old.keys() & new.keys()):
        if old[name] != new[name]:
            raise ValueError(f"Immutable change fragment modified: {name}")
    # A previous release on another branch can contain changes never made on
    # this branch. Only a fragment present at a common ancestor may have
    # been removed from the target, or changed there while absent in old.
    base = _git(root, "merge-base", "--all", previous, head, check=False)
    if base.returncode == 1 and _shallow(root):
        if old.keys() - new.keys():
            raise ValueError(
                "Cannot validate fragment deletion with incomplete Git history; use a full checkout"
            )
        return
    if base.returncode not in (0, 1):
        base.check_returncode()
    for sha in base.stdout.decode().splitlines():
        for name, oid in _tree(root, sha, "changelog.d").items():
            if name not in new:
                raise ValueError(f"Immutable change fragment deleted: {name}")
            if new[name] != oid:
                raise ValueError(f"Immutable change fragment modified: {name}")


def range_notes(root: Path, previous: str | None, head: str) -> str:
    """Return grouped Markdown for changes in head not published at previous.

    Commits may be divergent; use a full checkout to validate fragment deletions.
    Fetch a missing previous SHA from origin only in a shallow checkout.
    Empty deltas return an empty string; nonempty results end in a newline.
    """
    _commit(root, head)
    if previous is not None:
        _commit(root, previous, fetch_missing=True)
    new = _tree(root, head, "changelog.d")
    old = _tree(root, previous, "changelog.d") if previous is not None else {}
    if previous is not None:
        _validate_fragments(root, previous, head, old, new)

    fragments = {name: _fragment(root, name, oid) for name, oid in new.items()}
    # Fragments may also have been written into a Stable's permanent history.
    # Treat that rendering as the same change, not a new legacy bullet.
    seen = {line for _, line in fragments.values()}
    if previous is not None:
        seen.update(line for _, line in _legacy(root, previous))
        seen.update(_fragment(root, name, old[name])[1] for name in old.keys() - new.keys())

    groups: dict[str, list[str]] = defaultdict(list)
    for category, line in _legacy(root, head):
        if line not in seen:
            groups[category].append(line)
            seen.add(line)
    for name in sorted(new.keys() - old.keys()):
        category, line = fragments[name]
        groups[category].append(line)

    headings = [*CATEGORIES, *(category for category in groups if category not in CATEGORIES)]
    sections = [
        f"### {category}\n\n" + "\n".join(groups[category])
        for category in headings
        if groups.get(category)
    ]
    return "\n\n".join(sections) + "\n" if sections else ""


def stable_section(
    root: Path, previous: str | None, head: str, version: str, release_date: str
) -> str:
    """Prepare a permanent Stable section for manual insertion into CHANGELOG.md."""
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", version):
        raise ValueError(f"Expected a Stable version, got {version}")
    if date.fromisoformat(release_date).isoformat() != release_date:
        raise ValueError(f"Expected an ISO date, got {release_date}")
    notes = range_notes(root, previous, head)
    heading = f"## [{version}] - {release_date}\n"
    return heading + "\n" + notes if notes else heading


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=ROOT, help="Git checkout (defaults to this repository)"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("range", "stable-section"):
        help_text = "Render notes" if command == "range" else "Render permanent CHANGELOG.md entry"
        sub = commands.add_parser(command, help=help_text)
        sub.add_argument("previous", help="Exact previous release SHA, or - for first release")
        sub.add_argument("head", help="Exact target commit SHA")
        if command == "stable-section":
            sub.add_argument("version", help="Stable version (without v prefix)")
            sub.add_argument("date", help="Release date as YYYY-MM-DD")
    args = parser.parse_args()
    previous = None if args.previous == "-" else args.previous
    notes = (
        stable_section(args.root, previous, args.head, args.version, args.date)
        if args.command == "stable-section"
        else range_notes(args.root, previous, args.head)
    )
    print(notes, end="")


if __name__ == "__main__":
    main()
