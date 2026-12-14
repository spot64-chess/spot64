from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest

from spot64.explanations import assembly
from spot64.explanations.assembly import (
    resolve_explanation,
    run_with_explanation_provider,
    template_fallback_counts,
)
from spot64.explanations.board_lines import (
    resolve_board_lines_explanation,
    template_board_explanation,
)
from spot64.providers.llm import (
    ExplanationRequest,
    HostedExplanationAdapter,
    LLMConfigurationError,
    LLMExplanationProvider,
    LLMMessage,
    LLMProviderConfig,
    OllamaExplanationAdapter,
    create_llm_provider,
)
from spot64.providers.llm import config as llm_config
from spot64.providers.llm.adapters import DEFAULT_OLLAMA_CONTEXT_TOKENS, LLMProviderError
from spot64.providers.llm.client import DeadlineClient
from spot64.providers.llm.contracts import FrameChoiceRequest
from tests.unit.test_board_lines import _facts
from tests.unit.test_claim_text_grounding import MISSED_CAPTURE, _diagnosis


def _request() -> ExplanationRequest:
    return ExplanationRequest(
        messages=(
            LLMMessage(role="system", content="Return only structured explanation claims."),
            LLMMessage(role="user", content="Explain the supplied verified evidence."),
        )
    )


def _explanation() -> dict[str, object]:
    return {
        "claims": [
            {
                "text": "The verified move attacks the target.",
                "evidence_ref": "ev_1",
                "line": ["e2e4"],
                "certainty": "observed",
                "disclosure_level": 1,
            }
        ],
    }


def _assert_strict_schema(value: object) -> None:
    if isinstance(value, dict):
        assert "default" not in value
        properties = value.get("properties")
        if isinstance(properties, dict):
            required = value.get("required")
            assert isinstance(required, list)
            assert set(required) == set(properties)
        for child in value.values():
            _assert_strict_schema(child)
    elif isinstance(value, list):
        for child in value:
            _assert_strict_schema(child)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "choices", [(), ("{actor} reaches {entry}.", "Follow {actor} to {entry}.")]
)
async def test_ollama_adapter_uses_json_schema_and_parses_response(
    choices: tuple[str, ...],
) -> None:
    observed_request: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        observed_request.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={"message": {"content": json.dumps(_explanation())}},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = OllamaExplanationAdapter(
            base_url="http://localhost:11434",
            model="local-model",
            client=client,
            context_tokens=DEFAULT_OLLAMA_CONTEXT_TOKENS,
        )
        explanation = await adapter.generate(
            _request().model_copy(update={"claim_text_choices": choices})
        )

    assert observed_request["model"] == "local-model"
    assert observed_request["stream"] is False
    assert observed_request["think"] is False  # also without context_tokens
    response_schema = observed_request["format"]
    assert isinstance(response_schema, dict)
    assert response_schema["additionalProperties"] is False
    assert response_schema["$defs"]["ExplanationClaim"]["properties"]["text"].get("enum") == (
        list(choices) if choices else None
    )
    assert response_schema["properties"]["claims"].get("maxItems") == (1 if choices else None)
    assert explanation.claims[0].evidence_ref == "ev_1"


@pytest.mark.asyncio
async def test_hosted_adapter_uses_strict_function_calling_and_parses_response() -> None:
    observed_request: dict[str, object] = {}
    observed_authorization: str | None = None

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal observed_authorization
        observed_authorization = request.headers.get("Authorization")
        observed_request.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "function": {
                                        "name": "submit_grounded_explanation",
                                        "arguments": json.dumps(_explanation()),
                                    }
                                }
                            ]
                        }
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = HostedExplanationAdapter(
            base_url="https://llm.example.test",
            model="hosted-model",
            api_key="test-only-key",
            client=client,
        )
        request = _request().model_copy(
            update={
                "claim_text_choices": ("{fact:line-1}", "{fact:line-2}"),
                "max_selected_claims": 2,
            }
        )
        explanation = await adapter.generate(request)

    assert observed_authorization == "Bearer test-only-key"
    tools = observed_request["tools"]
    assert isinstance(tools, list)
    function = tools[0]["function"]
    assert function["strict"] is True
    assert function["parameters"]["properties"]["claims"]["maxItems"] == 2
    _assert_strict_schema(function["parameters"])
    assert observed_request["tool_choice"] == {
        "type": "function",
        "function": {"name": "submit_grounded_explanation"},
    }
    assert explanation.claims[0].line == ("e2e4",)


def _tool_call_response(name: str, arguments: str) -> httpx.Response:
    function = {"name": name, "arguments": arguments}
    return httpx.Response(
        200, json={"choices": [{"message": {"tool_calls": [{"function": function}]}}]}
    )


def _frame_request() -> FrameChoiceRequest:
    return FrameChoiceRequest(
        messages=(LLMMessage(role="user", content="Choose sentences."),),
        frame_ids=(1, 2, 3),
        opener_ids=(7,),
    )


