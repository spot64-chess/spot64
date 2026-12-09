"""Compat and comparison resumes check the run identity before they write output (#8).

Each test runs the real CLI ``main`` against a scripted UCI engine: a first run,
an interrupted copy resumed with identical inputs (records are appended), then a
resume with one input changed, which is refused while every run file stays
byte-identical.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import benchmarks.engines.compare_engines as compare
import benchmarks.engines.compat as compat
from benchmarks.engines.run_identity import manifest_path
from spot64.providers.engine.config import ENGINE_CONFIG_ENV
from tests.support.engines import fake_variant_uci_launcher

REPO_ROOT = Path(__file__).resolve().parents[2]
START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
KING_PAWN = "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"
CLEAN = {"commit": "a" * 40, "dirty": False}


def _run_files(results: Path) -> dict[Path, bytes]:
    return {
        path: path.read_bytes()
        for path in (results, results.with_suffix(".md"), manifest_path(results))
    }


def _first_run(main: Callable[[list[str]], int], config: Path, pattern: str) -> Path:
    assert main([str(config)]) == 0
    [results] = config.parent.glob(pattern)
    return results


def _interrupt_and_resume(main: Callable[[list[str]], int], config: Path, results: Path) -> None:
    """Keep the first record, as a run stopped after one, then resume it unchanged."""
    full = results.read_text(encoding="utf-8").splitlines(keepends=True)
    results.write_text(full[0], encoding="utf-8")
    manifest = manifest_path(results).read_bytes()
    assert main([str(config), "--resume", str(results)]) == 0
    resumed = results.read_text(encoding="utf-8").splitlines(keepends=True)
    assert resumed[0] == full[0]
    assert len(resumed) == len(full)
    assert manifest_path(results).read_bytes() == manifest
    run_id = json.loads(manifest)["run_id"]
    assert {json.loads(line)["run_id"] for line in resumed} == {run_id}


def _refused(main: Callable[[list[str]], int], config: Path, results: Path, changed: str) -> None:
    before = _run_files(results)
    with pytest.raises(SystemExit, match=rf"Resume refused: .*Changed: {changed}\. "):
        main([str(config), "--resume", str(results)])
    assert _run_files(results) == before


# --- comparison (compare_engines) ------------------------------------------------


def _compare_config(tmp_path: Path, binary: Path, nodes: int) -> Path:
    config = tmp_path / "engines.toml"
    config.write_text(
        f"""[run]
nodes = {nodes}
multipv = 2
threads = 1
hash_mb = 16
results_dir = "{tmp_path.as_posix()}"

[[positions]]
id = "start"
fen = "{START}"

[[positions]]
id = "king_pawn"
fen = "{KING_PAWN}"

[[engines]]
name = "fake"
binary_path = "{binary.as_posix()}"
licence = "test"
source = "fixture"
""",
        encoding="utf-8",
    )
    return config


@pytest.fixture
def compare_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    monkeypatch.setattr(compare, "code_provenance", lambda _: CLEAN)
    binary = fake_variant_uci_launcher(tmp_path, monkeypatch, "")
    config = _compare_config(tmp_path, binary, nodes=11)
    results = _first_run(compare.main, config, "results_*.jsonl")
    _interrupt_and_resume(compare.main, config, results)
    return binary, config, results


def test_comparison_resume_with_identical_inputs_appends(
    compare_run: tuple[Path, Path, Path],
) -> None:
    _, _, results = compare_run
    records = [json.loads(line) for line in results.read_text(encoding="utf-8").splitlines()]
    assert [record["position"] for record in records] == ["start", "king_pawn"]
    assert {record["nodes_budget"] for record in records} == {11}


def test_comparison_resume_refuses_a_changed_node_budget(
    compare_run: tuple[Path, Path, Path], tmp_path: Path
) -> None:
    binary, _, results = compare_run
    _refused(compare.main, _compare_config(tmp_path, binary, nodes=22), results, "config, settings")


def test_comparison_resume_refuses_a_changed_engine(compare_run: tuple[Path, Path, Path]) -> None:
    binary, config, results = compare_run
    binary.write_text(binary.read_text(encoding="utf-8") + "# rebuilt\n", encoding="utf-8")
    _refused(compare.main, config, results, "engines")


# --- compatibility (compat) ------------------------------------------------------


def _compat_config(tmp_path: Path, profile: Path) -> Path:
    config = tmp_path / "compat.toml"
    config.write_text(
        f"""[run]
