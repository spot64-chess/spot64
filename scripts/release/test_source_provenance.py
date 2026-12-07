"""A verified workflow-trigger commit is not proof of a gated build's source."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import source_provenance as source

TRIGGER = "a" * 40
SELECTED = "b" * 40
PREVIEW = "v0.7.0-preview.20261208.1"
STABLE = "v0.7.0"


def verified(predicate: dict[str, str], kind: str = source.PREDICATE_TYPE) -> dict[str, Any]:
    # The shape of gh attestation verify --format json, after cryptographic verification.
    return {
        "verificationResult": {
            "statement": {"predicateType": kind, "predicate": predicate},
        },
    }


@pytest.mark.parametrize("tag", [PREVIEW, STABLE])
def test_workflow_claim_uses_selected_commit(tag: str) -> None:
    result = subprocess.check_output(
        [
            sys.executable,
            str(Path(__file__).with_name("source_provenance.py")),
            "predicate",
            SELECTED,
            tag,
        ],
        env={**os.environ, "GITHUB_SHA": TRIGGER},
        text=True,
    )
    claim = json.loads(result)
    assert claim == {"sourceCommit": SELECTED, "releaseTag": tag}
    source.require_source([verified(claim)], SELECTED, tag)
    with pytest.raises(ValueError, match="No verified build-source attestation"):
        source.require_source([verified(claim)], TRIGGER, tag)


@pytest.mark.parametrize(
    "results",
    [
        [],
        [verified({"sourceCommit": TRIGGER, "releaseTag": PREVIEW})],
        [verified({"sourceCommit": SELECTED, "releaseTag": STABLE})],
        [
            verified(
                {"sourceCommit": SELECTED, "releaseTag": PREVIEW}, "https://slsa.dev/provenance/v1"
            )
        ],
    ],
)
def test_wrong_or_missing_claim_fails(results: list[dict[str, Any]]) -> None:
    with pytest.raises(ValueError, match="No verified build-source attestation"):
        source.require_source(results, SELECTED, PREVIEW)


@pytest.mark.parametrize("tag", ["preview", "main", "v0.7.0-preview.20260230.1", ""])
def test_only_immutable_release_tags_are_accepted(tag: str) -> None:
    with pytest.raises(ValueError):
        source.predicate(SELECTED, tag)


@pytest.mark.parametrize("sha", ["", "b" * 7, "z" * 40])
def test_only_full_commit_shas_are_accepted(sha: str) -> None:
    with pytest.raises(ValueError, match="full build commit SHA"):
        source.predicate(sha, STABLE)
