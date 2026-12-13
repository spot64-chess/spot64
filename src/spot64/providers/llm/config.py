from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import httpx

from spot64.explanations.voice import (
    DEFAULT_NARRATOR_VOICE,
    NarratorVoice,
    NarratorVoiceError,
    parse_narrator_voice,
)
from spot64.providers.llm.adapters import (
    DEFAULT_OLLAMA_CONTEXT_TOKENS,
    MAX_OLLAMA_CONTEXT_TOKENS,
    MIN_OLLAMA_CONTEXT_TOKENS,
    HostedExplanationAdapter,
    LLMExplanationProvider,
    OllamaExplanationAdapter,
)

# The operator's configuration file, an absolute path to TOML with an [llm] table.
LLM_CONFIG_ENV = "SPOT64_LLM_CONFIG"

# One limit for both Ollama paths: the owner's local grant and the
# operator configuration.
MAX_CONCURRENT_CALLS_ENV = "SPOT64_LOCAL_LLM_MAX_CONCURRENT_CALLS"
DEFAULT_MAX_CONCURRENT_CALLS = 2
_MAX_CONCURRENT_CALLS = 2

# Operator request time limit, the same default and ceiling as the local
# provider's SPOT64_LOCAL_LLM_TIMEOUT_SECONDS. Narrator requests take 10-58 s.
DEFAULT_OPERATOR_TIMEOUT_SECONDS = 180.0
MAX_OPERATOR_TIMEOUT_SECONDS = 600.0


class LLMConfigurationError(RuntimeError):
    """Raised when deployment configuration cannot safely select an LLM provider."""


@dataclass(frozen=True)
class LLMProviderConfig:
    provider: str
    model: str | None = None
    base_url: str | None = None
    api_key_environment: str | None = None
    # Narrator voice: ``voice`` in the [llm] table; absent means the default.
    voice: NarratorVoice = DEFAULT_NARRATOR_VOICE
    context_tokens: int = DEFAULT_OLLAMA_CONTEXT_TOKENS
    timeout_seconds: float = DEFAULT_OPERATOR_TIMEOUT_SECONDS

    @classmethod
    def from_toml(cls, path: Path) -> LLMProviderConfig:
        if not path.is_absolute():
            raise LLMConfigurationError("LLM configuration path must be absolute")
        try:
            with path.open("rb") as config_file:
                raw_config = tomllib.load(config_file)
        except FileNotFoundError as error:
            raise LLMConfigurationError(f"LLM configuration does not exist: {path}") from error
        # ValueError covers TOMLDecodeError and an integer over Python's digit limit.
        except ValueError as error:
            raise LLMConfigurationError(f"Invalid LLM configuration: {path}") from error

        raw_llm = raw_config.get("llm")
        if not isinstance(raw_llm, dict):
            raise LLMConfigurationError("LLM configuration requires an [llm] table")
        return cls._from_mapping(raw_llm)

    @classmethod
    def _from_mapping(cls, raw_llm: Mapping[object, object]) -> LLMProviderConfig:
        provider = raw_llm.get("provider")
        if not isinstance(provider, str):
            raise LLMConfigurationError("llm.provider must be template, ollama, or openai")
        try:
            voice = parse_narrator_voice(raw_llm.get("voice"))
        except NarratorVoiceError as error:
            raise LLMConfigurationError(f"llm.voice: {error}") from error
        if provider == "template":
            return cls(provider=provider, voice=voice)
        if provider not in {"ollama", "openai"}:
            raise LLMConfigurationError("llm.provider must be template, ollama, or openai")

        model = raw_llm.get("model")
        base_url = raw_llm.get("base_url")
        if not isinstance(model, str) or not model:
            raise LLMConfigurationError("llm.model must be a non-empty string")
        if not isinstance(base_url, str) or not base_url:
            raise LLMConfigurationError("llm.base_url must be a non-empty string")

        timeout_seconds = _timeout_seconds(raw_llm.get("timeout_seconds"))
        api_key_environment = raw_llm.get("api_key_environment")
        if provider == "openai":
            if "context_tokens" in raw_llm:
                raise LLMConfigurationError("llm.context_tokens applies only to provider ollama")
            if not isinstance(api_key_environment, str) or not api_key_environment:
                raise LLMConfigurationError(
                    "OpenAI-compatible configuration requires llm.api_key_environment"
                )
            return cls(
                provider=provider,
                model=model,
                base_url=base_url,
                api_key_environment=api_key_environment,
                voice=voice,
                timeout_seconds=timeout_seconds,
            )
        return cls(
            provider=provider,
            model=model,
            base_url=base_url,
            voice=voice,
            context_tokens=_context_tokens(raw_llm.get("context_tokens")),
            timeout_seconds=timeout_seconds,
        )


def _timeout_seconds(value: object) -> float:
    if value is None:
        return DEFAULT_OPERATOR_TIMEOUT_SECONDS
    if (
        not isinstance(value, int | float)
        or isinstance(value, bool)
        # Compared before float(): a huge int overflows it. NaN and inf fail here too.
        or not 0 < value <= MAX_OPERATOR_TIMEOUT_SECONDS
    ):
        raise LLMConfigurationError(
            f"llm.timeout_seconds must be a number of seconds in "
            f"(0, {MAX_OPERATOR_TIMEOUT_SECONDS:g}]"
        )
    return float(value)


