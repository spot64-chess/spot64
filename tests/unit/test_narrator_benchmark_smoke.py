"""The narrator benchmark resolves its pipeline paths and scores a position.

Nothing else in CI imports ``benchmarks/``; this catches a pipeline signature
change (such as a new NarratorFacts field) before an operator's GPU run does.
"""

import asyncio
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from benchmarks.narrator.run_benchmark import (
    _resolve,
    load_config,
    load_positions,
    run_one,
)
from spot64.explanations.validator import GroundedExplanationContext

ROOT = Path(__file__).resolve().parents[2]


def test_configured_pipeline_paths_score_the_first_position() -> None:
    config = load_config(ROOT / "benchmarks/narrator/narrator.toml")
    assert config.voice == "coach"
    position = load_positions(config.positions_file)[0]
    context_builder: Any = _resolve(config.grounding_context)
    entry: Any = _resolve(config.pipeline_entry)

    context = context_builder(position.diagnosis, list(position.evidence), position.fen)
    assert isinstance(context, GroundedExplanationContext)
    assert context.evidence

    # No provider: the pipeline returns the template floor without a model.
    explanation, outcome = asyncio.run(
        entry(
            position.diagnosis,
            list(position.evidence),
            position.fen,
            local_provider=None,
            environment={},
            voice=config.voice,
        )
    )
    assert explanation.text
    assert outcome.kind == "not_attempted"
    assert outcome.model is None


@pytest.mark.asyncio
@pytest.mark.parametrize("malformed", [False, True])
async def test_benchmark_records_the_local_choice_http_call(
    malformed: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = replace(load_config(ROOT / "benchmarks/narrator/narrator.toml"), request_overrides={})
    position = load_positions(config.positions_file)[0]
    sent: list[httpx.Request] = []
    choice = {}
    chosen_sentence = ""

    def reply(request: httpx.Request) -> httpx.Response:
        nonlocal choice, chosen_sentence
        sent.append(request)
        body = json.loads(request.content)
        first = body["format"]["properties"]["frames"]["items"]["enum"][0]
        choice = {"frames": [first, first], "opener": None}
        chosen_sentence = next(
            line.removeprefix(f"{first}. ")
            for line in body["messages"][-1]["content"].splitlines()
            if line.startswith(f"{first}. ")
        )
        return httpx.Response(
            200,
            json={
                "message": {"content": "not json" if malformed else json.dumps(choice)},
                "prompt_eval_count": 100,
                "eval_count": 12,
            },
        )

    monkeypatch.setattr(httpx, "AsyncHTTPTransport", lambda: httpx.MockTransport(reply))
    record = await run_one(
        config.models[0],
        position,
        0,
        config,
        _resolve(config.pipeline_entry),
        _resolve(config.grounding_context),
    )
    assert [request.url.path for request in sent] == ["/api/chat"]
    assert record["latency_s"] is not None and record["prompt_chars"] > 0
    assert (record["prompt_eval_count"], record["eval_count"]) == (100, 12)
    if malformed:
        assert record["outcome"] == "fallback" and record["fallback_reason"] == "provider_error"
        assert "invalid frame choice JSON" in record["provider_error"]
        assert record["frame_choice"] is None and not record["claims"]
    else:
        assert record["outcome"] == "accepted" and record["provider_error"] is None
        assert record["frame_choice"] == choice and "slots_used" not in record
        assert [claim["text"] for claim in record["claims"]] == [chosen_sentence]
        assert record["explanation_text"] == chosen_sentence
