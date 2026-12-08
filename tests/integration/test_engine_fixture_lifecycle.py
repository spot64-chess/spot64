"""Exercise real engine subprocesses, including cancellation and checkout recovery."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Literal

import chess
import chess.engine
import pytest

from spot64.providers.engine.config import EngineConfig
from spot64.providers.engine.uci import EngineCapabilityError
from spot64.providers.stockfish.pool import EnginePool
from tests.support.engines import fake_uci_launcher, fake_xboard_launcher


@pytest.fixture(params=["uci", "xboard"])
def engine_fixture(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[EngineConfig, Path, str, str]:
    protocol: Literal["uci", "xboard"] = request.param
    launcher = fake_uci_launcher if protocol == "uci" else fake_xboard_launcher
    binary, log = launcher(tmp_path, monkeypatch)
    return (
        EngineConfig(binary_path=str(binary), protocol=protocol),
        log,
        f"FAKE_{protocol.upper()}_FIRST_SEARCH",
        "go" if protocol == "uci" else "analyze",
    )


async def _wait_for_command(log: Path, command: str) -> None:
    async with asyncio.timeout(5):
        while not any(line.split()[0] == command for line in log.read_text().splitlines() if line):
            await asyncio.sleep(0.01)


@pytest.mark.asyncio
async def test_cancelled_search_releases_pool_checkout(
    engine_fixture: tuple[EngineConfig, Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    config, log, mode, search = engine_fixture
    monkeypatch.setenv(mode, "hold")
    pool = EnginePool(config, concurrency=1)
    board = chess.Board()

    async def analyze() -> None:
        async with pool.acquire() as adapter:
            await adapter.analyze_position(board, nodes=100)

    try:
        await pool.initialize()
        task = asyncio.create_task(analyze())
        try:
            await _wait_for_command(log, search)
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        async with asyncio.timeout(5), pool.acquire() as adapter:
            result = await adapter.analyze_position(board, nodes=100)
        assert len(result.raw_result) == 1
        commands = log.read_text().splitlines()
        assert ("stop" if config.protocol == "uci" else "exit") in commands
        assert commands.count("uci" if config.protocol == "uci" else "xboard") == 1
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_exited_search_replaces_engine_on_next_checkout(
    engine_fixture: tuple[EngineConfig, Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    config, log, mode, _ = engine_fixture
    monkeypatch.setenv(mode, "exit")
    pool = EnginePool(config, concurrency=1)
    try:
        with pytest.raises(chess.engine.EngineTerminatedError):
            async with pool.acquire() as adapter:
                await adapter.analyze_position(chess.Board(), nodes=100)
        monkeypatch.delenv(mode)
        async with asyncio.timeout(5), pool.acquire() as adapter:
            result = await adapter.analyze_position(chess.Board(), nodes=100)
        assert len(result.raw_result) == 1
        handshake = "uci" if config.protocol == "uci" else "xboard"
        assert log.read_text().splitlines().count(handshake) == 2
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_malformed_uci_bestmove_is_not_a_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    binary, _ = fake_uci_launcher(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_UCI_FIRST_SEARCH", "invalid")
    pool = EnginePool(EngineConfig(binary_path=str(binary), search_deadline_s=1), concurrency=1)
    try:
        async with asyncio.timeout(5), pool.acquire() as adapter:
            # python-chess logs the bad bestmove after returning its preliminary
            # analysis handle; Spot64's bounded search reports non-completion.
            with pytest.raises(EngineCapabilityError, match="did not finish"):
                await adapter.analyze_position(chess.Board(), nodes=100)
    finally:
        await pool.close()