def _context_tokens(value: object) -> int:
    if value is None:
        return DEFAULT_OLLAMA_CONTEXT_TOKENS
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or not MIN_OLLAMA_CONTEXT_TOKENS <= value <= MAX_OLLAMA_CONTEXT_TOKENS
    ):
        raise LLMConfigurationError(
            f"llm.context_tokens must be an integer from {MIN_OLLAMA_CONTEXT_TOKENS} "
            f"to {MAX_OLLAMA_CONTEXT_TOKENS}"
        )
    return value


def bounded_int(
    values: Mapping[str, str], name: str, default: int, minimum: int, maximum: int
) -> int:
    raw = values.get(name)
    if raw is None:
        return default
    try:
        count = int(raw)
    except ValueError as error:
        raise LLMConfigurationError(f"{name} must be an integer, got {raw!r}") from error
    if not minimum <= count <= maximum:
        raise LLMConfigurationError(f"{name} must be in [{minimum}, {maximum}]")
    return count


def max_concurrent_calls(values: Mapping[str, str]) -> int:
    return bounded_int(
        values, MAX_CONCURRENT_CALLS_ENV, DEFAULT_MAX_CONCURRENT_CALLS, 1, _MAX_CONCURRENT_CALLS
    )


def create_llm_provider(
    config: LLMProviderConfig,
    *,
    client: httpx.AsyncClient | None = None,
    environment: Mapping[str, str] | None = None,
) -> LLMExplanationProvider | None:
    """Select an additive LLM provider; template mode deliberately returns no LLM."""

    if config.provider == "template":
        return None
    if client is None:
        raise LLMConfigurationError("An HTTP client is required for an LLM provider")
    settings = _provider_settings(config, os.environ if environment is None else environment)
    if isinstance(settings, _OllamaSettings):
        return OllamaExplanationAdapter(
            base_url=settings.base_url,
            model=settings.model,
            client=client,
            context_tokens=config.context_tokens,
            max_concurrent_calls=settings.max_concurrent_calls,
        )
    return HostedExplanationAdapter(
        base_url=settings.base_url,
        model=settings.model,
        api_key=settings.api_key,
        client=client,
    )


def check_llm_config(config: LLMProviderConfig, environment: Mapping[str, str]) -> None:
    """Raise ``LLMConfigurationError`` where ``create_llm_provider`` would, without a client."""
    if config.provider != "template":
        _provider_settings(config, environment)


@dataclass(frozen=True)
class _OllamaSettings:
    base_url: str
    model: str
    max_concurrent_calls: int


@dataclass(frozen=True)
class _HostedSettings:
    base_url: str
    model: str
    api_key: str


def _provider_settings(
    config: LLMProviderConfig, environment: Mapping[str, str]
) -> _OllamaSettings | _HostedSettings:
    """The one place a model provider's settings are checked; both callers use it."""
    if config.provider == "ollama":
        return _OllamaSettings(
            base_url=_validated_base_url(config.base_url, allow_loopback_http=True),
            model=_required_value(config.model, "llm.model"),
            max_concurrent_calls=max_concurrent_calls(environment),
        )
    if config.provider == "openai":
        api_key = _hosted_api_key(config, environment)
        return _HostedSettings(
            base_url=_validated_base_url(config.base_url, allow_loopback_http=False),
            model=_required_value(config.model, "llm.model"),
            api_key=api_key,
        )
    raise LLMConfigurationError("Unsupported LLM provider")


def load_configured_llm_provider(
    *,
    client: httpx.AsyncClient | None = None,
    environment: Mapping[str, str] | None = None,
) -> LLMExplanationProvider | None:
    """Select the operator-configured LLM explanation provider from ``SPOT64_LLM_CONFIG``.

    Off by default: with ``SPOT64_LLM_CONFIG`` unset, or an explicit
    ``provider = "template"`` configuration, this returns ``None`` -- no
    configuration file is read for the client and no model dependency is
    touched. Callers must fall back to the template-only explanation path.

    A non-template configuration requires ``client``, matching
    ``create_llm_provider``'s existing contract, so the caller keeps ownership
    of the ``httpx.AsyncClient`` lifecycle rather than this function leaking
    an unclosed one.
    """
    environment_values = os.environ if environment is None else environment
    raw_path = environment_values.get(LLM_CONFIG_ENV)
    if raw_path is None:
        return None
    config = LLMProviderConfig.from_toml(Path(raw_path))
    return create_llm_provider(config, client=client, environment=environment)


def _hosted_api_key(config: LLMProviderConfig, environment: Mapping[str, str]) -> str:
    name = _required_value(config.api_key_environment, "llm.api_key_environment")
    api_key = environment.get(name)
    if not api_key:
        raise LLMConfigurationError(f"Environment variable {name} is required")
    return api_key


def _required_value(value: str | None, field: str) -> str:
    if value is None:
        raise LLMConfigurationError(f"{field} is required")
    return value


def _validated_base_url(base_url: str | None, *, allow_loopback_http: bool) -> str:
    value = _required_value(base_url, "llm.base_url")
    parsed = urlparse(value)
    if parsed.scheme == "https" and parsed.netloc:
        return value.rstrip("/")
    loopback_hosts = {"localhost", "127.0.0.1", "::1"}
    if allow_loopback_http and parsed.scheme == "http" and parsed.hostname in loopback_hosts:
        return value.rstrip("/")
    raise LLMConfigurationError("llm.base_url must use HTTPS or loopback HTTP for Ollama")
