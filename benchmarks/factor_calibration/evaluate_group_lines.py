"""Replay every assigned position and count when a group can explain a move."""

import argparse
import csv
import hashlib
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from io import StringIO
from pathlib import Path
from typing import Any

import chess

from benchmarks.engines.compat import code_provenance
from spot64.explanations.group_lines import idea_for_group

from .evaluate_weak_squares import (
    ASSIGNMENTS,
    INPUT_SHA256,
    PACKET,
    SPLIT,
    check_digest,
    pinned_text,
)
from .record_positions import config_sha256
from .replay_reviewed_fit import verify_boards


def evaluate(dataset: Path) -> dict[str, Any]:
    assignments = {
        row["position_id"]: row
        for row in csv.DictReader(StringIO(pinned_text(dataset, ASSIGNMENTS)))
    }
    verify_boards(assignments)
    families = {
        int(row["game_id"]): (int(row["group"]), row["split"])
        for row in csv.DictReader(StringIO(pinned_text(dataset, SPLIT)))
    }
    reviewed = set(
        map(int, re.findall(r"Book annotation</b> · Position (\d+)", pinned_text(dataset, PACKET)))
    )
    reports: list[dict[str, Any]] = [
        dict(
            group=g,
            positions=0,
            matched_position_ids=[],
            separate_family_positions=0,
            separate_family_match_ids=[],
            example=None,
        )
        for g in range(56)
    ]
    matched_families: list[set[int]] = [set() for _ in reports]
    separate_families: list[set[int]] = [set() for _ in reports]
    position_families: defaultdict[int, set[tuple[int, str] | None]] = defaultdict(set)
    uri = (dataset / "registry.sqlite").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")
        check_digest(Path("registry.sqlite"), hashlib.sha256(db.serialize()).hexdigest())
        (engine,) = (
            json.loads(config) for (config,) in db.execute("SELECT config FROM engine_settings")
        )
        for pid, gid in db.execute(
            "SELECT before_id, game_id FROM notes UNION SELECT after_id, game_id FROM notes"
        ):
            # Some games in the notes registry never entered the split. Keep
            # their membership unknown, including boards shared with a split game.
            position_families[pid].add(families.get(gid))
        review_families = {
            member[0] for pid in reviewed for member in position_families[pid] if member
        }
        for pid, fen, score, uci in db.execute(
            "SELECT p.id, p.fen, e.cp_white, e.pv_uci FROM positions p "
            "JOIN engine e ON e.position_id = p.id ORDER BY p.id"
        ):
            row = assignments.get(str(pid))
            if row is None:
                continue
            if row["fen"] != fen or round(float(row["score"]) * 100) != score:
                raise ValueError(f"Group assignment and registry disagree for position {pid}")
            group = int(row["component"])
            report = reports[group]
            report["positions"] += 1
            membership = position_families[pid]
            member = next(iter(membership)) if len(membership) == 1 else None
            independent = (
                member is not None
                and member[1] in ("test", "validation")
                and member[0] not in review_families
            )
            report["separate_family_positions"] += int(independent)
            line = uci.split()
            idea = idea_for_group(chess.Board(fen), line, group, score)
            if idea is None:
                continue
            report["matched_position_ids"].append(pid)
            if member is not None:
                matched_families[group].add(member[0])
            if independent and member is not None:
                report["separate_family_match_ids"].append(pid)
                separate_families[group].add(member[0])
            current = report["example"]
            if current is None or (independent and not current["separate_family"]):
                report["example"] = {
                    "position": pid,
                    "fen": fen,
                    "cp_white": score,
                    "pv": line,
                    "separate_family": independent,
                    "evidence": idea.line,
                    "explanation": idea.explanation(),
                }
    for group, report in enumerate(reports):
        report["matched"] = len(report["matched_position_ids"])
        report["separate_family_matches"] = len(report["separate_family_match_ids"])
        report["matched_families"] = len(matched_families[group])
        report["separate_families_matched"] = len(separate_families[group])
    if sum(r["positions"] for r in reports) != len(assignments):
        raise ValueError("Missing assigned positions in registry")
    inputs = {path.as_posix(): digest for path, digest in INPUT_SHA256.items()}
    config = {
        "inputs_sha256": inputs,
        "engine": engine,
        "network_sha256": None,
        "evidence_plies": 12,
    }
    output = Path(__file__).with_name("group-line-coverage.json")
    return {
        "provenance": {**code_provenance(output), **config, "config_sha256": config_sha256(config)},
        "groups": reports,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.dataset), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
