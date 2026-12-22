"""The Caissa positions file loads in the narrator benchmark and builds facts."""

import hashlib
import json
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import chess
import pytest

from benchmarks.narrator import build_positions_live
from benchmarks.narrator.build_positions import write_reproduction
from benchmarks.narrator.run_benchmark import load_config, load_positions
from spot64.chess.analysis.models import EngineAnalysis, EngineAnalysisConfig
from spot64.explanations.assembly import grounding_context_for
from spot64.providers.stockfish.adapter import StockfishAdapter, StockfishConfig

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "benchmarks/narrator/narrator.toml"


def test_position_reproduction_verifies_tracked_output_without_rewriting(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    path = tmp_path / "positions.json"
    write_reproduction(path, "{}\n")
    subprocess.run(["git", "add", path.name], cwd=tmp_path, check=True)
    before = path.stat().st_mtime_ns
    write_reproduction(path, "{}\n")
    with pytest.raises(SystemExit, match="stored record"):
        write_reproduction(path, "[]\n")
    assert path.stat().st_mtime_ns == before
    assert path.read_bytes() == b"{}\n"


def test_default_positions_file_is_the_corrected_stockfish_file() -> None:
    assert load_config(CONFIG).positions_file == ROOT / "benchmarks/narrator/positions-v2.json"


def test_the_live_build_reads_the_set_the_stored_caissa_file_names() -> None:
    """A rebuild of the Caissa file uses its recorded reference, not the default set (#316)."""
    with CONFIG.open("rb") as stream:
        live = tomllib.load(stream)["positions"]["live"]
    raw = json.loads((ROOT / live["file"]).read_text(encoding="utf-8"))
    assert live["reference"] == raw["reference_positions"]
    reference = (ROOT / live["reference"]).read_bytes()
    assert hashlib.sha256(reference).hexdigest() == raw["reference_sha256"]


def test_positions_file_switch_selects_the_caissa_file(tmp_path: Path) -> None:
    text = CONFIG.read_text(encoding="utf-8").replace(
        '# positions_file = "benchmarks/narrator/positions-caissa.json"',
        'positions_file = "benchmarks/narrator/positions-caissa.json"',
    )
    switched = tmp_path / "narrator.toml"
    switched.write_text(text, encoding="utf-8")
    config = load_config(switched)
    assert config.positions_file == ROOT / "benchmarks/narrator/positions-caissa.json"


def test_caissa_positions_keep_reference_ids_and_build_facts() -> None:
    with CONFIG.open("rb") as stream:
        live = tomllib.load(stream)["positions"]["live"]
    path = ROOT / live["file"]
    raw = json.loads(path.read_text(encoding="utf-8"))
    reference = json.loads((ROOT / raw["reference_positions"]).read_text(encoding="utf-8"))
    reference_ids = [item["position_id"] for item in reference["positions"]]
    assert [row["position_id"] for row in raw["comparison"]] == reference_ids
    assert raw["engine"]["threads"] == 1
    assert raw["engine"]["hash_mb"] == 64
    assert len(raw["engine"]["binary_sha256"]) == 64
    positions = load_positions(path)
    assert positions
    assert {position.position_id for position in positions} <= set(reference_ids)
    for position in positions:
        grounding_context_for(position.diagnosis, list(position.evidence), position.fen)


@pytest.mark.asyncio
async def test_live_build_refuses_a_profile_for_a_different_binary(tmp_path: Path) -> None:
    expected = tmp_path / "expected-engine"
    expected.write_bytes(b"not the profile's engine")
    profile = tmp_path / "profile.toml"
    profile.write_text(
        f'[engine]\nname = "mismatch"\nbinary_path = {json.dumps(sys.executable)}\n',
        encoding="utf-8",
    )
    config = tmp_path / "narrator.toml"
    config.write_text(
        "[positions.live]\n"
        f"engine_config = {json.dumps(str(profile))}\n"
        f"engine_binary = {json.dumps(str(expected))}\n"
        "fast_nodes = 10000\nfocused_nodes = 1000000\nfocused_multipv = 4\n"
        "deep_nodes = 1000000\ndeep_multipv = 4\nconcurrency = 1\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="engine mismatch:.*positions.live.engine_binary"):
        await build_positions_live.build(config)


@pytest.mark.asyncio
async def test_a_build_accepts_every_budget_but_one_engine() -> None:
    class Engine(StockfishAdapter):
        version = "sha256:first"

        async def analyze_position(self, fen: str, **budget: Any) -> EngineAnalysis:
            config = EngineAnalysisConfig(
                engine_name="Fixture", engine_version=self.version, options={}
            )
            return EngineAnalysis(config=config.model_dump() | budget, raw_result=[])

    engine = Engine(StockfishConfig())
    identity = (await engine.analyze_position("")).config
    bounded = build_positions_live._BoundedAdapter(engine, 1, identity)
    for nodes, multipv in ((10_000, 1), (1_000_000, 4)):
        result = await bounded.analyze_position(chess.STARTING_FEN, nodes=nodes, multipv=multipv)
        assert (result.config["nodes"], result.config["multipv"]) == (nodes, multipv)
    engine.version = "sha256:second"
    with pytest.raises(ValueError, match="identity changed between searches"):
        await bounded.analyze_position(chess.STARTING_FEN, nodes=10_000)


@pytest.mark.skipif(sys.platform != "linux", reason="The live builder verifies launchers via /proc")
@pytest.mark.asyncio
async def test_live_launcher_hashes_the_running_binary_and_its_network(tmp_path: Path) -> None:
    net = tmp_path / "eval.pnn"
    net.write_bytes(b"the network selected by UCI")
    (tmp_path / "unused.pnn").write_bytes(b"not selected")
    uci_script = tmp_path / "engine.sh"
    uci_script.write_text(
        "while read -r command; do\n"
        '    case "$command" in\n'
        "        uci) echo 'id name Fixture engine'; "
        "echo 'option name EvalFile type string default eval.pnn'; echo uciok;;\n"
        "        isready) echo readyok;;\n"
        "        go*) echo 'info depth 1 score cp 15 pv e2e4'; echo 'bestmove e2e4';;\n"
        "        quit) exit;;\n"
        "    esac\n"
        "done\n",
        encoding="utf-8",
    )
    launcher = tmp_path / "launch"
    launcher.write_text('#!/bin/sh\ncd "$(dirname "$0")" && exec /bin/sh engine.sh\n')
    launcher.chmod(0o755)
    expected = Path("/bin/sh").resolve(strict=True)
    engine = build_positions_live._PositionEngine(
        StockfishConfig(binary_path=str(launcher)), expected
    )
    bounded = build_positions_live._BoundedAdapter(engine, 1, await engine.analysis_identity())
    result = await bounded.analyze_position(chess.STARTING_FEN, nodes=10)
    assert result.raw_result[0]["pv"] == ["e2e4"]
    assert (
        result.config["engine_version"]
        == "sha256:" + hashlib.sha256(expected.read_bytes()).hexdigest()
    )
    assert json.loads(result.config["network"]) == {
        "EvalFile": hashlib.sha256(net.read_bytes()).hexdigest()
    }


def test_a_rebuild_names_the_network_like_the_stored_record() -> None:
    """Otherwise it could never reproduce the tracked file."""
    with CONFIG.open("rb") as stream:
        live = tomllib.load(stream)["positions"]["live"]
    stored = json.loads((ROOT / live["file"]).read_text(encoding="utf-8"))["engine"]["network"]
    [(name, digest)] = stored.items()
    identity = {
        "options": {"EvalFile": f"/engines/{name}", "Hash": 64},
        "network": json.dumps({"EvalFile": digest}),
    }
    assert build_positions_live._network_files(identity) == stored
    assert build_positions_live._network_files({"options": {}, "network": None}) == {}


def test_the_report_creates_its_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with CONFIG.open("rb") as stream:
        live = tomllib.load(stream)["positions"]["live"]
    for name in (live["file"], "benchmarks/narrator/positions.json"):
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / name).read_bytes())
    monkeypatch.setattr(build_positions_live, "REPO_ROOT", tmp_path)
    report = build_positions_live.report(CONFIG)
    assert report == tmp_path / live["report"]
    assert report.is_file()