@pytest.mark.asyncio
async def test_hosted_adapter_chooses_lesson_sentences_through_a_strict_function() -> None:
    observed: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        observed.update(json.loads(request.content))
        return _tool_call_response("submit_lesson_sentences", '{"frames": [2, 1], "opener": null}')

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = HostedExplanationAdapter(
            base_url="https://llm.example.test", model="m", api_key="test-only-key", client=client
        )
        choice = await adapter.choose_frames(_frame_request())

    assert choice == {"frames": [2, 1], "opener": None}
    tools = observed["tools"]
    assert isinstance(tools, list)
    function = tools[0]["function"]
    assert function["name"] == "submit_lesson_sentences" and function["strict"] is True
    parameters = function["parameters"]
    _assert_strict_schema(parameters)
    frames = parameters["properties"]["frames"]
    assert frames["items"] == {"type": "integer", "enum": [1, 2, 3]}
    assert "uniqueItems" not in frames
    assert parameters["properties"]["opener"] == {"type": ["integer", "null"], "enum": [None, 7]}
    assert observed["tool_choice"] == {
        "type": "function",
        "function": {"name": "submit_lesson_sentences"},
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("submit_grounded_explanation", '{"frames": [1], "opener": null}'),
        ("submit_lesson_sentences", '{"frames": [1], "opener": null'),
        ("submit_lesson_sentences", '{"frames": [1], "frames": [2], "opener": null}'),
        ("submit_lesson_sentences", '{"frames": [NaN], "opener": null}'),
    ],
)
async def test_hosted_adapter_rejects_a_malformed_sentence_choice(
    name: str, arguments: str
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return _tool_call_response(name, arguments)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = HostedExplanationAdapter(
            base_url="https://llm.example.test", model="m", api_key="test-only-key", client=client
        )
        with pytest.raises(LLMProviderError):
            await adapter.choose_frames(_frame_request())


@pytest.mark.asyncio
async def test_a_hosted_lesson_is_worded_from_checked_sentences(tmp_path: Path) -> None:
    case = MISSED_CAPTURE
    path = _operator_toml(tmp_path, "openai", "https://llm.example.test")
    tools: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        function = json.loads(request.content)["tools"][0]["function"]
        tools.append(function["name"])
        lead = function["parameters"]["properties"]["frames"]["items"]["enum"][0]
        return _tool_call_response(function["name"], json.dumps({"frames": [lead], "opener": None}))

    template, _ = await resolve_explanation(_diagnosis(), [case.evidence], case.fen, environment={})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        explanation, outcome = await resolve_explanation(
            _diagnosis(),
            [case.evidence],
            case.fen,
            environment={"SPOT64_LLM_CONFIG": str(path), "KEY": "secret"},
            client=client,
        )

    assert tools == ["submit_lesson_sentences"]
    assert (outcome.kind, outcome.model) == ("accepted", "openai/m")
    assert explanation.text and explanation.text != template.text


def test_template_configuration_requires_no_http_client() -> None:
    assert create_llm_provider(LLMProviderConfig(provider="template")) is None


def test_enabled_provider_without_http_client_is_rejected() -> None:
    configuration = LLMProviderConfig(
        provider="ollama",
        model="local-model",
        base_url="http://localhost:11434",
    )

    with pytest.raises(LLMConfigurationError, match="HTTP client"):
        create_llm_provider(configuration)


# The owned operator client uses llm.timeout_seconds, not httpx's 5 s.
# Lessons and the Analysis Board both reach the provider through
# run_with_explanation_provider, so these tests cover both paths.


def _operator_toml(tmp_path: Path, provider: str, base_url: str, extra: str = "") -> Path:
    path = tmp_path / "llm.toml"
    key = 'api_key_environment = "KEY"\n' if provider == "openai" else ""
    path.write_text(
        f'[llm]\nprovider = "{provider}"\nmodel = "m"\nbase_url = "{base_url}"\n{key}{extra}'
    )
    return path


async def _generate_or_fallback(provider: LLMExplanationProvider, _voice: object) -> str:
    try:
        await provider.generate(_request())
    except LLMProviderError:
        return "provider_error"
    return "narrator"


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["ollama", "openai"])
@pytest.mark.parametrize(("extra", "seconds"), [("", 180.0), ("timeout_seconds = 45\n", 45.0)])
async def test_the_owned_operator_client_uses_the_configured_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, provider: str, extra: str, seconds: float
) -> None:
    timeouts: list[httpx.Timeout] = []

    def recording_client(seconds: float) -> httpx.AsyncClient:
        client = DeadlineClient(seconds)
        timeouts.append(client.timeout)
        return client

    monkeypatch.setattr(assembly, "DeadlineClient", recording_client)
    path = _operator_toml(tmp_path, provider, "https://llm.example.com", extra)

    async def attempt(_provider: LLMExplanationProvider, _voice: object) -> str:
        return "narrator"

    result = await run_with_explanation_provider(
        "template",
        attempt,
        local_provider=None,
        environment={"SPOT64_LLM_CONFIG": str(path), "KEY": "secret"},
        client=None,
    )
    assert result == "narrator"
    assert timeouts == [httpx.Timeout(seconds)]


