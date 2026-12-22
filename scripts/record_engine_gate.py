"""Record the engine gate: uv run python scripts/record_engine_gate.py ARCHIVE RESOURCES WORK.

ARCHIVE is the compressed Lichess archive the protocol names. RESOURCES is the resources
folder of the release it names (``Spot64.app/Contents/Resources``). WORK keeps one file per
game and engine, so an interrupted run goes on where it stopped and never searches a
position twice. The protocol, the reason for each step and how to read the result are in
docs/evaluation/engine-gate.md.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import subprocess
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import chess.pgn
from record_diagnosis_reference import SHA256, verified_pgn

from spot64.learning.evaluation.engine_gate import (
    DIRECTORY,
    GAMES,
    MANIFEST,
    PROTOCOL,
    Lines,
    candidates,
    digest,
    load_protocol,
    positions,
    recording_name,
    write_recording,
)
from spot64.providers.engine.config import EngineConfig, load_engine_profile
from spot64.providers.stockfish.pool import PooledStockfishAdapter

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ("src/spot64", "scripts", PROTOCOL.relative_to(ROOT).as_posix())
WORKERS = 6


def protocol_commit() -> str:
    """The commit that holds the protocol; refuse a change to anything the run depends on."""
    subprocess.run(["git", "diff", "--exit-code", "HEAD", "--", *FROZEN], cwd=ROOT, check=True)
    untracked = subprocess.check_output(
        ["git", "ls-files", "--others", "--exclude-standard", "--", *FROZEN], cwd=ROOT, text=True
    )
    if untracked:
        raise ValueError(f"Untracked files beside the frozen sources: {untracked}")
    subprocess.run(
        ["git", "merge-base", "--is-ancestor", "HEAD", "origin/main"], cwd=ROOT
    ).check_returncode()
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()


def engine_configs(resources: Path, protocol: dict[str, Any]) -> dict[str, EngineConfig]:
    """The release's engines as an install runs them, refused unless the bytes match."""
    profile = resources / "engines/caissa.toml"
    configs = {
        "stockfish-18": EngineConfig(binary_path=str(resources / "stockfish/stockfish")),
        "caissa-2.0": EngineConfig.from_profile(load_engine_profile(profile)),
    }
    search = protocol["search"]
    for name, config in configs.items():
        expected = protocol["engines"][name]
        if digest(Path(config.binary_path)) != expected["binary_sha256"]:
            raise ValueError(f"{config.binary_path} is not the engine the protocol names")
        if (config.threads, config.hash_size) != (search["threads"], search["hash_mb"]):
            raise ValueError(f"{name} does not run with the protocol's threads and hash")
    if digest(profile) != protocol["engines"]["caissa-2.0"]["profile_sha256"]:
        raise ValueError(f"{profile} is not the profile the protocol names")
    return configs


def exposed_games() -> set[str]:
    """Every Lichess game this repository names anywhere: all earlier samples and fixtures."""
    found = subprocess.run(
        ["git", "grep", "-h", "-o", "-I", "-E", r"lichess\.org/[A-Za-z0-9]{8}"],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    ).stdout
    return {line.rpartition("/")[2] for line in found.splitlines()}


