"""The default Ollama context fits the longest narrator prompt plus an answer.

Ollama silently drops the start of a prompt that fills ``num_ctx``, so the
default window must hold the largest prompt of either kind plus the output
budget: the lesson prompt for every fixture diagnosis, and the Analysis Board
prompt for every recorded position at the largest MultiPV the endpoint allows
(the hint MultiPV). The test needs no tokenizer: it bounds tokens from
characters with ``request_budget.estimated_prompt_tokens`` (2.4 characters per
token). The prompt is the system prompt and slot list, not the facts JSON.
"""

from __future__ import annotations

import json
from pathlib import Path

import chess
import pytest

from spot64.chess.analysis.models import EngineAnalysis
from spot64.explanations import assembly, request_budget
from spot64.explanations.board_lines import (
    board_lines_request,
    build_board_lines_facts,
    scored_legal_lines,
)
from spot64.explanations.fact_sheet import fact_sheet_from_board, fact_sheet_from_lesson
from spot64.explanations.facts import build_narrator_facts
from spot64.providers.llm import local_ollama
from spot64.providers.llm.adapters import DEFAULT_OLLAMA_CONTEXT_TOKENS, NARRATOR_NUM_PREDICT
from spot64.providers.llm.config import LLMProviderConfig
from spot64.providers.llm.contracts import ExplanationRequest, LLMMessage
from spot64.providers.stockfish.pool import HINT_MULTIPV
from tests.unit.test_narrator_facts import _CASES, _diagnoses

BOARD_RECORDING = json.loads(
    (Path(__file__).parents[1] / "fixtures/analysis_board_lines.json").read_text(encoding="utf-8")
)


def _characters(request: ExplanationRequest) -> int:
    return sum(len(message.content) for message in request.messages)


def _estimated_tokens(characters: int) -> int:
    message = LLMMessage(role="user", content="x" * characters)
    return request_budget.estimated_prompt_tokens(ExplanationRequest(messages=(message,)))


async def _longest_lesson_prompt() -> tuple[int, str]:
    longest = (0, "")
    for case_id, board, evidence, played, swing in _CASES:
        for diagnosis in await _diagnoses(evidence, played, swing):
            facts = build_narrator_facts(diagnosis, evidence, board.fen())
            request = assembly._explanation_request(fact_sheet_from_lesson(facts))
            longest = max(longest, (_characters(request), case_id))
    return longest


def _longest_board_prompt() -> tuple[int, str]:
    # The endpoint explains at most the hint MultiPV lines; the recording holds that many.
    assert BOARD_RECORDING["multipv"] >= HINT_MULTIPV
    longest = (0, "")
    for name, entry in BOARD_RECORDING["positions"].items():
        board = chess.Board(entry["fen"])
        analysis = EngineAnalysis.from_search(
            board, config=entry["config"], raw_result=entry["raw_result"]
        )
        lines = scored_legal_lines(board, analysis)[:HINT_MULTIPV]
        request = board_lines_request(fact_sheet_from_board(build_board_lines_facts(board, lines)))
        longest = max(longest, (_characters(request), f"board {name} MultiPV {len(lines)}"))
    return longest


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["lesson", "board"])
async def test_default_context_fits_the_longest_prompt_and_the_output_budget(kind: str) -> None:
    if kind == "lesson":
        characters, case_id = await _longest_lesson_prompt()
    else:
        characters, case_id = _longest_board_prompt()
    assert characters > len(assembly.NARRATOR_SYSTEM_PROMPT), "no fixture prompt was built"
    needed = _estimated_tokens(characters) + NARRATOR_NUM_PREDICT
    for window in (
        DEFAULT_OLLAMA_CONTEXT_TOKENS,
        local_ollama.LocalOllamaLimits.from_environment({}).context_tokens,
        LLMProviderConfig(provider="ollama").context_tokens,
    ):
        assert needed <= window, (
            f"{case_id}: {characters} chars is about {_estimated_tokens(characters)} tokens; "
            f"plus {NARRATOR_NUM_PREDICT} output tokens exceeds num_ctx {window}"
        )


def test_the_prompt_size_target_plus_the_answer_fits_the_default_context() -> None:
    """test_narrator_prompt_size keeps every prompt, in every voice, under the target."""
    target = request_budget.PROMPT_TOKEN_TARGET
    assert target + NARRATOR_NUM_PREDICT <= DEFAULT_OLLAMA_CONTEXT_TOKENS
