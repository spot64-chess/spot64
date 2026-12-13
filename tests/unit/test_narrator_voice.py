"""Narrator voices change only the prose style; every slot check applies to each voice."""

from __future__ import annotations

from pathlib import Path

import pytest
from chess_lesson_spec import Diagnosis, ExplanationClaim

from spot64.explanations import assembly
from spot64.explanations.assembly import (
    NARRATOR_SYSTEM_PROMPT,
    narrator_system_prompt,
    resolve_explanation,
)
from spot64.explanations.board_lines import (
    BOARD_NARRATOR_SYSTEM_PROMPT,
    board_lines_request,
    board_narrator_system_prompt,
    resolve_board_lines_explanation,
    template_board_explanation,
)
from spot64.explanations.fact_sheet import fact_sheet_from_board, fact_sheet_from_lesson
from spot64.explanations.facts import build_narrator_facts
from spot64.explanations.settings import OPERATOR_LLM_CONFIG, LocalNarratorProvider
from spot64.explanations.slots import CHESS_PROSE, lesson_slot_catalogue
from spot64.explanations.voice import (
    DEFAULT_NARRATOR_VOICE,
    NARRATOR_VOICES,
    VOICE_FRAGMENTS,
    NarratorVoice,
    NarratorVoiceError,
    parse_narrator_voice,
    voice_rules,
)
from spot64.learning.evidence.models import Evidence
from spot64.providers.llm import ExplanationRequest, GeneratedExplanation
from spot64.providers.llm.config import LLMConfigurationError, LLMProviderConfig
from spot64.providers.llm.contracts import FrameChoiceRequest
from tests.unit.test_board_lines import _facts as _board_facts
from tests.unit.test_narrator_facts import _FEN, _missed_capture

_RAW_BOARD_CLAIM = "Line 1 wins a queen."


def _claim(text: str, evidence_ref: str, line: tuple[str, ...] = ()) -> ExplanationClaim:
    return ExplanationClaim(text=text, evidence_ref=evidence_ref, line=line, disclosure_level=1)


class _Provider:
    model_identity = "ollama/fixture"

    def __init__(self, *claims: ExplanationClaim) -> None:
        self.claims = claims
        self.requests: list[ExplanationRequest] = []

    async def generate(self, request: ExplanationRequest) -> GeneratedExplanation:
        self.requests.append(request)
        return GeneratedExplanation(claims=self.claims)


class _ChoiceProvider:
    model_identity = "ollama/fixture"

    def __init__(self) -> None:
        self.requests: list[FrameChoiceRequest] = []

    async def choose_frames(self, request: FrameChoiceRequest) -> object:
        self.requests.append(request)
        return {"frames": [request.frame_ids[0]], "opener": None}


def _lesson() -> tuple[Diagnosis, list[Evidence], _ChoiceProvider]:
    diagnosis, evidence = _missed_capture()
    return diagnosis, evidence, _ChoiceProvider()


def test_there_are_three_voices_and_coach_is_the_default() -> None:
    assert NARRATOR_VOICES == ("coach", "terse", "playful")
    assert DEFAULT_NARRATOR_VOICE == "coach"
    assert parse_narrator_voice(None) == "coach"
    with pytest.raises(NarratorVoiceError):
        parse_narrator_voice("pirate")
    with pytest.raises(NarratorVoiceError):
        parse_narrator_voice(1)


@pytest.mark.parametrize("voice", NARRATOR_VOICES)
def test_a_voice_fragment_adds_no_chess_fact_and_asks_for_no_reasoning(
    voice: NarratorVoice,
) -> None:
    fragment = VOICE_FRAGMENTS[voice]
    assert CHESS_PROSE.search(fragment) is None
    for word in ("think", "reason", "step by step", "analy", "calculat", "explain why"):
        assert word not in fragment.lower()
    assert len(voice_rules(voice)) < 400


@pytest.mark.parametrize("voice", NARRATOR_VOICES)
def test_each_voice_builds_a_valid_lesson_and_board_prompt(voice: NarratorVoice) -> None:
    diagnosis, evidence = _missed_capture()
    facts = build_narrator_facts(diagnosis, evidence, _FEN)
    system, slots = assembly._explanation_request(fact_sheet_from_lesson(facts), voice).messages
    assert system.role == "system"
    assert system.content == f"{NARRATOR_SYSTEM_PROMPT}\n{voice_rules(voice)}"
    assert system.content == narrator_system_prompt(voice)
    # The slot list does not depend on the voice.
    assert slots.content == lesson_slot_catalogue(fact_sheet_from_lesson(facts)).prompt()

    board = _board_facts("start", 3)
    system, slots = board_lines_request(fact_sheet_from_board(board), voice).messages
    assert system.content == f"{BOARD_NARRATOR_SYSTEM_PROMPT}\n{voice_rules(voice)}"
    assert system.content == board_narrator_system_prompt(voice)
    assert 'evidence_ref "line-1"' in slots.content
    assert 'evidence_ref "comparison"' not in slots.content


