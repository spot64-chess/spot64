"""Unit coverage for the SPOT64_LLM_CONFIG-driven provider loader .

``load_configured_llm_provider`` is the single entry point that turns the
``SPOT64_LLM_CONFIG`` environment variable into an optional, deployment-
configured ``LLMExplanationProvider``. It is off by default: with the
variable unset, or pointed at an explicit ``provider = "template"``
configuration, it returns ``None`` and touches no client -- the caller must
render through the template floor. The default install therefore never
acquires a model dependency; enabling the LLM path is a deliberate,
operator-provided opt-in.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from chess_lesson_spec import Explanation

from spot64.explanations.assembly import (
    ExplanationOutcome,
    resolve_explanation,
    template_fallback_counts,
)
from spot64.providers.llm import (
    HostedExplanationAdapter,
    LLMConfigurationError,
    OllamaExplanationAdapter,
    load_configured_llm_provider,
)
from spot64.providers.llm.adapters import LLMProviderError
from spot64.providers.llm.config import MAX_CONCURRENT_CALLS_ENV, LLMProviderConfig
from spot64.providers.llm.contracts import ExplanationRequest, LLMMessage
from spot64.providers.llm.local_ollama import LocalOllamaExplanationProvider
from tests.unit.test_claim_text_grounding import MISSED_CAPTURE, _diagnosis


def _write_toml(tmp_path: Path, content: str) -> Path:
    config_path = tmp_path / "llm.toml"
    config_path.write_text(content)
    return config_path


def test_llm_config_absent_env_var_returns_none_without_reading_a_file() -> None:
    provider = load_configured_llm_provider(environment={})
    assert provider is None


def test_llm_config_explicit_template_provider_returns_none(tmp_path: Path) -> None:
    config_path = _write_toml(tmp_path, '[llm]\nprovider = "template"\n')
    provider = load_configured_llm_provider(environment={"SPOT64_LLM_CONFIG": str(config_path)})
    assert provider is None


@pytest.mark.asyncio
async def test_llm_config_selects_ollama_adapter_with_the_supplied_client(
    tmp_path: Path,
) -> None:
    config_path = _write_toml(
        tmp_path,
        '[llm]\nprovider = "ollama"\nmodel = "llama3"\nbase_url = "http://localhost:11434"\n',
    )
    async with httpx.AsyncClient() as client:
        provider = load_configured_llm_provider(
            client=client,
            environment={"SPOT64_LLM_CONFIG": str(config_path)},
        )
        assert isinstance(provider, OllamaExplanationAdapter)


@pytest.mark.asyncio
async def test_llm_config_selects_hosted_adapter_with_the_supplied_client(
    tmp_path: Path,
) -> None:
    config_path = _write_toml(
        tmp_path,
        '[llm]\nprovider = "openai"\n'
        'model = "gpt-4o-mini"\n'
        'base_url = "https://api.openai.com/v1"\n'
        'api_key_environment = "SPOT64_OPENAI_KEY"\n',
    )
    async with httpx.AsyncClient() as client:
        provider = load_configured_llm_provider(
            client=client,
            environment={
                "SPOT64_LLM_CONFIG": str(config_path),
                "SPOT64_OPENAI_KEY": "test-key",
            },
        )
        assert isinstance(provider, HostedExplanationAdapter)


@pytest.mark.asyncio
async def test_llm_config_enabled_without_a_client_is_rejected(tmp_path: Path) -> None:
    config_path = _write_toml(
        tmp_path,
        '[llm]\nprovider = "ollama"\nmodel = "llama3"\nbase_url = "http://localhost:11434"\n',
    )
    with pytest.raises(LLMConfigurationError, match="HTTP client is required"):
        load_configured_llm_provider(environment={"SPOT64_LLM_CONFIG": str(config_path)})


@pytest.mark.asyncio
async def test_llm_config_rejects_a_relative_config_path() -> None:
    async with httpx.AsyncClient() as client:
        with pytest.raises(LLMConfigurationError, match="must be absolute"):
            load_configured_llm_provider(
                client=client,
                environment={"SPOT64_LLM_CONFIG": "relative/llm.toml"},
            )


@pytest.mark.asyncio
async def test_llm_config_rejects_an_unsupported_provider_value(tmp_path: Path) -> None:
    config_path = _write_toml(tmp_path, '[llm]\nprovider = "anthropic"\n')
    async with httpx.AsyncClient() as client:
        with pytest.raises(LLMConfigurationError, match="template, ollama, or openai"):
            load_configured_llm_provider(
                client=client,
                environment={"SPOT64_LLM_CONFIG": str(config_path)},
            )


def _ollama_toml(tmp_path: Path, extra: str = "") -> Path:
    return _write_toml(
        tmp_path,
        '[llm]\nprovider = "ollama"\nmodel = "llama3"\n'
        f'base_url = "http://localhost:11434"\n{extra}',
    )


def _ollama_reply(prompt_tokens: int) -> httpx.Response:
    claim = {"text": "t", "evidence_ref": "ev_1", "disclosure_level": 1}
    return httpx.Response(
        200,
        json={
            "prompt_eval_count": prompt_tokens,
            "message": {"content": json.dumps({"claims": [claim]})},
        },
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(("extra", "context"), [("", 4096), ("context_tokens = 16384\n", 16384)])
async def test_llm_config_ollama_sends_num_ctx_and_rejects_a_filled_context(
    tmp_path: Path, extra: str, context: int
) -> None:
    """Without num_ctx the server default (4096) silently truncates the prompt."""
    sent: list[object] = []
    prompt_tokens = [context - 1, context]

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        assert body["think"] is False  # the narrator must not reason
        sent.append(body["options"])
        return _ollama_reply(prompt_tokens.pop(0))

    environment = {"SPOT64_LLM_CONFIG": str(_ollama_toml(tmp_path, extra))}
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = load_configured_llm_provider(client=client, environment=environment)
        assert isinstance(provider, OllamaExplanationAdapter)
        await provider.generate(_request())
        with pytest.raises(LLMProviderError, match="truncated"):
            await provider.generate(_request())
    assert sent == [{"num_ctx": context}, {"num_ctx": context}]


@pytest.mark.parametrize("value", ["2048", "4095", "131073", "true", '"12288"', "8192.0"])
def test_llm_config_rejects_an_invalid_context_tokens(tmp_path: Path, value: str) -> None:
    path = _ollama_toml(tmp_path, f"context_tokens = {value}\n")
    with pytest.raises(LLMConfigurationError, match="context_tokens"):
        LLMProviderConfig.from_toml(path)


def test_llm_config_rejects_context_tokens_for_a_hosted_provider(tmp_path: Path) -> None:
    path = _write_toml(
        tmp_path,
        '[llm]\nprovider = "openai"\nmodel = "m"\nbase_url = "https://api.example.com"\n'
        'api_key_environment = "KEY"\ncontext_tokens = 12288\n',
    )
    with pytest.raises(LLMConfigurationError, match="context_tokens"):
        LLMProviderConfig.from_toml(path)


def _request() -> ExplanationRequest:
    return ExplanationRequest(messages=(LLMMessage(role="user", content="evidence"),))


@pytest.mark.asyncio
@pytest.mark.parametrize("capacity", [1, 2])
async def test_operator_explanation_over_the_server_limit_gets_the_template(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capacity: int
) -> None:
    """Real HTTP calls hold every slot, so the next explanation does not wait."""
    monkeypatch.setenv(MAX_CONCURRENT_CALLS_ENV, str(capacity))
    entered = asyncio.Semaphore(0)
    release = asyncio.Event()
    chats = 0

    async def ollama(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal chats
        await reader.readuntil(b"\r\n\r\n")
        chats += 1
        entered.release()
        await release.wait()
        writer.write(b"HTTP/1.1 503 Busy\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        await writer.drain()
        writer.close()

    async def explain() -> tuple[Explanation, ExplanationOutcome]:
        # No ``client``: each explanation opens its own, as the server does.
        return await resolve_explanation(
            _diagnosis(), [MISSED_CAPTURE.evidence], MISSED_CAPTURE.fen
        )

    async def authorized() -> bool:
        return True

    template, _ = await resolve_explanation(
        _diagnosis(), [MISSED_CAPTURE.evidence], MISSED_CAPTURE.fen, environment={}
    )
    server = await asyncio.start_server(ollama, "127.0.0.1", 0)
    async with server:
        port = server.sockets[0].getsockname()[1]
        config_path = _write_toml(
            tmp_path,
            f'[llm]\nprovider = "ollama"\nmodel = "m"\nbase_url = "http://127.0.0.1:{port}"\n',
        )
        monkeypatch.setenv("SPOT64_LLM_CONFIG", str(config_path))
        expected = (template, ExplanationOutcome("provider_error", "ollama/m"))
        holders = [asyncio.create_task(explain()) for _ in range(capacity)]
        try:
            async with asyncio.timeout(10):
                for _ in holders:
                    await entered.acquire()
                before = template_fallback_counts().get("provider_error", 0)

                assert await explain() == expected
                assert template_fallback_counts()["provider_error"] == before + 1
                # The owner's local model shares the limit.
                with pytest.raises(LLMProviderError, match="busy"):
                    await LocalOllamaExplanationProvider("m", authorized).generate(_request())
            assert chats == capacity
            assert not any(holder.done() for holder in holders)
        finally:
            release.set()
            async with asyncio.timeout(10):
                results = await asyncio.gather(*holders, return_exceptions=True)
        assert results == [expected] * capacity
        # The slots are free again after failed calls: this one reaches the server.
        async with asyncio.timeout(10):
            await explain()
        assert chats == capacity + 1


@pytest.mark.asyncio
async def test_a_cancelled_operator_call_frees_its_slot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A new explanation cancels the player's running one; its slot must come back."""
    monkeypatch.setenv(MAX_CONCURRENT_CALLS_ENV, "1")
    entered = asyncio.Semaphore(0)

    async def ollama(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        entered.release()
        await reader.read()  # Returns when the cancelled call closes its connection.
        writer.close()

    server = await asyncio.start_server(ollama, "127.0.0.1", 0)
    async with server:
        port = server.sockets[0].getsockname()[1]
        config_path = _write_toml(
            tmp_path,
            f'[llm]\nprovider = "ollama"\nmodel = "m"\nbase_url = "http://127.0.0.1:{port}"\n',
        )
        monkeypatch.setenv("SPOT64_LLM_CONFIG", str(config_path))
        # The second call reaches the server only if cancelling the first freed the slot.
        for _ in range(2):
            call = asyncio.create_task(
                resolve_explanation(_diagnosis(), [MISSED_CAPTURE.evidence], MISSED_CAPTURE.fen)
            )
            reached = asyncio.create_task(entered.acquire())
            try:
                async with asyncio.timeout(10):
                    await asyncio.wait({call, reached}, return_when=asyncio.FIRST_COMPLETED)
                assert reached.done(), call
            finally:
                reached.cancel()
                call.cancel()
                async with asyncio.timeout(10):
                    await asyncio.wait({call, reached})
            assert call.cancelled()


@pytest.mark.asyncio
async def test_llm_config_rejects_an_invalid_server_limit(tmp_path: Path) -> None:
    environment = {"SPOT64_LLM_CONFIG": str(_ollama_toml(tmp_path)), MAX_CONCURRENT_CALLS_ENV: "0"}
    async with httpx.AsyncClient() as client:
        with pytest.raises(LLMConfigurationError, match=MAX_CONCURRENT_CALLS_ENV):
            load_configured_llm_provider(client=client, environment=environment)


def _openai_toml(tmp_path: Path, extra: str = "") -> Path:
    return _write_toml(
        tmp_path,
        '[llm]\nprovider = "openai"\nmodel = "m"\nbase_url = "https://api.example.com"\n'
        f'api_key_environment = "KEY"\n{extra}',
    )


@pytest.mark.parametrize("toml", [_ollama_toml, _openai_toml])
@pytest.mark.parametrize(
    ("extra", "seconds"),
    [("", 180.0), ("timeout_seconds = 30\n", 30.0), ("timeout_seconds = 600.0\n", 600.0)],
)
def test_llm_config_reads_the_operator_timeout(
    tmp_path: Path, toml: object, extra: str, seconds: float
) -> None:
    """The operator client needs more than httpx's 5 s default; 180 s matches local."""
    assert callable(toml)
    config = LLMProviderConfig.from_toml(toml(tmp_path, extra))
    assert config.timeout_seconds == seconds


@pytest.mark.parametrize("toml", [_ollama_toml, _openai_toml])
@pytest.mark.parametrize("value", ["0", "-1", "600.5", "true", '"30"', "nan", "inf", "-inf"])
def test_llm_config_rejects_an_invalid_operator_timeout(
    tmp_path: Path, toml: object, value: str
) -> None:
    assert callable(toml)
    with pytest.raises(LLMConfigurationError, match="timeout_seconds"):
        LLMProviderConfig.from_toml(toml(tmp_path, f"timeout_seconds = {value}\n"))


@pytest.mark.parametrize("toml", [_ollama_toml, _openai_toml])
@pytest.mark.parametrize("digits", [310, 5000], ids=["over-float", "over-int-digit-limit"])
def test_llm_config_rejects_a_huge_integer_operator_timeout(
    tmp_path: Path, toml: object, digits: int
) -> None:
    """A TOML integer has no range: 310 digits overflow float(), 5000 exceed int()'s limit."""
    assert callable(toml)
    with pytest.raises(LLMConfigurationError):
        LLMProviderConfig.from_toml(toml(tmp_path, f"timeout_seconds = {'9' * digits}\n"))
