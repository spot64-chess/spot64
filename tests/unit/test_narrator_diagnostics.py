"""Narrator attempts, accepts and fallbacks per pipeline, and their endpoint."""

from __future__ import annotations

import threading

import pytest
from chess_lesson_spec import ExplanationClaim
from fastapi.testclient import TestClient

from spot64.api.app import app
from spot64.explanations.assembly import (
    NARRATOR_PIPELINES,
    ExplanationOutcome,
    NarratorCounts,
    NarratorPipeline,
    narrator_counts,
    record_narrator_attempt,
    record_narrator_outcome,
    resolve_explanation,
    template_fallback_counts,
)
from spot64.explanations.board_lines import resolve_board_lines_explanation
from spot64.providers.llm import LLMProviderError
from spot64.providers.llm.contracts import FrameChoiceRequest
from tests.unit.test_board_lines import _claim as _board_claim
from tests.unit.test_board_lines import _facts as _board_facts
from tests.unit.test_board_lines import _Provider as _BoardProvider
from tests.unit.test_claim_text_grounding import MISSED_CAPTURE, _diagnosis


def _delta(
    before: dict[NarratorPipeline, NarratorCounts], pipeline: NarratorPipeline
) -> tuple[int, int, dict[str, int]]:
    after = narrator_counts()[pipeline]
    old = before[pipeline]
    fallbacks = {
        reason: count - old.fallbacks.get(reason, 0)
        for reason, count in after.fallbacks.items()
        if count != old.fallbacks.get(reason, 0)
    }
    return after.attempts - old.attempts, after.accepted - old.accepted, fallbacks


def _unchanged(before: dict[NarratorPipeline, NarratorCounts], pipeline: NarratorPipeline) -> bool:
    return _delta(before, pipeline) == (0, 0, {})


@pytest.mark.asyncio
async def test_missing_local_choice_capability_is_not_counted_as_model_unavailability() -> None:
    before = narrator_counts()
    with pytest.raises(TypeError, match="must implement choose_frames"):
        await resolve_explanation(
            _diagnosis(),
            [MISSED_CAPTURE.evidence],
            MISSED_CAPTURE.fen,
            local_provider=_BoardProvider(None),
            environment={},
        )
    assert narrator_counts()["lesson"].fallbacks == before["lesson"].fallbacks


async def _lesson(choice_kind: str) -> ExplanationOutcome:
    class ChoiceProvider:
        model_identity = "ollama/fixture"

        async def choose_frames(self, request: FrameChoiceRequest) -> object:
            if choice_kind == "provider_error":
                raise LLMProviderError("model unavailable")
            return {
                "frames": [request.frame_ids[0] if choice_kind == "valid" else 0],
                "opener": None,
            }

    _, outcome = await resolve_explanation(
        _diagnosis(),
        [MISSED_CAPTURE.evidence],
        MISSED_CAPTURE.fen,
        local_provider=ChoiceProvider(),
        environment={},
    )
    return outcome


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("choice_kind", "kind", "reason", "expected"),
    [
        ("valid", "accepted", None, (1, 1, {})),
        ("unknown", "rejected", "unsupported_claim", (1, 0, {"unsupported_claim": 1})),
        ("provider_error", "provider_error", None, (1, 0, {"provider_error": 1})),
    ],
)
async def test_lesson_pipeline_counts_each_outcome(
    choice_kind: str, kind: str, reason: str | None, expected: tuple[int, int, dict[str, int]]
) -> None:
    before = narrator_counts()
    outcome = await _lesson(choice_kind)
    assert (outcome.kind, outcome.model, outcome.reason) == (
        kind,
        "ollama/fixture",
        reason,
    )
    assert _delta(before, "lesson") == expected
    assert _unchanged(before, "board")


@pytest.mark.asyncio
async def test_template_only_resolution_counts_no_attempt() -> None:
    before = narrator_counts()
    _, outcome = await resolve_explanation(
        _diagnosis(), [MISSED_CAPTURE.evidence], MISSED_CAPTURE.fen, environment={}
    )
    board = await resolve_board_lines_explanation(_board_facts("start", 3), environment={})
    assert outcome == board.outcome == ExplanationOutcome("not_attempted")
    assert _unchanged(before, "lesson")
    assert _unchanged(before, "board")
    counts = narrator_counts()
    for pipeline in ("lesson", "board"):
        assert counts[pipeline].not_attempted == before[pipeline].not_attempted + 1


