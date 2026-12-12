"""Fixtures shared by every test directory."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

import httpx
import pytest
import pytest_asyncio

from spot64.providers.engine.config import (
    ENGINE_CONFIG_ENV,
    LADDER_ENGINE_CONFIG_ENV,
    STOCKFISH_PATH_ENV,
)
from tests.property.profiles import configure_property_settings

if TYPE_CHECKING:
    from spot64.providers.llm.adapters import LLMExplanationProvider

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


class _HostedLessonOptions(TypedDict):
    environment: dict[str, str]
    client: httpx.AsyncClient


@pytest_asyncio.fixture
async def hosted_lesson_options(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Callable[[LLMExplanationProvider], _HostedLessonOptions]]:
    """Exercise the hosted prose path without network access."""
    from spot64.explanations import assembly
    from spot64.explanations.settings import OPERATOR_LLM_CONFIG

    config = tmp_path / "hosted-lesson.toml"
    config.write_text(
        '[llm]\nprovider="openai"\nmodel="fixture"\n'
        'base_url="https://example.invalid"\napi_key_environment="UNUSED_FIXTURE_KEY"\n'
    )

    def reject_request(request: httpx.Request) -> httpx.Response:
        pytest.fail("a test narrator must not make HTTP requests")

    async with httpx.AsyncClient(transport=httpx.MockTransport(reject_request)) as client:

        def use(provider: LLMExplanationProvider) -> _HostedLessonOptions:
            monkeypatch.setattr(assembly, "create_llm_provider", lambda *_args, **_kwargs: provider)
            return {"environment": {OPERATOR_LLM_CONFIG: str(config)}, "client": client}

        yield use
