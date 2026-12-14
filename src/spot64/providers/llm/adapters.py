from __future__ import annotations

import json
import threading
from collections.abc import Mapping
from typing import Protocol, cast, runtime_checkable

import httpx
from pydantic import ValidationError

from spot64.providers.llm.contracts import (
    ExplanationRequest,
    FrameChoiceRequest,
    GeneratedExplanation,
)

# The narrator's answer reserve: the narrator model's ``num_predict``.
NARRATOR_NUM_PREDICT = 2048
# Ollama ``num_ctx`` for narrator calls. A request may use what the answer
# reserve leaves (``ollama_prompt_budget``). The smallest accepted context
# leaves the prompt as many tokens as the answer; a smaller one would trim or
# refuse requests that fit the default.
DEFAULT_OLLAMA_CONTEXT_TOKENS = 4096
MIN_OLLAMA_CONTEXT_TOKENS = 2 * NARRATOR_NUM_PREDICT
MAX_OLLAMA_CONTEXT_TOKENS = 131072


def ollama_prompt_budget(context_tokens: int) -> int:
    """Prompt tokens an Ollama request may use: ``num_ctx`` less the answer reserve."""
    return context_tokens - NARRATOR_NUM_PREDICT


@runtime_checkable
class PromptBudgeted(Protocol):
    """A provider that knows how many prompt tokens one request may use."""

    @property
    def prompt_token_budget(self) -> int: ...


class LLMExplanationProvider(Protocol):
    """Provider boundary for schema-constrained explanation generation."""

    @property
    def model_identity(self) -> str: ...

    async def generate(self, request: ExplanationRequest) -> GeneratedExplanation: ...


@runtime_checkable
class LLMFrameChoiceProvider(Protocol):
    """Provider capability used by the lesson route for every provider."""

    async def choose_frames(self, request: FrameChoiceRequest) -> object: ...


def require_frame_choice_provider(provider: object) -> LLMFrameChoiceProvider:
    """A missing capability is a wiring error, not a failed model response."""
    if not isinstance(provider, LLMFrameChoiceProvider):
        raise TypeError(f"{type(provider).__name__} must implement choose_frames for lessons")
    return provider


class LLMProviderError(RuntimeError):
    """Raised when an LLM provider cannot produce a valid structured response."""


class ExplanationDeadlineError(LLMProviderError):
    """The configured time budget expired before the explanation was ready."""


class ExplanationConsentWithdrawn(LLMProviderError):
    """The provider no longer has consent to dispatch this explanation."""


class RequestTooLargeError(LLMProviderError):
    """The request is over its provider's prompt budget, so it was not sent."""


def _schema(request: ExplanationRequest) -> dict[str, object]:
    schema = GeneratedExplanation.model_json_schema()
    if request.claim_text_choices:
        schema["$defs"]["ExplanationClaim"]["properties"]["text"]["enum"] = list(
            request.claim_text_choices
        )
        schema["properties"]["claims"]["maxItems"] = request.max_selected_claims
    return cast(dict[str, object], schema)


def _strict_schema(request: ExplanationRequest) -> dict[str, object]:
    schema = _schema(request)
    _require_all_properties(schema)
    return schema


def _require_all_properties(value: object) -> None:
    if isinstance(value, dict):
        properties = value.get("properties")
        if isinstance(properties, dict) and all(isinstance(key, str) for key in properties):
            value["required"] = list(properties)
        value.pop("default", None)
        for child in value.values():
            _require_all_properties(child)
    elif isinstance(value, list):
        for child in value:
            _require_all_properties(child)


def _messages(request: ExplanationRequest | FrameChoiceRequest) -> list[dict[str, str]]:
    return [message.model_dump() for message in request.messages]


