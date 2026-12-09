"""Compare UCI engines on fixed positions at an equal node budget.

Usage:
    uv run python -m benchmarks.engines.compare_engines benchmarks/engines/engines.toml
    uv run python -m benchmarks.engines.compare_engines CONFIG --resume RESULTS.jsonl

Each (engine, position) search is appended to ``results_<UTC stamp>.jsonl`` as
soon as it finishes; ``--resume`` skips entries already present in that file.
A markdown summary is written next to it. Searches go through Spot64's own
line extraction (``spot64.providers.engine.uci.line_from_info``), so the
recorded fields are exactly what Spot64 would store.

Before the first record, the run identity is written to
``<results>.manifest.json`` (``benchmarks.engines.run_identity``): the code
commit and dirty state, the config digest and settings (node budget, MultiPV,
threads, hash, positions), and for every engine its executable digest and the
identity of the started engine (resolved network digests, every UCI option).
Every record carries its ``run_id``. ``--resume`` recomputes the identity and
refuses any difference before it writes output.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import statistics
import sys
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import chess
import chess.engine

from benchmarks.engines.compat import code_provenance, file_sha256, shown
from benchmarks.engines.run_identity import check_records, manifest_path, write_or_check_manifest
from benchmarks.stored import refuse_stored
from spot64.providers.engine.uci import lines_from_result
from spot64.providers.stockfish.identity import engine_identity, executable_signature

REPO_ROOT = Path(__file__).resolve().parents[2]
LOG = logging.getLogger("compare_engines")


@dataclass(frozen=True)
class EngineEntry:
    name: str
    binary_path: Path
    licence: str
    source: str


@dataclass(frozen=True)
class RunConfig:
    nodes: int
    multipv: int
    threads: int
    hash_mb: int
    results_dir: Path
    positions: tuple[tuple[str, str], ...]
    engines: tuple[EngineEntry, ...]


def load_config(path: Path) -> RunConfig:
    with path.open("rb") as stream:
        raw = tomllib.load(stream)
    run = raw["run"]
    positions = tuple((entry["id"], entry["fen"]) for entry in raw["positions"])
    for position_id, fen in positions:
        if not chess.Board(fen).is_valid():
            raise ValueError(f"Position {position_id} is not a valid FEN: {fen}")
    engines = tuple(
        EngineEntry(
            name=entry["name"],
            binary_path=Path(os.path.expanduser(entry["binary_path"])),
            licence=entry["licence"],
            source=entry["source"],
        )
        for entry in raw["engines"]
    )
    return RunConfig(
        nodes=int(run["nodes"]),
        multipv=int(run["multipv"]),
        threads=int(run["threads"]),
        hash_mb=int(run["hash_mb"]),
        results_dir=REPO_ROOT / run["results_dir"],
        positions=positions,
        engines=engines,
    )


def done_keys(results: Path, run_id: str) -> set[tuple[str, str]]:
    return {(record["engine"], record["position"]) for record in check_records(results, run_id)}


async def start_engine(
    entry: EngineEntry, config: RunConfig
) -> tuple[chess.engine.UciProtocol, int, dict[str, Any]]:
    """The configured engine, the MultiPV it gets and its declared capabilities."""
    _, engine = await chess.engine.popen_uci(str(entry.binary_path))
    try:
        declared = set(engine.options)
        options: dict[str, chess.engine.ConfigValue] = {}
        if "Threads" in declared:
            options["Threads"] = config.threads
        if "Hash" in declared:
            options["Hash"] = config.hash_mb
        if "UCI_ShowWDL" in declared:
            options["UCI_ShowWDL"] = True
        await engine.configure(options)
    except BaseException:
        await engine.quit()
        raise
    capabilities = {
        "id_name": engine.id.get("name"),
        "multipv_option": "MultiPV" in declared,
        "wdl_option": "UCI_ShowWDL" in declared,
        "strength_options": sorted(declared & {"Skill Level", "UCI_LimitStrength", "UCI_Elo"}),
    }
    return engine, config.multipv if "MultiPV" in declared else 1, capabilities


async def engine_run_identity(entry: EngineEntry, config: RunConfig) -> dict[str, Any]:
    """Executable digest and started-engine identity (networks, every option)."""
    identity: dict[str, Any] = {"binary_path": shown(entry.binary_path)}
    if not entry.binary_path.is_file():
        return {**identity, "installed": False}
    identity["binary_sha256"] = file_sha256(executable_signature(str(entry.binary_path))[0])
    engine, multipv, capabilities = await start_engine(entry, config)
    try:
        return {
            **identity,
            **engine_identity(engine, str(entry.binary_path)),
            "multipv_used": multipv,
            "capabilities": capabilities,
            "options": {name: str(value) for name, value in sorted(engine.config.items())},
        }
    finally:
        await engine.quit()


async def run_manifest(config: RunConfig, config_path: Path) -> dict[str, Any]:
    """Everything a record depends on; a resumed run must match it exactly."""
    return {
        "code": code_provenance(config.results_dir),
        "config": {"path": shown(config_path), "sha256": file_sha256(config_path)},
        "settings": {
            "nodes": config.nodes,
            "multipv": config.multipv,
            "threads": config.threads,
            "hash_mb": config.hash_mb,
            "positions": [list(position) for position in config.positions],
        },
        "engines": {
            entry.name: await engine_run_identity(entry, config) for entry in config.engines
        },
    }


def append(results: Path, record: dict[str, Any]) -> None:
    with results.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, sort_keys=True) + "\n")


async def run_engine(
    entry: EngineEntry,
    config: RunConfig,
    results: Path,
    done: set[tuple[str, str]],
    run_id: str | None = None,
) -> None:
    if not entry.binary_path.is_file():
        LOG.warning("%s: binary not installed at %s", entry.name, entry.binary_path)
        append(
            results,
            {"run_id": run_id, "engine": entry.name, "position": "*", "status": "not installed"},
        )
        return
    engine, multipv, capabilities = await start_engine(entry, config)
    try:
        for position_id, fen in config.positions:
            if (entry.name, position_id) in done:
                continue
            board = chess.Board(fen)
            result = await engine.analyse(
                board, chess.engine.Limit(nodes=config.nodes), multipv=multipv, game=object()
            )
            # Raw engine centipawns: this benchmark measures the scale.
            lines = lines_from_result(result, board.turn, score_scale=1.0)
            record = {
                "run_id": run_id,
                "engine": entry.name,
                "position": position_id,
                "status": "ok",
                "nodes_budget": config.nodes,
                "multipv_requested": config.multipv,
                "multipv_used": multipv,
                "capabilities": capabilities,
                "lines": lines,
            }
            append(results, record)
            LOG.info(
                "%s %s: %d lines, pv lengths %s",
                entry.name,
                position_id,
                len(lines),
                [len(line.get("pv", [])) for line in lines],
            )
    finally:
        await engine.quit()


def summarise(results: Path, config: RunConfig) -> str:
    records = [json.loads(line) for line in results.read_text(encoding="utf-8").splitlines()]
    rows = [
        "| Engine | Licence | MultiPV | WDL reported | Strength options | "
        + " | ".join(f"PV len `{position_id}`" for position_id, _ in config.positions)
        + " | Median PV len (all lines) | Median depth / seldepth |",
        "|" + "---|" * (7 + len(config.positions)),
    ]
    for entry in config.engines:
        mine = [record for record in records if record["engine"] == entry.name]
        # Every searched record, whatever its order: a resumed file can start
        # with a "not installed" record from before the engine was installed.
        searched = [record for record in mine if record["status"] == "ok"]
        if not searched:
            status = ", ".join(sorted({record["status"] for record in mine})) or "not run"
            rows.append(
                f"| {entry.name} | {entry.licence} | {status} |"
                + " |" * (4 + len(config.positions))
            )
            continue
        identities = {json.dumps(record["capabilities"], sort_keys=True) for record in searched}
        if len(identities) != 1:
            raise ValueError(
                f"{entry.name}: the results record {len(identities)} different engine "
                "capabilities (was the binary replaced between runs?)"
            )
        by_position: dict[str, dict[str, Any]] = {}
        for record in searched:
            if record["position"] in by_position:
                raise ValueError(f"{entry.name}: position {record['position']} is recorded twice")
            by_position[record["position"]] = record
        capabilities = searched[0]["capabilities"]
        all_lines = [line for record in searched for line in record["lines"]]
        pv_lengths = [len(line.get("pv", [])) for line in all_lines]
        depths = [line["depth"] for line in all_lines if "depth" in line]
        seldepths = [line["seldepth"] for line in all_lines if "seldepth" in line]
        cells = []
        for position_id, _ in config.positions:
            record = by_position.get(position_id)
            cells.append(
                "/".join(str(len(line.get("pv", []))) for line in record["lines"])
                if record
                else "—"
            )
        wdl = any("wdl" in line for line in all_lines)
        rows.append(
            f"| {capabilities['id_name']} | {entry.licence} | "
            f"{'yes' if capabilities['multipv_option'] else 'no (1 line)'} | "
            f"{'yes' if wdl else 'no'} | "
            f"{', '.join(capabilities['strength_options']) or 'none'} | "
            + " | ".join(cells)
            + f" | {statistics.median(pv_lengths)} | "
            f"{statistics.median(depths) if depths else '—'} / "
            f"{statistics.median(seldepths) if seldepths else '—'} |"
        )
    return "\n".join(rows) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("config", type=Path)
    parser.add_argument("--resume", type=Path, help="Existing results JSONL to continue")
    args = parser.parse_args(argv)
    config = load_config(args.config)
    config.results_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    results = args.resume or config.results_dir / f"results_{stamp}.jsonl"
    summary = results.with_suffix(".md")
    log_path = config.results_dir / f"compare_engines_{stamp}.log"
    refuse_stored(results, summary, log_path)
    if not manifest_path(results).exists():
        refuse_stored(manifest_path(results))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(log_path),
        ],
    )

    async def run_all() -> None:
        # Checked before any record is written: a resume never mixes two runs.
        try:
            run_id = write_or_check_manifest(results, await run_manifest(config, args.config))
        except ValueError as error:
            raise SystemExit(f"Resume refused: {error}") from error
        done = done_keys(results, run_id)
        for entry in config.engines:
            await run_engine(entry, config, results, done, run_id)

    asyncio.run(run_all())
    summary.write_text(summarise(results, config), encoding="utf-8", newline="\n")
    LOG.info("Results: %s; summary: %s", results, summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
