"""Unit coverage for resolve_explanation : the LLM path validated
before display, always falling back to the template floor on rejection.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from chess_lesson_spec import Diagnosis

from spot64.explanations.assembly import resolve_explanation
from spot64.learning.evidence.models import Evidence
from spot64.providers.llm import ExplanationRequest, GeneratedExplanation, LLMProviderError

_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


def _diagnosis_and_evidence() -> tuple[Diagnosis, list[Evidence]]:
    evidence = Evidence(
        evidence_id="ev_1",
        kind="missed_tactic",
        position_id="pos_1",
        engine_analysis_id="ea_1",
        claim="the fast-pass principal variation exposes a tactical opportunity",
        payload={
            "tactic_type": "knight_fork",
            "missed_type": "capture",
            "captured_square": "e7",
            "captured_piece": "q",
            "fork_square": "e7",
            "targets": [{"square": "d5", "piece": "q"}],
            "results_in_material_gain": True,
            "played_move": "e2e3",
            "before_fen": _FEN,
            "fast_analysis_id": "fast_1",
            "fast_line": ["g1f3"],
            "best_move": "g1f3",
            "focused_line": ["e7e5"],
        },
    )
    diagnosis = Diagnosis(
        primary="threat_processing.missed_capture", confidence=0.9, evidence_refs=["ev_1"]
    )
    return diagnosis, [evidence]


def _write_toml(tmp_path: Path, content: str) -> Path:
    config_path = tmp_path / "llm.toml"
    config_path.write_text(content)
    return config_path


def _mocked_client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_default_disabled_llm_renders_the_template() -> None:
    diagnosis, evidence = _diagnosis_and_evidence()

    explanation, _ = await resolve_explanation(diagnosis, evidence, _FEN, environment={})

    assert "e7" in explanation.text
    assert "Nf3" in explanation.text
    assert explanation.deterministic_text == explanation.text


@pytest.mark.asyncio
async def test_explicit_template_configuration_renders_the_template(tmp_path: Path) -> None:
    diagnosis, evidence = _diagnosis_and_evidence()
    config_path = _write_toml(tmp_path, '[llm]\nprovider = "template"\n')

    explanation, _ = await resolve_explanation(
        diagnosis,
        evidence,
        _FEN,
        environment={"SPOT64_LLM_CONFIG": str(config_path)},
    )

    assert "e7" in explanation.text


@pytest.mark.asyncio
async def test_grounded_generation_replaces_the_template(tmp_path: Path) -> None:
    diagnosis, evidence = _diagnosis_and_evidence()
    config_path = _write_toml(
        tmp_path,
        '[llm]\nprovider = "ollama"\nmodel = "local"\nbase_url = "http://localhost:11434"\n',
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": json.dumps(
                        {
                            "claims": [
                                {
                                    "text": "The {tactic} on {square:1} was there: "
                                    "{piece:2} was the target.",
                                    "evidence_ref": "ev_1",
                                    "line": ["g1f3"],
                                    "certainty": "observed",
                                    "disclosure_level": 1,
                                }
                            ]
                        }
                    )
                }
            },
        )

    async with _mocked_client(handler) as client:
        explanation, _ = await resolve_explanation(
            diagnosis,
            evidence,
            _FEN,
            environment={"SPOT64_LLM_CONFIG": str(config_path)},
            client=client,
        )

    # Slots are filled by code.
    assert explanation.text == (
        "The knight fork on e7 was there: the black queen on d5 was the target."
    )
    assert explanation.claims[0].evidence_ref == "ev_1"
    # The rule-built text stays beside the narrated one (LessonSpec 1.0).
    template, _ = await resolve_explanation(diagnosis, evidence, _FEN, environment={})
    assert explanation.deterministic_text == template.text != explanation.text


@pytest.mark.asyncio
async def test_ungrounded_generation_falls_back_to_the_template(tmp_path: Path) -> None:
    diagnosis, evidence = _diagnosis_and_evidence()
    config_path = _write_toml(
        tmp_path,
        '[llm]\nprovider = "ollama"\nmodel = "local"\nbase_url = "http://localhost:11434"\n',
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": json.dumps(
                        {
                            "claims": [
                                {
                                    "text": "Your queen on h4 was hanging.",
                                    "evidence_ref": "ev_unknown",
                                    "line": [],
                                    "certainty": "observed",
                                    "disclosure_level": 1,
                                }
                            ]
                        }
                    )
                }
            },
        )

    async with _mocked_client(handler) as client:
        explanation, _ = await resolve_explanation(
            diagnosis,
            evidence,
            _FEN,
            environment={"SPOT64_LLM_CONFIG": str(config_path)},
            client=client,
        )

    assert "e7" in explanation.text
    assert "Nf3" in explanation.text
    assert explanation.text != "Your queen on h4 was hanging."


@pytest.mark.asyncio
async def test_a_malformed_generation_falls_back_to_the_template(tmp_path: Path) -> None:
    diagnosis, evidence = _diagnosis_and_evidence()
    config_path = _write_toml(
        tmp_path,
        '[llm]\nprovider = "ollama"\nmodel = "local"\nbase_url = "http://localhost:11434"\n',
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"message": {"content": "not json"}})

    async with _mocked_client(handler) as client:
        explanation, _ = await resolve_explanation(
            diagnosis,
            evidence,
            _FEN,
            environment={"SPOT64_LLM_CONFIG": str(config_path)},
            client=client,
        )

    assert "e7" in explanation.text


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["valid", "unverified", "unavailable", "operator"])
async def test_local_wording_reuses_grounding_and_preserves_explicit_operator_precedence(
    outcome: str, tmp_path: Path
) -> None:
    attempted = False
    phrasing = "Developing with {move:L1:1} was the recorded alternative."

    class LocalModel:
        model_identity = "ollama/fixture"

        async def generate(self, request: ExplanationRequest) -> GeneratedExplanation:
            nonlocal attempted
            attempted = True
            assert "ev_1" in request.messages[-1].content
            if outcome == "unavailable":
                raise LLMProviderError("fixture unavailable")
            return GeneratedExplanation.model_validate(
                {
                    "claims": [
                        {
                            "text": phrasing,
                            "evidence_ref": "absent" if outcome == "unverified" else "ev_1",
                            "certainty": "observed",
                            "disclosure_level": 1,
                            "line": ["g1f3"],
                        }
                    ]
                }
            )

    diagnosis, evidence = _diagnosis_and_evidence()
    template, _ = await resolve_explanation(diagnosis, evidence, _FEN, environment={})
    environment: dict[str, str] = {}
    if outcome == "operator":
        operator = _write_toml(tmp_path, '[llm]\nprovider = "template"\n')
        environment["SPOT64_LLM_CONFIG"] = str(operator)
    explanation, _ = await resolve_explanation(
        diagnosis, evidence, _FEN, local_provider=LocalModel(), environment=environment
    )
    assert attempted is (outcome != "operator")
    if outcome == "valid":
        assert explanation.text == "Developing with Nf3 was the recorded alternative."
        assert explanation.claims[0].evidence_ref == "ev_1"
    else:
        assert explanation == template