def test_voices_differ_only_in_the_last_line() -> None:
    prompts = {narrator_system_prompt(voice) for voice in NARRATOR_VOICES}
    assert len(prompts) == len(NARRATOR_VOICES)
    assert {prompt.rsplit("\n", 1)[0] for prompt in prompts} == {NARRATOR_SYSTEM_PROMPT}


@pytest.mark.asyncio
@pytest.mark.parametrize("voice", NARRATOR_VOICES)
async def test_local_voice_does_not_change_the_offered_sentences(voice: NarratorVoice) -> None:
    diagnosis, evidence, provider = _lesson()
    explanation, outcome = await resolve_explanation(
        diagnosis, evidence, _FEN, local_provider=provider, environment={}, voice=voice
    )
    assert outcome.kind == "accepted"
    assert "Bxg5" in explanation.text and "queen on g5" in explanation.text


@pytest.mark.asyncio
@pytest.mark.parametrize("voice", NARRATOR_VOICES)
async def test_each_voice_rejects_a_raw_chess_claim_on_the_board(voice: NarratorVoice) -> None:
    facts = _board_facts("start", 3)
    provider = _Provider(_claim(_RAW_BOARD_CLAIM, "line-1", ("e2e4",)))
    resolved = await resolve_board_lines_explanation(
        facts, local_provider=provider, environment={}, voice=voice
    )
    assert resolved.source == "template"
    assert resolved.fallback_reason == "unsupported_claim"
    assert resolved.explanation == template_board_explanation(facts)
    [request] = provider.requests
    assert request.messages[0].content == board_narrator_system_prompt(voice)


@pytest.mark.asyncio
async def test_without_a_voice_setting_the_default_voice_is_used() -> None:
    diagnosis, evidence, provider = _lesson()
    await resolve_explanation(diagnosis, evidence, _FEN, local_provider=provider, environment={})
    board = _Provider(_claim(_RAW_BOARD_CLAIM, "line-1", ("e2e4",)))
    await resolve_board_lines_explanation(
        _board_facts("start", 3), local_provider=board, environment={}
    )
    assert "only if it helps" in provider.requests[0].messages[0].content
    assert board.requests[0].messages[0].content == board_narrator_system_prompt("coach")
    assert narrator_system_prompt() == narrator_system_prompt("coach")


@pytest.mark.asyncio
async def test_the_local_grant_carries_its_voice_and_an_explicit_voice_wins() -> None:
    diagnosis, evidence, inner = _lesson()
    local = LocalNarratorProvider(inner, "terse")
    await resolve_explanation(diagnosis, evidence, _FEN, local_provider=local, environment={})
    await resolve_explanation(
        diagnosis, evidence, _FEN, local_provider=local, environment={}, voice="playful"
    )
    terse, playful = inner.requests
    assert "Skip the opener" in terse.messages[0].content
    assert "a fitting opener" in playful.messages[0].content
    assert terse.messages[1] == playful.messages[1]


def test_the_operator_config_reads_an_optional_voice() -> None:
    base: dict[object, object] = {
        "provider": "ollama",
        "model": "m",
        "base_url": "http://127.0.0.1:11434",
    }
    assert LLMProviderConfig._from_mapping(base).voice == "coach"
    assert LLMProviderConfig._from_mapping({**base, "voice": "terse"}).voice == "terse"
    assert LLMProviderConfig._from_mapping({"provider": "template"}).voice == "coach"
    with pytest.raises(LLMConfigurationError, match="llm.voice"):
        LLMProviderConfig._from_mapping({**base, "voice": "pirate"})
    with pytest.raises(LLMConfigurationError, match="llm.voice"):
        LLMProviderConfig._from_mapping({**base, "voice": 3})


@pytest.mark.asyncio
@pytest.mark.parametrize(("line", "voice"), [("", "coach"), ('voice = "playful"\n', "playful")])
async def test_the_operator_voice_reaches_the_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, line: str, voice: NarratorVoice
) -> None:
    config = tmp_path / "llm.toml"
    config.write_text(
        f'[llm]\nprovider = "ollama"\nmodel = "m"\nbase_url = "http://127.0.0.1:11434"\n{line}'
    )
    diagnosis, evidence, provider = _lesson()
    monkeypatch.setattr(assembly, "create_llm_provider", lambda *_args, **_kwargs: provider)
    await resolve_explanation(
        diagnosis, evidence, _FEN, environment={OPERATOR_LLM_CONFIG: str(config)}
    )
    fragment = {
        "coach": "only if it helps",
        "terse": "Skip the opener",
        "playful": "a fitting opener",
    }
    assert fragment[voice] in provider.requests[0].messages[0].content
