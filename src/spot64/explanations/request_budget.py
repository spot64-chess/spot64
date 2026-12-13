"""How many prompt tokens a narrator request may use (#401).

A request goes to a provider only within that provider's budget
(``prompt_token_budget``):

- Ollama: ``num_ctx`` less the narrator's answer reserve
  (``NARRATOR_NUM_PREDICT``), so 2,048 at the default 4,096;
- any other provider: ``PROMPT_TOKEN_TARGET``.

Builders first trim optional facts in ``TRIM_ORDER`` (``fact_sheet``), then the
lowest-ranked sentences, and take the first request within the budget
(``fitted``). A request still over it is refused before dispatch
(``check_prompt_budget``); the player gets the built-in wording.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from spot64.providers.llm.adapters import PromptBudgeted, RequestTooLargeError
from spot64.providers.llm.contracts import ExplanationRequest, FrameChoiceRequest

# Budget for providers without a known context. The estimate divides characters
# by PROMPT_CHARS_PER_TOKEN, set below the lowest ratio measured with gemma4-12b,
# qwen3.5-9b and granite4.2-8b (2.58, prompt_eval_count including the chat template).
PROMPT_TOKEN_TARGET = 2000
PROMPT_CHARS_PER_TOKEN = 2.4


def estimated_prompt_tokens(request: ExplanationRequest | FrameChoiceRequest) -> int:
    """An upper estimate of a request's prompt tokens (characters / PROMPT_CHARS_PER_TOKEN)."""
    characters = sum(len(message.content) for message in request.messages)
    return -(-characters * 10 // int(PROMPT_CHARS_PER_TOKEN * 10))


def prompt_token_budget(provider: object) -> int:
    """The prompt tokens one request to ``provider`` may use."""
    if isinstance(provider, PromptBudgeted):
        return provider.prompt_token_budget
    return PROMPT_TOKEN_TARGET


def check_prompt_budget(request: ExplanationRequest | FrameChoiceRequest, budget: int) -> None:
    """Refuse a request over ``budget`` before it is sent."""
    if (tokens := estimated_prompt_tokens(request)) > budget:
        raise RequestTooLargeError(
            f"Request needs about {tokens} prompt tokens; the budget is {budget}"
        )


def fitted[T](
    candidates: Iterable[T],
    request: Callable[[T], ExplanationRequest | FrameChoiceRequest],
    budget: int,
) -> T:
    """The first candidate whose request is within ``budget``, else the last one.

    ``candidates`` go from the complete request to the most trimmed one, so the
    result is deterministic. The last candidate may still be over the budget;
    ``check_prompt_budget`` then refuses it before dispatch.
    """
    last: T | None = None
    for candidate in candidates:
        if estimated_prompt_tokens(request(candidate)) <= budget:
            return candidate
        last = candidate
    if last is None:
        raise ValueError("No request to fit")
    return last
