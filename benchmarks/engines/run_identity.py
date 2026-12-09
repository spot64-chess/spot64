"""Run identity for resumable engine benchmarks.

A run manifest, ``<results>.manifest.json``, holds everything a record depends
on: the code commit and dirty state, the run configuration, the profiles and
each engine's executable and resolved network digests. Its digest is the run
id. A resume recomputes the manifest and refuses any difference before it
writes a byte, so one results file never mixes two runs.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def manifest_path(results: Path) -> Path:
    return results.with_name(results.stem + ".manifest.json")


def manifest_id(manifest: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()


def write_or_check_manifest(results: Path, manifest: dict[str, Any]) -> str:
    """The run id; refuse to resume into a run with another manifest."""
    path = manifest_path(results)
    run_id = manifest_id(manifest)
    if path.exists():
        recorded = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(recorded.get("run_id"), str) or not isinstance(
            recorded.get("manifest"), dict
        ):
            raise ValueError(
                f"{results} cannot be resumed: {path.name} records no run identity "
                "(it predates the resume check). Start a new results file."
            )
        # A commit and a dirty flag cannot tell two uncommitted trees apart.
        if recorded["manifest"]["code"]["dirty"] or manifest["code"]["dirty"]:
            raise ValueError(
                f"{results} cannot be resumed: its run or this one started from a tree with "
                "uncommitted changes under src/ or benchmarks/. Commit them and start a new "
                "results file."
            )
        if recorded["run_id"] != run_id:
            changed = sorted(
                key for key in manifest if recorded["manifest"].get(key) != manifest[key]
            )
            raise ValueError(
                f"{results} was recorded by run {recorded['run_id']}; this run is {run_id}. "
                f"Changed: {', '.join(changed)}. Start a new results file."
            )
    elif results.exists() and results.stat().st_size:
        raise ValueError(f"{results} has records but no manifest {path}")
    else:
        path.write_text(
            json.dumps({"run_id": run_id, "manifest": manifest}, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    return run_id


def check_records(results: Path, run_id: str) -> list[dict[str, Any]]:
    """The records of ``results``; refuse a record of another run."""
    if not results.exists():
        return []
    records = [json.loads(line) for line in results.read_text(encoding="utf-8").splitlines()]
    for record in records:
        if record.get("run_id") != run_id:
            raise ValueError(
                f"{results} holds a record of run {record.get('run_id')}, not {run_id}"
            )
    return records
