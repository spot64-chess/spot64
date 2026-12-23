"""Record more games with knight forks for the blind lesson comparison.

    PYTHONPATH=. uv run python scripts/record_lesson_games.py ARCHIVE RESOURCES WORK

ARCHIVE and RESOURCES are those of ``record_engine_gate.py``, whose source, engine and
settings this uses. WORK keeps one file per game, so an interrupted run goes on where it
stopped. The games are the first ``WANTED`` after the gate's own, in the archive's order,
in which Spot64 finds a knight-fork lesson: docs/evaluation/grounded-wording.md.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import chess.pgn
from record_engine_gate import ROOT, _in_parallel, _save, _search, select_games

from benchmarks.narrator.lesson_comparison import ENGINE, MORE_GAMES, RECORDING, cases
from spot64.learning.evaluation.engine_gate import (
    GAMES,
    candidates,
    digest,
    load,
    load_protocol,
    positions,
    write_recording,
)
from spot64.providers.engine.config import EngineConfig
from spot64.providers.stockfish.pool import PooledStockfishAdapter

# Together with ``src``, everything that decides which games are taken.
CODE = (
    "scripts/record_lesson_games.py",
    "scripts/record_engine_gate.py",
    "scripts/record_diagnosis_reference.py",
    "benchmarks/narrator/lesson_comparison.py",
    "benchmarks/narrator/build_positions.py",
)
FORK = "tactics.fork.knight"
WANTED = 12
# Searched side by side, and only then read in order, so the batch cannot change the choice.
BATCH = 30
LIMIT = 900


def source_commit() -> str:
    """The commit on main that ``src`` equals. Changed sources could pick other games."""

    def git(*arguments: str) -> str:
        return subprocess.check_output(("git", *arguments), cwd=ROOT, text=True).strip()

    base = git("merge-base", "HEAD", "origin/main")
    if git("status", "--porcelain", "--", "src") or git("diff", "--name-only", base, "--", "src"):
        raise SystemExit("src differs from main")
    return base


async def record(archive: Path, resources: Path, work: Path) -> None:
    protocol, gate = load_protocol(), load()[ENGINE]
    outputs = [MORE_GAMES / GAMES, MORE_GAMES / RECORDING.name]
    if any(path.exists() for path in outputs):
        raise SystemExit(f"Refusing to record over {MORE_GAMES}")
    config = EngineConfig(binary_path=str(resources / "stockfish/stockfish"))
    if digest(Path(config.binary_path)) != protocol["engines"][ENGINE]["binary_sha256"]:
        raise SystemExit(f"{config.binary_path} is not the gate's engine")
    first = protocol["selection"]["last_ordinal"] + 1
    run = {
        "source": protocol["source"],
        "qualifier": protocol["selection"]["qualifier"],
        "rule": f"the first {WANTED} games from ordinal {first} with a {FORK} lesson",
        "source_commit": source_commit(),
        "code_sha256": {name: digest(ROOT / name) for name in CODE},
    }
    work.mkdir(parents=True, exist_ok=True)
    if not (work / "run.json").exists():
        _save(work / "run.json", run)
    if json.loads((work / "run.json").read_text(encoding="utf-8")) != run:
        raise SystemExit(f"{work} holds another run")
    selection = {"first_ordinal": first, "last_ordinal": first + LIMIT - 1}
    selected = select_games(archive, protocol | {"selection": protocol["selection"] | selection})
    search = protocol["search"]

    def path(number: int) -> Path:
        return work / f"{first + number}.json"

    def task(number: int) -> Callable[[PooledStockfishAdapter], Awaitable[None]]:
        async def analyse(adapter: PooledStockfishAdapter) -> None:
            board = selected[number].board()
            moves = [board.san_and_push(move) for move in selected[number].mainline_moves()]
            fens, fast, deep = positions(moves), [], {}

            async def lines(fen: str, kind: str) -> list[dict[str, Any]]:
                found, used = await _search(
                    adapter, fen, search[f"{kind}_nodes"], search[f"{kind}_multipv"]
                )
                if used != gate[f"{kind}_config"]:
                    raise ValueError("The engine does not run with the gate's settings")
                return found

            for fen in fens:
                fast.append(await lines(fen, "fast"))
            for candidate in await candidates(moves, fast, gate["fast_config"], protocol):
                index = candidate.move_index
                deep[str(index)] = {
                    "before": await lines(fens[index], "deep"),
                    "after": await lines(fens[index + 1], "deep"),
                }
            site = selected[number].headers["Site"]
            _save(path(number), {"id": site, "moves": moves, "fast": fast, "deep": deep})

        return analyse

    chosen: list[tuple[int, dict[str, Any]]] = []
    settings = {part: gate[part] for part in ("identity", "fast_config", "deep_config")}
    for start in range(0, LIMIT, BATCH):
        numbers = range(start, start + BATCH)
        todo = [task(number) for number in numbers if not path(number).exists()]
        await _in_parallel(config, todo, f"from {first + start}")
        for number in numbers:
            game = json.loads(path(number).read_text(encoding="utf-8"))
            lessons = await cases((), {MORE_GAMES / RECORDING.name: settings | {"games": [game]}})
            if len(chosen) < WANTED and any(lesson.code == FORK for lesson in lessons):
                chosen.append((number, game))
        print(f"{len(chosen)} of {WANTED} games found", flush=True)
        if len(chosen) == WANTED:
            break
    else:
        raise SystemExit(f"Only {len(chosen)} games in {LIMIT}")

    MORE_GAMES.mkdir(exist_ok=True)
    exporter = chess.pgn.StringExporter
    text = "\n\n".join(
        selected[number].accept(exporter(headers=True, variations=False, comments=False))
        for number, _ in chosen
    )
    with outputs[0].open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(text + "\n")
    write_recording(
        outputs[1],
        run
        | settings
        | {"ordinals": [first + number for number, _ in chosen], "games": [g for _, g in chosen]},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("archive", "resources", "work"):
        parser.add_argument(argument, type=Path)
    arguments = parser.parse_args()
    asyncio.run(record(arguments.archive, arguments.resources, arguments.work))
