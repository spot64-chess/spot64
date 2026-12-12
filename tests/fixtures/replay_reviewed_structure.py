"""Replay issue 222 against the local archive. Pass the classic-chess-annotated directory.

Example: uv run python tests/fixtures/replay_reviewed_structure.py /path/to/classic-chess-annotated
"""

import argparse
import csv
import hashlib
import json
import re
import sqlite3
import subprocess
from collections import Counter, defaultdict
from contextlib import closing
from io import StringIO
from pathlib import Path

import chess

from spot64.explanations.reviewed_structure import GROUPS, find
from tests.fixtures.reviewed_wording import recorded_wording

FIT = "factor-clusters-v1/signed-score-patterns/half-pawn/big-cluster/four-tests/explore-56"
ASSIGNMENTS = f"{FIT}/assignments.csv"
PACKET = f"{FIT}/motif-map/review/all-groups.html"
SPLIT = "coach-experiment-v1/game_split.csv"
REGISTRY = "registry.sqlite"
INPUT_SHA256 = {
    ASSIGNMENTS: "c3778db9d755a48ac521432d7bf7d47f6644532bd6d8070245d127c75369e2c1",
    SPLIT: "41690f370e9bfcc5ccbad8bbc8e4b471c161403f8cfed50a42631b17824b8294",
    REGISTRY: "3242e77fb699e83d71da99d83551682f99f12d43d6286e8e30138d85e6607f75",
    PACKET: "38aa0d0f17e98b9d52ea3f0426a280f00307ff2476dd8080a26425ec8d6ecc97",
}
DISPLAY_PLIES = 12


def verify_input(name: str, data: bytes) -> None:
    digest = hashlib.sha256(data).hexdigest()
    if digest != INPUT_SHA256[name]:
        raise ValueError(f"{name}: expected SHA-256 {INPUT_SHA256[name]}, got {digest}")


def pinned_text(root: Path, name: str) -> str:
    data = (root / name).read_bytes()
    verify_input(name, data)
    return data.decode("utf-8")


def replay(root: Path) -> None:
    assignments = pinned_text(root, ASSIGNMENTS)
    split = pinned_text(root, SPLIT)
    packet = pinned_text(root, PACKET)
    reviewed = set(map(int, re.findall(r"Book annotation</b> · Position (\d+)", packet)))
    fixture = Path(__file__).with_name("reviewed_structure.json")
    examples = {r["position_id"]: r for r in json.loads(fixture.read_text())}
    families = {int(r["game_id"]): int(r["group"]) for r in csv.DictReader(StringIO(split))}
    hits = Counter()
    total = Counter()
    reviewed_total = reviewed_hits = 0
    seen_families = defaultdict(set)
    hit_families = defaultdict(set)
    with closing(sqlite3.connect(f"{(root / REGISTRY).as_uri()}?mode=ro", uri=True)) as db:
        # Hash the snapshot used for counting, including committed write-ahead log pages.
        db.execute("BEGIN")
        verify_input(REGISTRY, db.serialize())
        ((settings,),) = db.execute("SELECT config FROM engine_settings")
        engine = json.loads(settings)
        games = defaultdict(set)
        for game, pid in db.execute(
            "SELECT game_id, before_id FROM notes UNION SELECT game_id, after_id FROM notes"
        ):
            games[pid].add(game)
        with StringIO(assignments) as stream:
            for row in csv.DictReader(stream):
                group = int(row["component"])
                if group not in GROUPS:
                    continue
                pid = int(row["position_id"])
                fen, score, pv = db.execute(
                    "SELECT p.fen, e.cp_white, e.pv_uci FROM positions p JOIN engine e "
                    "ON e.position_id = p.id WHERE p.id = ? AND e.depth = ?",
                    (pid, engine["depth"]),
                ).fetchone()
                assert fen == row["fen"]
                board = chess.Board(fen)
                snapshots = [board.copy()]
                for move in pv.split():
                    assert board.parse_uci(move) in board.legal_moves
                    board.push_uci(move)
                    if len(snapshots) <= DISPLAY_PLIES:
                        snapshots.append(board.copy())
                result = find(group, snapshots, score)
                total[group] += 1
                hits[group] += result is not None
                if pid in reviewed:
                    reviewed_total += 1
                    reviewed_hits += result is not None

                # Count a family only if all linked games map to the same known family.
                mapped = {families.get(g) for g in games[pid]}
                if len(mapped) == 1 and None not in mapped:
                    seen_families[group].update(mapped)
                    if result:
                        hit_families[group].update(mapped)
                if pid in examples:
                    example = examples.pop(pid)
                    assert (group, fen, score, pv.split()[:DISPLAY_PLIES]) == (
                        example["group"],
                        example["fen"],
                        example["cp_white"],
                        example["pv"].split(),
                    ), pid
                    assert mapped == {example["game_family"]}, pid
                    headers = json.loads(
                        db.execute(
                            "SELECT headers FROM games WHERE id = ?", (min(games[pid]),)
                        ).fetchone()[0]
                    )
                    assert example["game"] == f"{headers['White']} – {headers['Black']}", pid
                    expected = example["expected"]
                    assert recorded_wording(result) == (tuple(expected) if expected else None), pid
    assert not examples, f"Fixture positions absent from archive: {sorted(examples)}"
    repo = Path(__file__).resolve().parents[2]
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
    dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=repo))
    config = json.dumps(
        {
            "groups": sorted(GROUPS),
            "display_plies": DISPLAY_PLIES,
            "inputs_sha256": INPUT_SHA256,
            "engine": engine,
            "network_sha256": None,  # Stockfish 11 uses classical evaluation.
        },
        sort_keys=True,
    )
    digest = hashlib.sha256(config.encode()).hexdigest()
    print(f"Spot64 {commit}, dirty={dirty}, config SHA-256 {digest}")
    print(config)
    print("Group   Hits   Misses   Positions   Families with hits / examined")
    for group in sorted(GROUPS):
        print(
            f"{group:5} {hits[group]:6} {total[group] - hits[group]:8} {total[group]:11} "
            f"{len(hit_families[group]):12} / {len(seen_families[group])}"
        )
    print(
        f"All {len(GROUPS)} groups: {hits.total()} hits, {total.total() - hits.total()} misses; "
        f"{len(set().union(*hit_families.values()))} of "
        f"{len(set().union(*seen_families.values()))} identified families have a hit."
    )
    print(f"Original review packet: {reviewed_hits} hits, {reviewed_total - reviewed_hits} misses.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    replay(parser.parse_args().archive.resolve())