def select_games(archive: Path, protocol: dict[str, Any]) -> list[chess.pgn.Game]:
    if protocol["source"]["sha256"] != SHA256:
        raise ValueError("The protocol names another archive")
    selection = protocol["selection"]
    qualifying: list[chess.pgn.Game] = []
    with verified_pgn(archive) as stream:
        while len(qualifying) < selection["last_ordinal"]:
            game = chess.pgn.read_game(stream)
            if game is None:
                raise ValueError("Not enough qualifying games")
            ratings = [game.headers.get(key, "0") for key in ("WhiteElo", "BlackElo")]
            if (
                all(value.isdecimal() and 600 <= int(value) <= 1600 for value in ratings)
                and not game.errors
                and sum(1 for _ in game.mainline_moves()) >= 20
            ):
                qualifying.append(game)
    ids = [game.headers["Site"].rpartition("/")[2] for game in qualifying]
    if any(re.fullmatch(r"[A-Za-z0-9]{8}", identity) is None for identity in ids):
        raise ValueError("A qualifying game has no Lichess ID")
    exposed = exposed_games()
    selected = ids[selection["first_ordinal"] - 1 :]
    # The first ordinals are the earlier samples: an archive read in another order fails here.
    if not set(ids[:280]) <= exposed or not set(ids[360:440]) <= exposed:
        raise ValueError("The archive prefix differs from the earlier samples")
    if len(set(selected)) != len(selected) or exposed & set(selected):
        raise ValueError("The selection repeats a game or holds one the repository already names")
    return qualifying[selection["first_ordinal"] - 1 :]


def _save(path: Path, data: object) -> None:
    partial = path.with_suffix(".partial")
    partial.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    os.replace(partial, path)


async def _in_parallel(
    config: EngineConfig,
    tasks: list[Callable[[PooledStockfishAdapter], Awaitable[None]]],
    label: str,
) -> None:
    """Run the tasks on several engine processes. A search is limited by nodes and starts
    from an empty hash, so the number of processes cannot change its result."""
    waiting = iter(tasks)
    finished = 0

    async def worker() -> None:
        nonlocal finished
        adapter = PooledStockfishAdapter(config)
        try:
            for task in waiting:
                await task(adapter)
                finished += 1
                if finished % 10 == 0 or finished == len(tasks):
                    print(f"{label}: {finished}/{len(tasks)} games", flush=True)
        finally:
            await adapter.quit()

    async with asyncio.TaskGroup() as group:
        for _ in range(WORKERS):
            group.create_task(worker())


async def _search(
    adapter: PooledStockfishAdapter, fen: str, nodes: int, multipv: int
) -> tuple[Lines, dict[str, Any]]:
    await adapter.reset()
    analysis = await adapter.analyze_position(fen, nodes=nodes, multipv=multipv)
    # The speed is the only part of an answer that differs from one run to the next.
    lines = [{key: line[key] for key in line if key != "nps"} for line in analysis.raw_result]
    return lines, analysis.config


