"""Fixtures shared by every test directory."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

# Each pytest process (each xdist worker) gets its own default database, set before any
# spot64 import reads it. The default, database.db in the working directory, would be shared
# by every worker, whose first migrations then race, and by the developer's own data.
_DATABASE_DIR = tempfile.TemporaryDirectory(prefix="spot64-tests-", ignore_cleanup_errors=True)
os.environ["SPOT64_DATABASE_URL"] = f"sqlite:///{Path(_DATABASE_DIR.name, 'spot64.db').as_posix()}"

import pytest  # noqa: E402

from spot64.providers.engine.config import (  # noqa: E402
    ENGINE_CONFIG_ENV,
    LADDER_ENGINE_CONFIG_ENV,
    STOCKFISH_PATH_ENV,
)
from tests.property.profiles import configure_property_settings  # noqa: E402

# The developer's engine selection. Without it every test starts from the
# default engine profile (Stockfish on PATH), and bot moves use that engine. A
# test that needs a profile or a Stockfish path sets it with monkeypatch.
# SPOT64_TEST_SECOND_ENGINE is a test input, not engine configuration, and stays.
DEVELOPER_ENGINE_ENV = (ENGINE_CONFIG_ENV, LADDER_ENGINE_CONFIG_ENV, STOCKFISH_PATH_ENV)


@pytest.hookimpl(trylast=True)
def pytest_configure(config: pytest.Config) -> None:
    # The import above registers explore before Hypothesis configures pytest.
    # Select settings for property decorators after Hypothesis handles its options.
    configure_property_settings(
        explicit_profile=config.getoption("--hypothesis-profile", default=None) is not None
    )


@pytest.fixture(autouse=True)
def _no_developer_engine_config() -> Iterator[None]:
    # Its own MonkeyPatch, not the ``monkeypatch`` fixture: requesting that here
    # would set it up before every other fixture and so undo a test's patches
    # only after those fixtures' teardown (an app lifespan would then shut down
    # with a test's fake engine pool still installed).
    with pytest.MonkeyPatch.context() as patch:
        for name in DEVELOPER_ENGINE_ENV:
            patch.delenv(name, raising=False)
        yield
