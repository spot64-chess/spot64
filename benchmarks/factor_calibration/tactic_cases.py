"""Record the #228 tactic examples with their board, line, book notes and new explanation."""

import argparse
import csv
import hashlib
import json
import sqlite3
from contextlib import closing
from io import StringIO
from pathlib import Path
from typing import Any

import chess

from benchmarks.engines.compat import code_provenance
from spot64.explanations.group_lines import idea_for_group

from .evaluate_weak_squares import ASSIGNMENTS, INPUT_SHA256, check_digest, pinned_text
from .record_positions import config_sha256

# Four lines where the idea works, from four games, and one where a defence stops it.
CASES = {
    2404: "works",
    12592: "works",
    26497: "works",
    41000: "works",
    6210: "fails",
}


def record(dataset: Path) -> dict[str, Any]:
    groups = {
        int(row["position_id"]): int(row["component"])
        for row in csv.DictReader(StringIO(pinned_text(dataset, ASSIGNMENTS)))
    }
    uri = (dataset / "registry.sqlite").resolve().as_uri() + "?mode=ro"
    cases = []
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")
        check_digest(Path("registry.sqlite"), hashlib.sha256(db.serialize()).hexdigest())
        (engine,) = (
            json.loads(config) for (config,) in db.execute("SELECT config FROM engine_settings")
        )
        for pid, outcome in CASES.items():
            fen, score, uci = db.execute(
                "SELECT p.fen, e.cp_white, e.pv_uci FROM positions p "
                "JOIN engine e ON e.position_id = p.id WHERE p.id = ?",
                (pid,),
            ).fetchone()
            line = uci.split()
            idea = idea_for_group(chess.Board(fen), line, groups[pid], score)
            if idea is None:
                raise ValueError(f"Position {pid} no longer has a group explanation")
            notes = [
                {
                    "game": json.loads(headers),
                    "move": san,
                    "at": "before this position" if after == pid else "on the move from here",
                    "note": comment,
                }
                for san, after, comment, headers in db.execute(
                    "SELECT n.san, n.after_id, n.comment, g.headers FROM notes n "
                    "JOIN games g ON g.id = n.game_id "
                    "WHERE (n.before_id = ? OR n.after_id = ?) AND n.comment <> '' "
                    "ORDER BY n.game_id, n.ply",
                    (pid, pid),
                )
            ]
            cases.append(
                {
                    "position": pid,
                    "group": groups[pid],
                    "outcome": outcome,
                    "fen": fen,
                    "cp_white": score,
                    "pv": line,
                    "pv_san": chess.Board(fen).variation_san(
                        [chess.Move.from_uci(u) for u in line]
                    ),
                    "evidence": list(idea.line),
                    "explanation": idea.explanation(),
                    "book_notes": [
                        {
                            "white": n["game"].get("White"),
                            "black": n["game"].get("Black"),
                            "event": n["game"].get("Event"),
                            "date": n["game"].get("Date"),
                            "annotator": n["game"].get("Annotator"),
                            "move": n["move"],
                            "at": n["at"],
                            "note": n["note"],
                        }
                        for n in notes
                    ],
                }
            )
    # The same input, engine and configuration digests as the coverage replay.
    config = {
        "inputs_sha256": {path.as_posix(): digest for path, digest in INPUT_SHA256.items()},
        "engine": engine,
        "network_sha256": None,
        "evidence_plies": 12,
    }
    output = Path(__file__).with_name("group-tactic-cases.json")
    return {
        "provenance": {**code_provenance(output), **config, "config_sha256": config_sha256(config)},
        "cases": cases,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    args = parser.parse_args()
    print(json.dumps(record(args.dataset), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
