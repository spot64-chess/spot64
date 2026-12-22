"""Rebuild the group 25 cases from the annotated-game registry and the reviewed fit."""

import argparse
import csv
import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from io import StringIO
from pathlib import Path
from typing import Any

import chess

from benchmarks.engines.compat import code_provenance, file_sha256
from spot64.explanations.weak_squares import find_weak_square

from .record_positions import config_sha256
from .replay_reviewed_fit import verify_boards

FIT = Path("factor-clusters-v1/signed-score-patterns/half-pawn/big-cluster/four-tests/explore-56")
ASSIGNMENTS = FIT / "assignments.csv"
PACKET = FIT / "motif-map/review/all-groups.html"
SPLIT = Path("coach-experiment-v1/game_split.csv")
INPUT_SHA256 = {
    ASSIGNMENTS: "c3778db9d755a48ac521432d7bf7d47f6644532bd6d8070245d127c75369e2c1",
    PACKET: "38aa0d0f17e98b9d52ea3f0426a280f00307ff2476dd8080a26425ec8d6ecc97",
    SPLIT: "41690f370e9bfcc5ccbad8bbc8e4b471c161403f8cfed50a42631b17824b8294",
    Path("registry.sqlite"): "3242e77fb699e83d71da99d83551682f99f12d43d6286e8e30138d85e6607f75",
}
CASES = Path(__file__).with_name("weak-square-cases.json")
READINGS = Path(__file__).with_name("weak-square-book-readings.tsv")


def check_digest(path: Path, observed: str) -> None:
    if observed != INPUT_SHA256[path]:
        raise ValueError(f"{path} differs from the original group 25 inputs (SHA-256 {observed})")


def pinned_text(root: Path, path: Path) -> str:
    data = (root / path).read_bytes()
    check_digest(path, hashlib.sha256(data).hexdigest())
    return data.decode("utf-8")


def select_positions(
    assignments: dict[str, dict[str, str]],
    games: dict[int, set[int]],
    family_split: dict[int, tuple[int, str]],
    reviewed: set[int],
) -> tuple[list[tuple[dict[str, str], int, int]], Counter[str]]:
    """The selected positions, each with its family and earliest game, and the counts."""
    reviewed_families = {family_split[g][0] for pid in reviewed for g in games[pid]}
    seen = set()
    selected = []
    counts = Counter(reviewed_positions=len(reviewed), reviewed_families=len(reviewed_families))
    for key in sorted(assignments, key=int):
        row = assignments[key]
        if row["component"] != "25":
            continue
        counts["group_25"] += 1
        if row["partition"] not in ("validation", "test"):
            continue
        counts["validation_or_test"] += 1
        pid = int(key)
        memberships = {family_split[g] for g in games.get(pid, ())}
        if len(memberships) != 1:
            counts["ambiguous_or_missing_family"] += 1
            continue
        family, split = memberships.pop()
        if split != row["partition"]:
            raise ValueError(f"Partition differs from the game split for {pid}")
        if family in reviewed_families:
            counts["reviewed_family"] += 1
        elif family in seen:
            counts["later_in_family"] += 1
        else:
            seen.add(family)
            selected.append((row, family, min(games[pid])))
            counts[split] += 1
    return selected, counts


