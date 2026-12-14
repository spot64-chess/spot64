"""The engine evidence rules against a configured engine (docs/engine-evidence.md).

``SPOT64_CONFORMANCE_ENGINE_CONFIG`` names the engine profile to check, as
``SPOT64_ENGINE_CONFIG`` selects one for the app. Without it, the built-in
Stockfish profile runs the Stockfish on PATH. A probe passes, fails with each
broken rule, or is skipped as ``unsupported`` or ``not reported``. With no
engine the tests skip, except in CI, where they fail.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable
from pathlib import Path

import chess
import pytest

from spot64.providers.engine.config import ENGINE_CONFIG_ENV, EngineConfig
from tests.conformance.engine_probes import COLOURS, PROBES, Probe, run_probe

CONFORMANCE_ENGINE_CONFIG_ENV = "SPOT64_CONFORMANCE_ENGINE_CONFIG"
PROFILE = os.environ.get(CONFORMANCE_ENGINE_CONFIG_ENV) or None
IN_CI = bool(os.environ.get("CI"))
# tests/conftest.py removes SPOT64_STOCKFISH_PATH, so the default profile runs
# the Stockfish on PATH.
STOCKFISH = shutil.which("stockfish")

pytestmark = pytest.mark.skipif(
    PROFILE is None and STOCKFISH is None and not IN_CI,
    reason=f"no engine: set {CONFORMANCE_ENGINE_CONFIG_ENV} or put stockfish on PATH",
)


@pytest.fixture
def engine_config(monkeypatch: pytest.MonkeyPatch) -> EngineConfig:
    if PROFILE is not None:
        if not Path(PROFILE).is_file():
            pytest.fail(f"{CONFORMANCE_ENGINE_CONFIG_ENV} is not a file: {PROFILE}")
        monkeypatch.setenv(ENGINE_CONFIG_ENV, PROFILE)
    elif STOCKFISH is None:
        pytest.fail(f"CI is set but there is no engine: set {CONFORMANCE_ENGINE_CONFIG_ENV}")
    return EngineConfig()


@pytest.mark.asyncio
@pytest.mark.parametrize("colour", COLOURS, ids=[chess.COLOR_NAMES[colour] for colour in COLOURS])
@pytest.mark.parametrize("probe", PROBES, ids=[probe.name for probe in PROBES])
async def test_engine_follows_the_evidence_rules(
    engine_config: EngineConfig,
    probe: Probe,
    colour: chess.Color,
    record_property: Callable[[str, object], None],
) -> None:
    result = await run_probe(engine_config, probe, colour)
    record_property("unreported", ",".join(result.unreported))
    if result.state in ("unsupported", "not reported"):
        pytest.skip(f"{result.state}: {result.reason}")
    assert result.state == "pass", str(result)
