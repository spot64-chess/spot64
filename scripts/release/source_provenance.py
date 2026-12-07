"""Bind verified release artifacts to the selected build commit and immutable release tag."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path
from typing import Any

import preview

REPO = "spot64-chess/spot64"
SIGNER = f"{REPO}/.github/workflows/release.yml"
PREDICATE_TYPE = f"https://github.com/{REPO}/attestations/build-source/v1"


def predicate(sha: str, tag: str) -> dict[str, str]:
    """Use the selected checkout's SHA, never the workflow trigger's SHA."""
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Expected a full build commit SHA")
    preview.version_order(tag)
    return {"sourceCommit": sha, "releaseTag": tag}


def require_source(results: list[dict[str, Any]], sha: str, tag: str) -> None:
    """Check the claim only after gh has verified the artifact and signer."""
    expected = predicate(sha, tag)
    for result in results:
        statement = result["verificationResult"]["statement"]
        if statement["predicateType"] == PREDICATE_TYPE and statement["predicate"] == expected:
            return
    raise ValueError(f"No verified build-source attestation matches {tag} at {sha}")


def verify(artifact: Path, tag: str) -> None:
    preview.version_order(tag)
    # Resolve the actual tag, peeling annotated tags and excluding similarly named branches.
    sha = subprocess.check_output(
        ["git", "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}"],
        cwd=preview.ROOT,
        text=True,
    ).strip()
    result = subprocess.check_output(
        [
            "gh",
            "attestation",
            "verify",
            "--repo",
            REPO,
            "--signer-workflow",
            SIGNER,
            "--predicate-type",
            PREDICATE_TYPE,
            "--format",
            "json",
            "--",
            str(artifact),
        ],
        text=True,
    )
    require_source(json.loads(result), sha, tag)
    print(f"Verified build source: {tag} at {sha}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("predicate", help="Generate the claim for a selected build")
    build.add_argument("sha")
    build.add_argument("tag")
    check = commands.add_parser("verify", help="Verify an artifact against its fetched release tag")
    check.add_argument("artifact", type=Path)
    check.add_argument("tag")
    args = parser.parse_args()
    if args.command == "predicate":
        print(json.dumps(predicate(args.sha, args.tag), separators=(",", ":")))
    else:
        verify(args.artifact, args.tag)


if __name__ == "__main__":
    main()
