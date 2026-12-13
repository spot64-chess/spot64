from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from spot64.api.app import app
from spot64.cli.serve import serve_command
from spot64.providers.llm.config import (
    LLM_CONFIG_ENV,
    MAX_CONCURRENT_CALLS_ENV,
    LLMConfigurationError,
)
from spot64.providers.llm.local_ollama import CONTEXT_TOKENS_ENV


@pytest.mark.parametrize("value", ["0", "3", "abc"])
def test_app_does_not_start_with_an_invalid_llm_call_limit(
    db_session: Session, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv(MAX_CONCURRENT_CALLS_ENV, value)
    with pytest.raises(LLMConfigurationError, match=MAX_CONCURRENT_CALLS_ENV):
        with TestClient(app):
            pass


@pytest.mark.parametrize("value", [None, "1", "2"])
def test_app_starts_with_a_valid_llm_call_limit(
    db_session: Session, monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv(MAX_CONCURRENT_CALLS_ENV, raising=False)
    else:
        monkeypatch.setenv(MAX_CONCURRENT_CALLS_ENV, value)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200


@pytest.mark.parametrize("value", ["2048", "4095", "lots"])
def test_app_does_not_start_with_an_invalid_local_context_size(
    db_session: Session, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv(CONTEXT_TOKENS_ENV, value)
    with pytest.raises(LLMConfigurationError, match=CONTEXT_TOKENS_ENV):
        with TestClient(app):
            pass


OLLAMA = 'provider = "ollama"\nmodel = "local"\nbase_url = "http://127.0.0.1:11434"\n'
HOSTED = (
    'provider = "openai"\nmodel = "m"\nbase_url = "https://api.example.com"\n'
    'api_key_environment = "SPOT64_TEST_LLM_KEY"\n'
)


def _llm_config(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "llm.toml"
    path.write_text(f"[llm]\n{body}", encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (OLLAMA + "context_tokens = 2048\n", "llm.context_tokens"),
        (OLLAMA + "timeout_seconds = 0\n", "timeout"),
        (OLLAMA.replace("127.0.0.1", "example.com"), "llm.base_url"),
        (OLLAMA.replace('model = "local"\n', ""), "llm.model"),
        (HOSTED, "SPOT64_TEST_LLM_KEY is required"),
    ],
)
def test_app_does_not_start_with_an_invalid_operator_config(
    db_session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, body: str, message: str
) -> None:
    monkeypatch.delenv("SPOT64_TEST_LLM_KEY", raising=False)
    monkeypatch.setenv(LLM_CONFIG_ENV, str(_llm_config(tmp_path, body)))
    with pytest.raises(LLMConfigurationError, match=f"^{LLM_CONFIG_ENV}: .*{message}"):
        with TestClient(app):
            pass


@pytest.mark.parametrize("name", ["missing.toml", None])
def test_app_does_not_start_without_the_operator_config_file(
    db_session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str | None
) -> None:
    monkeypatch.setenv(LLM_CONFIG_ENV, str(tmp_path / name) if name else "llm.toml")
    with pytest.raises(LLMConfigurationError, match=f"^{LLM_CONFIG_ENV}: "):
        with TestClient(app):
            pass


@pytest.mark.parametrize("body", [OLLAMA + "context_tokens = 4096\n", HOSTED])
def test_app_starts_with_a_valid_operator_config(
    db_session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, body: str
) -> None:
    monkeypatch.setenv("SPOT64_TEST_LLM_KEY", "test-key")
    monkeypatch.setenv(LLM_CONFIG_ENV, str(_llm_config(tmp_path, body)))
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200


def test_serve_exits_naming_an_invalid_context_size(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("spot64.cli.serve._select_install_engines", lambda: None)
    monkeypatch.setattr("spot64.cli.serve._require_engine_binary", lambda: None)
    monkeypatch.setenv(CONTEXT_TOKENS_ENV, "2048")
    with pytest.raises(SystemExit, match=CONTEXT_TOKENS_ENV):
        serve_command("127.0.0.1", 0, open_browser=False)