def read_case(
    db: sqlite3.Connection, row: dict[str, str], family: int, game_id: int
) -> dict[str, Any]:
    pid = int(row["position_id"])
    fen, score, uci, san, depth = db.execute(
        """SELECT fen, cp_white, pv_uci, pv_san, depth FROM positions
           JOIN engine ON position_id = positions.id WHERE positions.id = ?""",
        (pid,),
    ).fetchone()
    board = chess.Board(fen)
    if fen != row["fen"] or score != round(100 * float(row["score"])) or depth != 12:
        raise ValueError(f"Assessment differs from fit for {pid}")
    line = uci.split()
    if not line or san != board.variation_san(chess.Move.from_uci(move) for move in line):
        raise ValueError(f"Registry line differs from replay for {pid}")
    evidence = find_weak_square(fen, line, int(row["component"]), score)
    # When two notes touch this board, prefer the move out of it. The note on
    # the incoming move can discuss an entirely different decision.
    note = db.execute(
        """SELECT notes.id, san, before_id, comment, headers, book, title, source_url
           FROM notes JOIN games ON games.id = game_id JOIN books ON slug = book
           WHERE game_id = ? AND (before_id = ? OR after_id = ?)
           ORDER BY before_id != ?, notes.id LIMIT 1""",
        (game_id, pid, pid, pid),
    ).fetchone()
    note_id, attached, before_id, comment, headers, book, title, url = note
    players = json.loads(headers)
    return {
        "id": pid,
        "family": family,
        "partition": row["partition"],
        "game_id": game_id,
        "game": f"{players.get('White', '?')} – {players.get('Black', '?')}",
        "fen": fen,
        "side_to_move": "White" if board.turn else "Black",
        "cp_white": score,
        "pv_uci": uci,
        "pv_san": san,
        "entry_ply": len(evidence.line) if evidence else None,
        "explanation": evidence.explanation() if evidence else None,
        "book": book,
        "title": title,
        "source_url": url,
        "note_id": note_id,
        "attached": attached,
        "relation": "from" if before_id == pid else "into",
        "note": comment,
    }


def evaluate(root: Path) -> dict[str, Any]:
    assignments = {
        r["position_id"]: r for r in csv.DictReader(StringIO(pinned_text(root, ASSIGNMENTS)))
    }
    verify_boards(assignments)
    packet = pinned_text(root, PACKET)
    ids = re.findall(r"Book annotation</b> · Position (\d+)", packet)
    reviewed = set(map(int, ids))
    if len(ids) != 168 or len(reviewed) != 168 or not set(ids) <= assignments.keys():
        raise ValueError("Expected all 168 distinct reviewed positions")
    by_group = Counter(assignments[key]["component"] for key in ids)
    if len(by_group) != 56 or set(by_group.values()) != {3}:
        raise ValueError("Expected three reviewed positions in each of the 56 groups")
    families = {
        int(r["game_id"]): (int(r["group"]), r["split"])
        for r in csv.DictReader(StringIO(pinned_text(root, SPLIT)))
    }
    uri = (root / "registry.sqlite").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        # Hash the same read transaction used below, including committed WAL pages.
        db.execute("BEGIN")
        (engine,) = (
            json.loads(config) for (config,) in db.execute("SELECT config FROM engine_settings")
        )
        check_digest(Path("registry.sqlite"), hashlib.sha256(db.serialize()).hexdigest())
        games: defaultdict[int, set[int]] = defaultdict(set)
        for pid, gid in db.execute(
            "SELECT before_id, game_id FROM notes UNION SELECT after_id, game_id FROM notes"
        ):
            games[pid].add(gid)
        if not reviewed <= games.keys():
            raise ValueError("Missing game for a reviewed position")
        selected, counts = select_positions(assignments, games, families, reviewed)
        if engine["name"].split()[:2] != ["Stockfish", "11"] or engine["multipv"] != 1:
            raise ValueError("Expected single-PV Stockfish 11 registry assessments")
        cases = [read_case(db, *args) for args in selected]
    readings_data = READINGS.read_bytes()
    readings = {
        int(r["note_id"]): (r["judgment"], r["reason"])
        for r in csv.DictReader(StringIO(readings_data.decode("utf-8")), delimiter="\t")
    }
    if set(readings) != {c["note_id"] for c in cases}:
        raise ValueError("Book readings must cover exactly the selected notes")
    for case in cases:
        case["book_judgment"], case["book_reason"] = readings[case["note_id"]]
    counts["matched"] = sum(c["entry_ply"] is not None for c in cases)
    provenance = code_provenance(CASES)
    config = {
        "inputs_sha256": {p.as_posix(): digest for p, digest in INPUT_SHA256.items()},
        "book_readings_sha256": hashlib.sha256(readings_data).hexdigest(),
        "evaluator_sha256": file_sha256(Path(__file__)),
        "detector_sha256": file_sha256(
            Path(__file__).resolve().parents[2] / "src/spot64/explanations/weak_squares.py"
        ),
        "network_sha256": None,  # Stockfish 11 uses classical evaluation.
    }
    provenance.update(config_sha256=config_sha256({**config, "engine": engine}), **config)
    return {"provenance": provenance, "engine": engine, "selection": dict(counts), "cases": cases}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.dataset), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