@asynccontextmanager
async def _slow_ollama(delay: float) -> AsyncIterator[str]:
    """A loopback Ollama that answers ``delay`` seconds after the request."""
    body = json.dumps({"message": {"content": json.dumps(_explanation())}}).encode()

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        head = await reader.readuntil(b"\r\n\r\n")
        length = next(
            int(line.split(b":", 1)[1])
            for line in head.split(b"\r\n")
            if line.lower().startswith(b"content-length:")
        )
        await reader.readexactly(length)
        await asyncio.sleep(delay)
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
            + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode()
            + body
        )
        with contextlib.suppress(ConnectionError):
            await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    async with server:
        yield f"http://127.0.0.1:{port}"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("delay", "timeout", "expected"),
    [(0.3, 2.0, "narrator"), (1.0, 0.2, "provider_error")],
)
async def test_an_operator_answer_is_kept_within_the_timeout_and_dropped_after_it(
    tmp_path: Path, delay: float, timeout: float, expected: str
) -> None:
    async with _slow_ollama(delay) as base_url:
        path = _operator_toml(tmp_path, "ollama", base_url, f"timeout_seconds = {timeout}\n")
        result = await run_with_explanation_provider(
            "template",
            _generate_or_fallback,
            local_provider=None,
            environment={"SPOT64_LLM_CONFIG": str(path)},
            client=None,
        )
    assert result == expected


# llm.timeout_seconds is one deadline over the whole request, not a limit per step.


@asynccontextmanager
async def _two_step_server(provider: str, delay: float) -> AsyncIterator[tuple[str, list[str]]]:
    """Answer correctly, but wait ``delay`` before the headers and again before the body."""
    content = json.dumps(_explanation())
    function = {"name": "submit_grounded_explanation", "arguments": content}
    answer: dict[str, object] = (
        {"message": {"content": content}}
        if provider == "ollama"
        else {"choices": [{"message": {"tool_calls": [{"function": function}]}}]}
    )
    body = json.dumps(answer).encode()
    sent: list[str] = []

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        with contextlib.suppress(ConnectionError):
            await asyncio.sleep(delay)
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode()
            )
            await writer.drain()
            sent.append("headers")
            await asyncio.sleep(delay)
            writer.write(body)
            await writer.drain()
            sent.append("body")
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    async with server:
        yield f"http://127.0.0.1:{port}", sent


async def _lesson_result(environment: dict[str, str]) -> tuple[bool, bool]:
    """(shows the template, counted timeout) for one lesson."""
    case = MISSED_CAPTURE
    template, _ = await resolve_explanation(_diagnosis(), [case.evidence], case.fen, environment={})
    before = template_fallback_counts().get("timeout", 0)
    shown, _ = await resolve_explanation(
        _diagnosis(), [case.evidence], case.fen, environment=environment
    )
    return shown == template, template_fallback_counts().get("timeout", 0) == before + 1


async def _board_result(environment: dict[str, str]) -> tuple[bool, bool]:
    """(shows the template, reports timeout) for one Analysis Board request."""
    facts = _facts("start", 3)
    template = template_board_explanation(facts)
    shown = await resolve_board_lines_explanation(facts, environment=environment)
    return (
        shown.source == "template" and shown.explanation == template,
        shown.outcome.kind == "timeout",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["ollama", "openai"])
@pytest.mark.parametrize("result", [_lesson_result, _board_result], ids=["lesson", "board"])
# Each wait is 0.4 s. The 30 s row proves that the whole answer is one the adapter accepts.
@pytest.mark.parametrize(("seconds", "expired"), [(0.6, True), (30, False)])
async def test_a_slow_answer_in_two_steps_ends_at_one_total_deadline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    result: Callable[[dict[str, str]], Awaitable[tuple[bool, bool]]],
    seconds: float,
    expired: bool,
) -> None:
    # Only HTTPS is accepted for openai; the test server speaks plain HTTP.
    monkeypatch.setattr(llm_config, "_validated_base_url", lambda url, **_kwargs: url)
    async with _two_step_server(provider, 0.4) as (base_url, sent):
        path = _operator_toml(tmp_path, provider, base_url, f"timeout_seconds = {seconds}\n")
        template, timed_out = await result({"SPOT64_LLM_CONFIG": str(path), "KEY": "secret"})
        assert ("body" in sent) is not expired
    assert timed_out is expired
    # The complete answer is not grounded, so the player sees the template in both cases.
    assert template
