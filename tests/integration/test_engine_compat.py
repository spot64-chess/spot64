"""The compat runner records every feature as works/unavailable, never error."""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

import chess
import pytest

from benchmarks.engines.compat import (
    FEATURES,
    CompatConfig,
    EngineEntry,
    EngineRun,
    file_sha256,
    load_config,
    recorded_searches,
    run_engine,
    run_feature,
    summarise,
)
from spot64.chess.analysis.models import EngineAnalysis
from spot64.providers.engine.config import ENGINE_CONFIG_ENV
from tests.support.engines import fake_faulty_uci_launcher, fake_xboard_launcher

COMPAT_TOML = Path(__file__).resolve().parents[2] / "benchmarks" / "engines" / "compat.toml"


def test_committed_compat_set_loads_and_names_every_profile() -> None:
    config = load_config(COMPAT_TOML)
    assert len(config.engines) == 10
    assert all(entry.profile.is_file() for entry in config.engines)


@pytest.mark.asyncio
async def test_xboard_engine_run_records_capability_reasons(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    launcher, _ = fake_xboard_launcher(tmp_path, monkeypatch)
    profile = tmp_path / "fake.toml"
    profile.write_text(
        f'[engine]\nname = "fake"\nbinary_path = "{launcher.as_posix()}"\nprotocol = "xboard"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv(ENGINE_CONFIG_ENV, "")
    entry = EngineEntry("Fake XBoard", profile, "test", "fixture", "XBoard only")
    base = load_config(COMPAT_TOML)
    config = CompatConfig(**{**base.__dict__, "results_dir": tmp_path, "engines": (entry,)})
    results = tmp_path / "compat.jsonl"
    await run_engine(entry, config, results, set())
    records = {
        record["feature"]: record
        for record in map(json.loads, results.read_text(encoding="utf-8").splitlines())
    }
    assert set(records) == set(FEATURES)
    assert records["game_analysis"]["status"] == "works"
    assert records["game_analysis"]["protocol"] == "xboard"
    provenance = records["game_analysis"]
    assert len(provenance["commit"]) == 40 and isinstance(provenance["dirty"], bool)
    assert provenance["binary_sha256"] == file_sha256(launcher)
    assert provenance["profile_sha256"] == file_sha256(profile)
    for name in FEATURES[1:]:
        assert records[name]["status"] == "unavailable", records[name]
        assert "FakeXBoard 1" in records[name]["reason"]
    table = summarise(results, config)
    assert "| works | unavailable |" in table
    assert "error" not in table


@pytest.mark.asyncio
async def test_a_feature_whose_searches_break_a_rule_is_a_violation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Every PV the engine sends has a null move as its second move.
    launcher = fake_faulty_uci_launcher(tmp_path, monkeypatch, "null_move")
    profile = tmp_path / "faulty.toml"
    profile.write_text(
        f'[engine]\nname = "faulty"\nbinary_path = "{launcher.as_posix()}"\n', encoding="utf-8"
    )
    monkeypatch.setenv(ENGINE_CONFIG_ENV, "")
    entry = EngineEntry("Faulty", profile, "test", "fixture", "null moves in every PV")
    base = load_config(COMPAT_TOML)
    config = CompatConfig(**{**base.__dict__, "results_dir": tmp_path, "engines": (entry,)})
    results = tmp_path / "compat.jsonl"
    await run_engine(entry, config, results, set())
    records = {
        record["feature"]: record
        for record in map(json.loads, results.read_text(encoding="utf-8").splitlines())
    }
    for name in ("game_analysis", "focused_pass", "lesson_verification", "analysis_board"):
        record = records[name]
        assert record["status"] == "violation", record
        assert record["violations"][0].startswith("search 1: E2 (line 1): move "), record
        assert record["violations"][0].endswith(" is a null move"), record
    # The Analysis Board drops every line with a null move, so it then fails;
    # the record keeps that failure but blames the engine's output.
    assert records["analysis_board"]["error"].startswith("ValueError")
    assert "| violation |" in summarise(results, config)


@pytest.mark.asyncio
async def test_hint_searches_are_checked_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    launcher = fake_faulty_uci_launcher(tmp_path, monkeypatch, "negative_depth")
    profile = tmp_path / "faulty.toml"
    profile.write_text(
        f'[engine]\nname = "faulty"\nbinary_path = "{launcher.as_posix()}"\n', encoding="utf-8"
    )
    monkeypatch.setenv(ENGINE_CONFIG_ENV, "")
    entry = EngineEntry("Faulty", profile, "test", "fixture", "negative depth")
    base = load_config(COMPAT_TOML)
    config = CompatConfig(**{**base.__dict__, "results_dir": tmp_path, "engines": (entry,)})
    results = tmp_path / "compat.jsonl"
    await run_engine(entry, config, results, set())
    records = {
        record["feature"]: record
        for record in map(json.loads, results.read_text(encoding="utf-8").splitlines())
    }
    # Before every search was recorded, hints reported "works" here.
    assert records["hints"]["status"] == "violation", records["hints"]
    assert all(": E8 (line " in item for item in records["hints"]["violations"])


@pytest.mark.asyncio
async def test_a_search_before_a_failure_still_counts() -> None:
    start = chess.Board()
    config = {"engine_name": "fixture", "engine_version": "sha256:" + "0" * 64}

    class Run:
        fast_pass_evaluations = None
        returned: list[EngineAnalysis] = []

        def feature(self, name: str) -> Callable[[], Awaitable[dict[str, Any]]]:
            async def searches() -> dict[str, Any]:
                EngineAnalysis.from_search(
                    start, config=config, raw_result=[{"pv": ["e2e4"], "depth": -1}]
                )
                EngineAnalysis.from_search(start, config=config, raw_result=[{"pv": ["d2d4"]}])
                raise RuntimeError("the engine exited")

            return searches

    original = EngineAnalysis.__dict__["from_search"]
    record = await run_feature(cast(EngineRun, Run()), "game_analysis")
    assert record["status"] == "violation"
    assert record["violations"] == [
        "search 1: E8 (line 1): depth is not a non-negative integer: -1"
    ]
    assert record["error"] == "RuntimeError: the engine exited"
    assert EngineAnalysis.__dict__["from_search"] is original


@pytest.mark.asyncio
async def test_a_cached_analysis_a_feature_returns_is_checked() -> None:
    # Searched before the feature runs, as a cached hint is.
    cached = EngineAnalysis.from_search(
        chess.Board(),
        config={"engine_name": "fixture", "engine_version": "sha256:" + "0" * 64},
        raw_result=[{"pv": ["e2e4"], "nodes": -5}],
    )

    class Run:
        fast_pass_evaluations = None
        returned: list[EngineAnalysis] = []

        def feature(self, name: str) -> Callable[[], Awaitable[dict[str, Any]]]:
            async def from_cache() -> dict[str, Any]:
                self.returned.append(cached)
                return {}

            return from_cache

    record = await run_feature(cast(EngineRun, Run()), "analysis_board")
    assert record["status"] == "violation"
    assert record["violations"] == [
        "search 1: E8 (line 1): nodes is not a non-negative integer: -5"
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["bot_ladder", "skill_level_opponent"])
async def test_move_only_features_are_not_checked(name: str) -> None:
    class Run:
        fast_pass_evaluations = None
        returned: list[EngineAnalysis] = []

        def feature(self, name: str) -> Callable[[], Awaitable[dict[str, Any]]]:
            async def choose() -> dict[str, Any]:
                # What python-chess logs when an engine's PV is illegal.
                logging.getLogger("chess.engine").error(
                    "Exception parsing pv from info: 'pv e2e5', position at root: start"
                )
                return {"move": "e2e4"}

            return choose

    record = await run_feature(cast(EngineRun, Run()), name)
    assert record["status"] == "works", record


@pytest.mark.asyncio
async def test_overlapping_recordings_are_refused() -> None:
    original = EngineAnalysis.__dict__["from_search"]
    with recorded_searches(), pytest.raises(RuntimeError, match="do not overlap"):
        with recorded_searches():
            pass
    assert EngineAnalysis.__dict__["from_search"] is original
    with recorded_searches() as searched:
        EngineAnalysis.from_search(chess.Board(), raw_result=[])
    assert len(searched) == 1


def test_results_written_under_benchmarks_do_not_make_the_tree_dirty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import benchmarks.engines.compat as compat

    calls: list[tuple[str, ...]] = []

    def git(*args: str) -> str:
        calls.append(args)
        return "" if args[0] == "status" else "0" * 40

    monkeypatch.setattr(compat, "_git", git)
    results = compat.REPO_ROOT / "benchmarks" / "engines" / "results"
    assert compat.code_provenance(results) == {"commit": "0" * 40, "dirty": False}
    status = next(call for call in calls if call[0] == "status")
    assert status[-1] == ":(exclude)benchmarks/engines/results"
    calls.clear()
    compat.code_provenance(Path("/outside/the/repo"))
    assert not any("exclude" in arg for call in calls for arg in call)