async def record(archive: Path, resources: Path, work: Path) -> None:
    protocol = load_protocol()
    outputs = [DIRECTORY / name for name in (GAMES, MANIFEST)]
    outputs += [DIRECTORY / recording_name(engine) for engine in protocol["engines"]]
    if existing := [path.name for path in outputs if path.exists()]:
        raise ValueError(f"Refusing to record over {', '.join(existing)}")
    commit = protocol_commit()
    configs = engine_configs(resources, protocol)
    identities: dict[str, dict[str, Any]] = {}
    for engine, config in configs.items():
        adapter = PooledStockfishAdapter(config)
        try:
            identities[engine] = await adapter.analysis_identity()
        finally:
            await adapter.quit()
        if identities[engine]["engine_name"] != protocol["engines"][engine]["engine_name"]:
            raise ValueError(f"{engine} reports the name {identities[engine]['engine_name']}")
    selected = select_games(archive, protocol)
    games: list[dict[str, Any]] = []
    for game in selected:
        board = game.board()
        moves = [board.san_and_push(move) for move in game.mainline_moves()]
        games.append({"id": game.headers["Site"], "moves": moves})

    run = {"protocol_commit": commit, "protocol_sha256": digest(PROTOCOL)}
    work.mkdir(parents=True, exist_ok=True)
    run_file = work / "run.json"
    if not run_file.exists():
        _save(run_file, run)
    if json.loads(run_file.read_text(encoding="utf-8")) != run:
        raise ValueError(f"{work} holds a run of another protocol commit")

    search = protocol["search"]

    def fast_path(engine: str, number: int) -> Path:
        return work / f"{engine}-fast-{number:03}.json"

    def deep_path(engine: str, number: int) -> Path:
        return work / f"{engine}-deep-{number:03}.json"

    def fast_task(engine: str, number: int) -> Callable[[PooledStockfishAdapter], Awaitable[None]]:
        async def task(adapter: PooledStockfishAdapter) -> None:
            fast, configs = [], []
            for fen in positions(games[number]["moves"]):
                lines, used = await _search(
                    adapter, fen, search["fast_nodes"], search["fast_multipv"]
                )
                fast.append(lines)
                configs.append(used)
            _save(fast_path(engine, number), {"lines": fast, "configs": configs})

        return task

    for engine, config in configs.items():
        numbers = [n for n in range(len(games)) if not fast_path(engine, n).exists()]
        await _in_parallel(config, [fast_task(engine, n) for n in numbers], f"{engine} fast pass")

    fast = {
        engine: [json.loads(fast_path(engine, n).read_text()) for n in range(len(games))]
        for engine in configs
    }
    # Every move either engine picks is searched by both, so each can judge the other.
    picked: list[list[int]] = []
    for number, record_ in enumerate(games):
        indexes: set[int] = set()
        for engine in configs:
            passed = fast[engine][number]
            found = await candidates(
                record_["moves"], passed["lines"], passed["configs"][0], protocol
            )
            indexes |= {candidate.move_index for candidate in found}
        picked.append(sorted(indexes))
    print(f"{sum(map(len, picked))} moves to search in depth", flush=True)

    def deep_task(engine: str, number: int) -> Callable[[PooledStockfishAdapter], Awaitable[None]]:
        async def task(adapter: PooledStockfishAdapter) -> None:
            fens = positions(games[number]["moves"])
            deep: dict[str, Any] = {}
            configs = []
            for index in picked[number]:
                found = {}
                for side, fen in (("before", fens[index]), ("after", fens[index + 1])):
                    found[side], used = await _search(
                        adapter, fen, search["deep_nodes"], search["deep_multipv"]
                    )
                    configs.append(used)
                deep[str(index)] = found
            _save(deep_path(engine, number), {"deep": deep, "configs": configs})

        return task

    for engine, config in configs.items():
        numbers = [n for n in range(len(games)) if not deep_path(engine, n).exists()]
        await _in_parallel(config, [deep_task(engine, n) for n in numbers], f"{engine} deep")

    def only(found: list[dict[str, Any]], what: str) -> dict[str, Any]:
        if any(used != found[0] for used in found[1:]):
            raise ValueError(f"The engine settings changed during {what}")
        return found[0]

    recordings = {}
    for engine in configs:
        deep = [json.loads(deep_path(engine, n).read_text()) for n in range(len(games))]
        recordings[engine] = {
            **run,
            "identity": identities[engine],
            "fast_config": only([c for p in fast[engine] for c in p["configs"]], "the fast pass"),
            "deep_config": only([c for p in deep for c in p["configs"]], "the deep searches"),
            "games": [
                {**game, "fast": passed["lines"], "deep": searched["deep"]}
                for game, passed, searched in zip(games, fast[engine], deep, strict=True)
            ],
        }
    exporter = chess.pgn.StringExporter
    pgn = "\n\n".join(
        game.accept(exporter(headers=True, variations=False, comments=False)) for game in selected
    )
    with (DIRECTORY / GAMES).open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(pgn + "\n")
    for engine, recording in recordings.items():
        write_recording(DIRECTORY / recording_name(engine), recording)
    names = [PROTOCOL.name, GAMES, *(recording_name(engine) for engine in configs)]
    manifest = {**run, "sha256": {name: digest(DIRECTORY / name) for name in sorted(names)}}
    with (DIRECTORY / MANIFEST).open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(manifest, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("archive", "resources", "work"):
        parser.add_argument(argument, type=Path)
    arguments = parser.parse_args()
    asyncio.run(record(arguments.archive, arguments.resources, arguments.work))
