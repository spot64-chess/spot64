"""Language model settings checked once, when the server starts.

Explanations read these settings again each time they run. Checking them at
start makes a mistyped value stop the server, with an error naming the
setting, instead of failing every game analysis.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from spot64.providers.llm.config import (
    LLM_CONFIG_ENV,
    LLMConfigurationError,
    LLMProviderConfig,
    check_llm_config,
    max_concurrent_calls,
)
from spot64.providers.llm.local_ollama import LocalOllamaLimits


def check_llm_settings(environment: Mapping[str, str]) -> None:
    """Raise ``LLMConfigurationError`` for any invalid language model setting.

    Covers the shared call limit, every ``SPOT64_LOCAL_LLM_*`` bound and, when
    ``SPOT64_LLM_CONFIG`` is set, the operator configuration file with every
    check ``create_llm_provider`` makes. A setting no model uses is still
    checked, as the call limit always was.
    """
    max_concurrent_calls(environment)
    LocalOllamaLimits.from_environment(environment)
    raw_path = environment.get(LLM_CONFIG_ENV)
    if raw_path is None:
        return
    try:
        check_llm_config(LLMProviderConfig.from_toml(Path(raw_path)), environment)
    except LLMConfigurationError as error:
        # The file's own errors name its fields or path, not the variable.
        raise LLMConfigurationError(f"{LLM_CONFIG_ENV}: {error}") from error