def _response_object(response: httpx.Response, provider: str) -> Mapping[str, object]:
    try:
        body = cast(object, response.json())
    except json.JSONDecodeError as error:
        raise LLMProviderError(f"{provider} returned invalid JSON") from error
    if not isinstance(body, dict) or not all(isinstance(key, str) for key in body):
        raise LLMProviderError(f"{provider} returned a non-object response")
    return cast(Mapping[str, object], body)


def _required_object(value: object, field: str, provider: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise LLMProviderError(f"{provider} response lacks object field {field!r}")
    return cast(Mapping[str, object], value)


def _required_list(value: object, field: str, provider: str) -> list[object]:
    if not isinstance(value, list):
        raise LLMProviderError(f"{provider} response lacks list field {field!r}")
    return list(value)


def _parse_generated_explanation(raw: str, provider: str) -> GeneratedExplanation:
    try:
        return GeneratedExplanation.model_validate_json(raw)
    except ValidationError as error:
        raise LLMProviderError(f"{provider} returned an invalid explanation schema") from error


def _parse_frame_choice(raw: str, provider: str) -> object:
    """The choice as JSON; ``render_lesson_frame_choice`` checks its IDs and shape."""
    try:
        return json.loads(
            raw, object_pairs_hook=_strict_json_object, parse_constant=_reject_json_constant
        )
    except (ValueError, RecursionError) as error:
        raise LLMProviderError(f"{provider} returned invalid frame choice JSON") from error


def _strict_frame_schema(request: FrameChoiceRequest) -> dict[str, object]:
    """``response_schema`` within strict function calling: every property typed, no uniqueItems.

    A repeated ID is still accepted and shown once (``render_lesson_frame_choice``).
    """
    schema = request.response_schema()
    properties = cast(dict[str, dict[str, object]], schema["properties"])
    properties["frames"].pop("uniqueItems")
    properties["opener"]["type"] = ["integer", "null"]
    return schema


def _strict_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate key in frame choice")
    return obj


def _reject_json_constant(_: str) -> object:
    raise ValueError("Non-JSON value in frame choice")


class CallSlots:
    """Count Ollama explanations in flight across the process; never wait for a slot."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._in_flight = 0

    def try_acquire(self, capacity: int) -> bool:
        with self._lock:
            if self._in_flight >= capacity:
                return False
            self._in_flight += 1
            return True

    def release(self) -> None:
        with self._lock:
            self._in_flight -= 1


CALL_SLOTS = CallSlots()


class OllamaExplanationAdapter:
    """Ollama-compatible adapter using its JSON-schema response format."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        client: httpx.AsyncClient,
        context_tokens: int,
        max_concurrent_calls: int | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._client = client
        self._context_tokens = context_tokens
        # None: the caller holds the slot (LocalOllamaExplanationProvider).
        self._max_concurrent_calls = max_concurrent_calls

    @property
    def model_identity(self) -> str:
        return f"ollama/{self._model}"

    @property
    def prompt_token_budget(self) -> int:
        return ollama_prompt_budget(self._context_tokens)

    async def generate(self, request: ExplanationRequest) -> GeneratedExplanation:
        return _parse_generated_explanation(
            await self._content(request, _schema(request)), "Ollama"
        )

    async def choose_frames(self, request: FrameChoiceRequest) -> object:
        return _parse_frame_choice(
            await self._content(request, request.response_schema()), "Ollama"
        )

    async def _content(
        self, request: ExplanationRequest | FrameChoiceRequest, schema: dict[str, object]
    ) -> str:
        if self._max_concurrent_calls is None:
            return await self._request(request, schema)
        if not CALL_SLOTS.try_acquire(self._max_concurrent_calls):
            raise LLMProviderError("Ollama is busy with other explanations")
        try:
            return await self._request(request, schema)
        finally:
            CALL_SLOTS.release()

    async def _request(
        self, request: ExplanationRequest | FrameChoiceRequest, schema: dict[str, object]
    ) -> str:
        payload: dict[str, object] = {
            "model": self._model,
            "messages": _messages(request),
            "stream": False,
            "format": schema,
            # The narrator only words engine evidence; it must not reason.
            "think": False,
        }
        payload["options"] = {"num_ctx": self._context_tokens}
        try:
            response = await self._client.post(f"{self._base_url}/api/chat", json=payload)
            response.raise_for_status()
        except httpx.TimeoutException as error:
            raise ExplanationDeadlineError("Ollama explanation request timed out") from error
        except httpx.HTTPError as error:
            raise LLMProviderError("Ollama explanation request failed") from error

        body = _response_object(response, "Ollama")
        prompt_tokens = body.get("prompt_eval_count")
        if isinstance(prompt_tokens, int) and prompt_tokens >= self._context_tokens:
            # Ollama silently drops the start of a prompt that fills num_ctx.
            raise LLMProviderError("Ollama truncated the prompt to its context length")
        message = _required_object(body.get("message"), "message", "Ollama")
        content = message.get("content")
        if not isinstance(content, str):
            raise LLMProviderError("Ollama response lacks string message.content")
        return content


class HostedExplanationAdapter:
    """OpenAI-compatible adapter using strict function-calling output."""

    _TOOL_NAME = "submit_grounded_explanation"
    _FRAME_TOOL_NAME = "submit_lesson_sentences"

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str,
        client: httpx.AsyncClient,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._api_key = api_key
        self._client = client

    @property
    def model_identity(self) -> str:
        return f"openai/{self._model}"

    async def generate(self, request: ExplanationRequest) -> GeneratedExplanation:
        arguments = await self._function_arguments(
            request,
            self._TOOL_NAME,
            "Return the grounded explanation claim objects.",
            _strict_schema(request),
        )
        return _parse_generated_explanation(arguments, "Hosted provider")

    async def choose_frames(self, request: FrameChoiceRequest) -> object:
        arguments = await self._function_arguments(
            request,
            self._FRAME_TOOL_NAME,
            "Return the chosen lesson sentence IDs in order and an optional opener ID.",
            _strict_frame_schema(request),
        )
        return _parse_frame_choice(arguments, "Hosted provider")

    async def _function_arguments(
        self,
        request: ExplanationRequest | FrameChoiceRequest,
        tool_name: str,
        description: str,
        parameters: dict[str, object],
    ) -> str:
        """The JSON arguments of the one forced function call, as the provider sent them."""
        try:
            response = await self._client.post(
                f"{self._base_url}/v1/chat/completions",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={
                    "model": self._model,
                    "messages": _messages(request),
                    "tools": [
                        {
                            "type": "function",
                            "function": {
                                "name": tool_name,
                                "description": description,
                                "strict": True,
                                "parameters": parameters,
                            },
                        }
                    ],
                    "tool_choice": {"type": "function", "function": {"name": tool_name}},
                },
            )
            response.raise_for_status()
        except httpx.TimeoutException as error:
            raise ExplanationDeadlineError("Hosted explanation request timed out") from error
        except httpx.HTTPError as error:
            raise LLMProviderError("Hosted explanation request failed") from error

        body = _response_object(response, "Hosted provider")
        choices = _required_list(body.get("choices"), "choices", "Hosted provider")
        if not choices:
            raise LLMProviderError("Hosted provider returned no choices")
        choice = _required_object(choices[0], "choices[0]", "Hosted provider")
        message = _required_object(choice.get("message"), "message", "Hosted provider")
        tool_calls = _required_list(message.get("tool_calls"), "tool_calls", "Hosted provider")
        if not tool_calls:
            raise LLMProviderError("Hosted provider returned no function call")
        tool_call = _required_object(tool_calls[0], "tool_calls[0]", "Hosted provider")
        function = _required_object(tool_call.get("function"), "function", "Hosted provider")
        name = function.get("name")
        arguments = function.get("arguments")
        if name != tool_name or not isinstance(arguments, str):
            raise LLMProviderError("Hosted provider returned an unexpected function call")
        return arguments