@pytest.mark.asyncio
async def test_lesson_deadline_counts_separately_from_provider_error() -> None:
    class TimedOutProvider:
        model_identity = "ollama/test-narrator"

        async def choose_frames(self, request: FrameChoiceRequest) -> object:
            raise TimeoutError

    before = narrator_counts()
    _, outcome = await resolve_explanation(
        _diagnosis(),
        [MISSED_CAPTURE.evidence],
        MISSED_CAPTURE.fen,
        local_provider=TimedOutProvider(),
        environment={},
    )
    assert outcome == ExplanationOutcome("timeout", TimedOutProvider.model_identity)
    assert _delta(before, "lesson") == (1, 0, {"timeout": 1})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("claims", "expected"),
    [
        (
            (
                _board_claim("{fact:line-1}", "line-1", ()),
                _board_claim("{fact:line-2}", "line-2", ()),
                _board_claim("{fact:line-3}", "line-3", ()),
            ),
            (1, 1, {}),
        ),
        (
            (_board_claim("Line 1 wins a queen.", "line-1", ("e2e4",)),),
            (1, 0, {"unsupported_claim": 1}),
        ),
        (None, (1, 0, {"provider_error": 1})),
    ],
)
async def test_board_pipeline_counts_each_outcome(
    claims: tuple[ExplanationClaim, ...] | None, expected: tuple[int, int, dict[str, int]]
) -> None:
    before = narrator_counts()
    resolved = await resolve_board_lines_explanation(
        _board_facts("start", 3), local_provider=_BoardProvider(claims), environment={}
    )
    assert resolved.source == ("narrator" if expected[1] else "template")
    assert _delta(before, "board") == expected
    assert _unchanged(before, "lesson")


def test_fallback_rate_is_fallbacks_per_attempt() -> None:
    assert NarratorCounts(0, 0, {}, 5).fallback_rate is None
    counts = NarratorCounts(4, 1, {"provider_error": 1, "unknown_slot": 2}, 5)
    assert counts.fallback_total == 3
    assert counts.fallback_rate == 0.75


def test_template_fallback_counts_sum_all_pipelines() -> None:
    before = template_fallback_counts().get("provider_error", 0)
    outcome = ExplanationOutcome("provider_error", "ollama/fixture")
    for pipeline in NARRATOR_PIPELINES:
        record_narrator_attempt(pipeline)
        record_narrator_outcome(outcome, pipeline, started=True)
    assert template_fallback_counts()["provider_error"] == before + 3


def test_counters_are_thread_safe() -> None:
    before = narrator_counts()

    outcome = ExplanationOutcome("accepted", "ollama/fixture")

    def work() -> None:
        for _ in range(500):
            record_narrator_attempt("board")
            record_narrator_outcome(outcome, "board", started=True)

    threads = [threading.Thread(target=work) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert _delta(before, "board") == (4000, 4000, {})


def _client(host: str) -> TestClient:
    return TestClient(app, client=(host, 50000))


@pytest.mark.parametrize("host", ["127.0.0.1", "::1"])
def test_endpoint_reports_counts_and_rate_per_pipeline(host: str) -> None:
    record_narrator_attempt("lesson")
    record_narrator_outcome(
        ExplanationOutcome("rejected", "ollama/fixture", "unknown_slot"), "lesson", started=True
    )
    before = narrator_counts()["lesson"]
    # A request over the prompt budget is refused before the model sees it.
    record_narrator_attempt("lesson")
    record_narrator_outcome(
        ExplanationOutcome("not_attempted", "ollama/fixture", "request_too_large"),
        "lesson",
        started=True,
    )
    response = _client(host).get("/v1/diagnostics/narrator")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert set(body) == set(NARRATOR_PIPELINES)
    counts = narrator_counts()
    for pipeline in NARRATOR_PIPELINES:
        expected = counts[pipeline]
        assert body[pipeline] == {
            "attempts": expected.attempts,
            "accepted": expected.accepted,
            "not_attempted": expected.not_attempted,
            "fallbacks": expected.fallback_total,
            "fallback_rate": expected.fallback_rate,
            "fallbacks_by_reason": expected.fallbacks,
            "not_attempted_by_reason": expected.not_attempted_by_reason,
        }
    assert body["lesson"]["fallbacks_by_reason"]["unknown_slot"] >= 1
    after = counts["lesson"]
    assert after.attempts == before.attempts
    assert after.fallbacks == before.fallbacks
    assert after.not_attempted == before.not_attempted + 1
    refused = after.not_attempted_by_reason["request_too_large"]
    assert refused == before.not_attempted_by_reason.get("request_too_large", 0) + 1
    assert body["lesson"]["fallback_rate"] is not None


@pytest.mark.parametrize("host", ["192.168.1.20", "testclient"])
def test_endpoint_refuses_other_hosts(host: str) -> None:
    response = _client(host).get("/v1/diagnostics/narrator")
    assert response.status_code == 403
