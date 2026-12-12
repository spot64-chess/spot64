"""Unit coverage for resolve_explanation : the LLM path validated
before display, always falling back to the template floor on rejection.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from chess_lesson_spec import Diagnosis

from spot64.chess.analysis.models import StoredSentenceProofs
from spot64.explanations.assembly import resolve_explanation
from spot64.learning.evidence.models import Evidence
from spot64.providers.llm import LLMProviderError
from spot64.providers.llm.contracts import FrameChoiceRequest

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
async def test_operator_ollama_selects_numbered_sentences_and_saves_each_proof(
    tmp_path: Path,
) -> None:
    diagnosis, evidence = _diagnosis_and_evidence()
    config_path = _write_toml(
        tmp_path,
        '[llm]\nprovider = "ollama"\nmodel = "local"\nbase_url = "http://localhost:11434"\n',
    )

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        prompt = body["messages"][-1]["content"]
        played, best = (
            int(line.partition(". ")[0])
            for line in prompt.splitlines()
            if line.endswith(("You played e3.", "The engine preferred Nf3."))
        )
        properties = body["format"]["properties"]
        assert set(properties) == {"frames", "opener"}
        assert {played, best} <= set(properties["frames"]["items"]["enum"])
        return httpx.Response(
            200,
            json={"message": {"content": json.dumps({"frames": [best, played], "opener": None})}},
        )

    proofs: StoredSentenceProofs = []
    async with _mocked_client(handler) as client:
        explanation, outcome = await resolve_explanation(
            diagnosis,
            evidence,
            _FEN,
            environment={"SPOT64_LLM_CONFIG": str(config_path)},
            client=client,
            sentence_proofs=proofs,
        )

    assert outcome.kind == "accepted"
    assert explanation.text == "The engine preferred Nf3. You played e3."
    assert [(claim.evidence_ref, claim.line) for claim in explanation.claims] == [
        ("ev_1", ("g1f3",)),
        ("ev_1", ("e2e3",)),
    ]
    assert proofs == [[(len("The engine preferred Nf3."), 1)], [(len("You played e3."), 1)]]
    # The rule-built text stays beside the narrated one (LessonSpec 1.0).
    template, _ = await resolve_explanation(diagnosis, evidence, _FEN, environment={})
    assert explanation.deterministic_text == template.text != explanation.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text", ["{capture:best} and then retreats.", "Bxg5 lures and wins the queen."]
)
async def test_piece_gate_prose_payload_falls_back_without_saving_proofs(
    tmp_path: Path, text: str
) -> None:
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
                                    "text": text,
                                    "evidence_ref": "ev_1",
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

    proofs: StoredSentenceProofs = []
    async with _mocked_client(handler) as client:
        explanation, outcome = await resolve_explanation(
            diagnosis,
            evidence,
            _FEN,
            environment={"SPOT64_LLM_CONFIG": str(config_path)},
            client=client,
            sentence_proofs=proofs,
        )

    template, _ = await resolve_explanation(diagnosis, evidence, _FEN, environment={})
    assert explanation == template and not proofs
    assert (outcome.kind, outcome.reason) == ("rejected", "unrecognised_claim")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "content", ["not json", '{"frames":[1],"opener":null,"opener":null}', "NaN"]
)
async def test_a_malformed_generation_falls_back_to_the_template(
    tmp_path: Path, content: str
) -> None:
    diagnosis, evidence = _diagnosis_and_evidence()
    config_path = _write_toml(
        tmp_path,
        '[llm]\nprovider = "ollama"\nmodel = "local"\nbase_url = "http://localhost:11434"\n',
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"message": {"content": content}})

    async with _mocked_client(handler) as client:
        explanation, outcome = await resolve_explanation(
            diagnosis,
            evidence,
            _FEN,
            environment={"SPOT64_LLM_CONFIG": str(config_path)},
            client=client,
        )

    template, _ = await resolve_explanation(diagnosis, evidence, _FEN, environment={})
    assert explanation == template
    assert (outcome.kind, outcome.reason) == ("provider_error", None)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["no_offers", "expired"])
async def test_local_choice_does_not_dispatch_without_evidence_or_time(failure: str) -> None:
    class LocalChoice:
        model_identity = "ollama/fixture"

        async def choose_frames(self, request: FrameChoiceRequest) -> object:
            pytest.fail("no local request should have been sent")

    diagnosis, evidence = _diagnosis_and_evidence()
    if failure == "no_offers":
        evidence = [
            item.model_copy(update={"payload": {**item.payload, "focused_line": ["e1e8"]}})
            for item in evidence
        ]
    deadline = asyncio.get_running_loop().time() if failure == "expired" else None
    template, _ = await resolve_explanation(diagnosis, evidence, _FEN, environment={})
    explanation, outcome = await resolve_explanation(
        diagnosis, evidence, _FEN, local_provider=LocalChoice(), environment={}, deadline=deadline
    )
    assert explanation == template
    assert outcome.kind == ("invalid_evidence" if failure == "no_offers" else "timeout")


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["valid", "unverified", "unavailable", "operator"])
async def test_local_frame_choice_preserves_explicit_operator_precedence(
    outcome: str, tmp_path: Path
) -> None:
    attempted = False

    class LocalModel:
        model_identity = "ollama/fixture"

        async def choose_frames(self, request: FrameChoiceRequest) -> object:
            nonlocal attempted
            attempted = True
            assert "ev_1" not in request.messages[-1].content
            if outcome == "unavailable":
                raise LLMProviderError("fixture unavailable")
            ids = [0] if outcome == "unverified" else [request.frame_ids[0]]
            return {"frames": ids, "opener": None}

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
        assert explanation.text == "You played e3."
        assert explanation.claims[0].evidence_ref == "ev_1"
    else:
        assert explanation == template