results_dir = "{tmp_path.as_posix()}"
game = ["e2e4", "e7e5"]
focused_plies = [1]
position = "{START}"
lesson_position = "{START}"
bot_level = 3
skill_level = 5

[[engines]]
name = "Fake"
profile = "{profile.as_posix()}"
licence = "test"
source = "fixture"
stresses = "unit"
""",
        encoding="utf-8",
    )
    return config


async def _feature_works(run: compat.EngineRun, name: str) -> dict[str, Any]:
    # The identity check is under test, not the features: each one "works".
    if name == "game_analysis":
        run.fast_pass_evaluations = []
    return {"status": "works", "seconds": 0.0}


@pytest.fixture
def compat_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    monkeypatch.setattr(compat, "code_provenance", lambda _: CLEAN)
    monkeypatch.setattr(compat, "run_feature", _feature_works)
    monkeypatch.setenv(ENGINE_CONFIG_ENV, "")
    binary = fake_variant_uci_launcher(tmp_path, monkeypatch, "")
    profile = tmp_path / "fake.toml"
    profile.write_text(
        f'[engine]\nname = "fake"\nbinary_path = "{binary.as_posix()}"\n', encoding="utf-8"
    )
    config = _compat_config(tmp_path, profile)
    results = _first_run(compat.main, config, "compat_*.jsonl")
    _interrupt_and_resume(compat.main, config, results)
    return profile, config, results


def test_compat_resume_with_identical_inputs_appends(compat_run: tuple[Path, Path, Path]) -> None:
    _, _, results = compat_run
    records = [json.loads(line) for line in results.read_text(encoding="utf-8").splitlines()]
    assert [record["feature"] for record in records] == list(compat.FEATURES)
    manifest = json.loads(manifest_path(results).read_text(encoding="utf-8"))["manifest"]
    assert manifest["engines"]["Fake"]["engine"]["engine_name"] == "FakeVariant 1"


def test_compat_resume_refuses_a_changed_profile(compat_run: tuple[Path, Path, Path]) -> None:
    profile, config, results = compat_run
    profile.write_text(profile.read_text(encoding="utf-8") + "node_scale = 0.5\n", "utf-8")
    _refused(compat.main, config, results, "engines")


def test_compat_resume_refuses_a_changed_node_budget(
    compat_run: tuple[Path, Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, config, results = compat_run
    monkeypatch.setattr(compat, "FOCUSED_NODES", compat.FOCUSED_NODES * 2)
    _refused(compat.main, config, results, "settings")


def test_committed_compat_records_predate_the_identity_check(
    compat_run: tuple[Path, Path, Path], tmp_path: Path
) -> None:
    """The 2026-12-09 compat run was recorded before this check; it cannot be resumed."""
    _, config, _ = compat_run
    stored = REPO_ROOT / "benchmarks" / "engines" / "results" / "compat_20261209_040053.jsonl"
    copy = tmp_path / "copy" / stored.name
    copy.parent.mkdir()
    for source in (stored, stored.with_suffix(".md"), manifest_path(stored)):
        shutil.copyfile(source, copy.parent / source.name)
    before = _run_files(copy)
    with pytest.raises(SystemExit, match="records no run identity"):
        compat.main([str(config), "--resume", str(copy)])
    assert _run_files(copy) == before
