"""Resolve the client-visible explanation for a diagnosis.

The template floor (``explanations/templates/provider.py``) is always
computed and is the default explanation. A local model chooses from checked
sentences; an explicitly configured hosted provider returns slot-based claims
that ``explanations/validator.py`` checks against the diagnosis's evidence.
An unusable reply falls back to the template rather than surfacing an error or
a partial explanation. Each fallback is logged with its reason code (never
evidence contents) and counted in-process. Attempts, accepts and non-attempts
are counted per pipeline
(lessons, Analysis Board lines and Game Review branches), so the fallback rate is visible
via ``narrator_counts`` and ``GET /v1/diagnostics/narrator``.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from collections import Counter
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path
from typing import Literal

import chess
import httpx
from chess_lesson_spec import Diagnosis, Explanation

from spot64.chess.analysis.models import StoredSentenceProofs
from spot64.explanations.citations import lesson_citations
from spot64.explanations.fact_sheet import (
    LessonFactSheet,
    fact_sheet_from_lesson,
    trimmed_sheets,
    verified_lines_by_evidence,
)
from spot64.explanations.facts import NarratorFactsError, build_narrator_facts
from spot64.explanations.lesson_frames import (
    LessonFrameOffers,
    lesson_frame_menus,
    render_lesson_frame_choice,
)
from spot64.explanations.request_budget import (
    check_prompt_budget,
    fitted,
    prompt_token_budget,
)
from spot64.explanations.settings import OPERATOR_LLM_CONFIG, LocalNarratorProvider
from spot64.explanations.slots import lesson_slot_catalogue
from spot64.explanations.templates.provider import TemplateExplanationProvider
from spot64.explanations.validator import (
    GroundedExplanationContext,
    GroundedExplanationValidationError,
    RejectionReason,
    validate_generated_explanation,
)
from spot64.explanations.voice import DEFAULT_NARRATOR_VOICE, NarratorVoice, with_voice
from spot64.learning.evidence.models import Evidence
from spot64.providers.llm import ExplanationRequest, LLMMessage, LLMProviderError
from spot64.providers.llm.adapters import (
    ExplanationConsentWithdrawn,
    ExplanationDeadlineError,
    LLMExplanationProvider,
    RequestTooLargeError,
    require_frame_choice_provider,
)
from spot64.providers.llm.client import DeadlineClient
from spot64.providers.llm.config import LLMProviderConfig, create_llm_provider
from spot64.providers.llm.contracts import FrameChoiceRequest, GeneratedExplanation
from spot64.providers.llm.local_ollama import LocalOllamaExplanationProvider, LocalOllamaLimits

logger = logging.getLogger(__name__)

# Why a configured model was not asked: the request was over its prompt budget.
NotAttemptedReason = Literal["request_too_large"]
OutcomeReason = RejectionReason | NotAttemptedReason
TemplateFallbackReason = OutcomeReason | Literal["provider_error", "timeout"]
ExplanationOutcomeKind = Literal[
    "accepted", "not_attempted", "rejected", "timeout", "provider_error", "invalid_evidence"
]

NarratorPipeline = Literal["lesson", "board", "review"]
NARRATOR_PIPELINES: tuple[NarratorPipeline, ...] = ("lesson", "board", "review")


@dataclass(frozen=True)
class ExplanationOutcome:
    """Where an explanation's wording came from, independent of LessonSpec."""

    kind: ExplanationOutcomeKind
    model: str | None = None
    # A rejection's reason, or ``request_too_large`` for a request a model was not sent.
    reason: OutcomeReason | None = None

    @property
    def fallback_reason(self) -> TemplateFallbackReason | None:
        if self.kind in ("rejected", "not_attempted"):
            return self.reason
        if self.kind in ("timeout", "provider_error", "invalid_evidence"):
            return self.kind
        return None


def outcome_for_failure(
    error: GroundedExplanationValidationError | LLMProviderError, model: str
) -> ExplanationOutcome:
    if isinstance(error, GroundedExplanationValidationError):
        return ExplanationOutcome("rejected", model, error.reason)
    if isinstance(error, RequestTooLargeError):
        # The model never saw it: not counted against the model's acceptance.
        return ExplanationOutcome("not_attempted", model, "request_too_large")
    if isinstance(error, ExplanationConsentWithdrawn):
        return ExplanationOutcome("not_attempted")
    if isinstance(error, ExplanationDeadlineError):
        return ExplanationOutcome("timeout", model)
    return ExplanationOutcome("provider_error", model)


@dataclass
class _PipelineTally:
    attempts: int = 0
    accepted: int = 0
    not_attempted: int = 0
    fallbacks: Counter[str] = field(default_factory=Counter)
    not_attempted_reasons: Counter[str] = field(default_factory=Counter)


@dataclass(frozen=True)
class NarratorCounts:
    """One pipeline's narrator outcomes since process start (counts only, no evidence).

    ``attempts`` counts every provider attempt. Each finished attempt adds one
    to ``accepted`` or to one fallback reason, so the two sum to ``attempts``
    except for attempts still in flight or ended by an unexpected exception.
    """

    attempts: int
    accepted: int
    fallbacks: dict[str, int]
    not_attempted: int
    # Non-attempts with a reason, such as a request over its prompt budget.
    not_attempted_by_reason: dict[str, int] = field(default_factory=dict)

    @property
    def fallback_total(self) -> int:
        return sum(self.fallbacks.values())

    @property
    def fallback_rate(self) -> float | None:
        """Fallbacks per attempt; ``None`` before the first attempt."""
        return self.fallback_total / self.attempts if self.attempts else None


_tallies: dict[NarratorPipeline, _PipelineTally] = {
    pipeline: _PipelineTally() for pipeline in NARRATOR_PIPELINES
}
_tallies_lock = threading.Lock()


def record_narrator_attempt(pipeline: NarratorPipeline = "lesson") -> None:
    """Count one narrator attempt: a configured provider is about to be used."""
    with _tallies_lock:
        _tallies[pipeline].attempts += 1


def record_narrator_outcome(
    outcome: ExplanationOutcome, pipeline: NarratorPipeline, *, started: bool = False
) -> None:
    """Finish an in-flight attempt or count an explanation without a provider."""
    reason = outcome.fallback_reason
    with _tallies_lock:
        tally = _tallies[pipeline]
        if outcome.kind == "not_attempted":
            tally.not_attempted += 1
            if outcome.reason is not None:
                tally.not_attempted_reasons[outcome.reason] += 1
            if started:
                tally.attempts -= 1
        elif outcome.kind == "accepted":
            tally.accepted += 1
        elif reason is not None:
            tally.fallbacks[reason] += 1
    if reason is None:
        return
    logger.info(
        "Explanation generation fell back to the template: pipeline=%s reason=%s",
        pipeline,
        reason,
        extra={
            "event": "explanation_template_fallback",
            "pipeline": pipeline,
            "reason": reason,
        },
    )


def template_fallback_counts() -> dict[str, int]:
    """Template fallbacks by reason code since process start, summed over pipelines."""
    total: Counter[str] = Counter()
    with _tallies_lock:
        for tally in _tallies.values():
            total.update(tally.fallbacks)
    return dict(total)


def narrator_counts() -> dict[NarratorPipeline, NarratorCounts]:
    """A consistent snapshot of every pipeline's counts since process start."""
    with _tallies_lock:
        return {
            pipeline: NarratorCounts(
                tally.attempts,
                tally.accepted,
                dict(tally.fallbacks),
                tally.not_attempted,
                dict(tally.not_attempted_reasons),
            )
            for pipeline, tally in _tallies.items()
        }


# The explanation is displayed immediately, not gated behind a progressive
# hint ladder, so any claim's disclosure_level is acceptable.
_FULL_DISCLOSURE_HINT_LEVEL = 3


def _grounding_context(
    sheet: LessonFactSheet, evidence: Sequence[Evidence], fen: str
) -> GroundedExplanationContext:
    referenced_ids = {item.evidence_id for item in sheet.evidence}
    referenced = tuple(item for item in evidence if item.evidence_id in referenced_ids)
    before = chess.Board(fen)
    return GroundedExplanationContext(
        fen=fen,
        evidence=referenced,
        citations={item.evidence_id: lesson_citations(item, before) for item in referenced},
        verified_lines=verified_lines_by_evidence(sheet),
        requested_hint_level=_FULL_DISCLOSURE_HINT_LEVEL,
        slots=lesson_slot_catalogue(sheet),
    )


def grounding_context_for(
    diagnosis: Diagnosis, evidence: Sequence[Evidence], fen: str
) -> GroundedExplanationContext:
    """The grounding context ``resolve_explanation`` checks a generation against.

    Public for tools that score generations outside the pipeline, such as the
    narrator benchmark. Raises ``NarratorFactsError`` like the pipeline's own
    facts step.
    """
    sheet = fact_sheet_from_lesson(build_narrator_facts(diagnosis, evidence, fen))
    return _grounding_context(sheet, evidence, fen)


def slot_rules(names: str, example: str) -> str:
    """Instructions for wording a lesson from its verified slots."""
    return (
        f"Use exact listed slots for chess facts, e.g. {names}. Each expands to a complete "
        "fact. Name one illustrative move per line. Use fact slots to explain later moves.\n"
        "- Outside slots use plain words. Omit moves, squares, pieces, colours, numbers "
        "and evaluations unless explicitly allowed as plain words.\n"
        "- Name a cause only through a {factor:...} slot. With no factor slot, name no "
        "cause.\n"
        f"- Use only slot names the slot list holds. {example}"
    )


NARRATOR_SYSTEM_PROMPT = (
    "You explain one chess mistake to the learner who made it. Code computed every fact "
    "with the board library, the chess engine and the factor module; you only choose plain "
    "words around them.\n"
    "- "
    + slot_rules(
        "{played} or {line:L1}",
        "The slot list ends with an example claim text.",
    )
    + "\n"
    "Answer with claims. Each claim: text (one or two plain sentences with slots), "
    "evidence_ref (the quoted evidence_ref of an evidence item, never a line id), line [], "
    'certainty "observed", disclosure_level 1. Call the learner "you" and the other side '
    '"your opponent".'
)


def narrator_system_prompt(voice: NarratorVoice = DEFAULT_NARRATOR_VOICE) -> str:
    """NARRATOR_SYSTEM_PROMPT with the voice fragment as its last line."""
    return with_voice(NARRATOR_SYSTEM_PROMPT, voice)


def _explanation_request(
    sheet: LessonFactSheet, voice: NarratorVoice = DEFAULT_NARRATOR_VOICE
) -> ExplanationRequest:
    return ExplanationRequest(
        messages=(
            LLMMessage(role="system", content=narrator_system_prompt(voice)),
            LLMMessage(role="user", content=lesson_slot_catalogue(sheet).prompt()),
        )
    )


async def _attempt_grounded_generation(
    provider: LLMExplanationProvider,
    diagnosis: Diagnosis,
    evidence: Sequence[Evidence],
    fen: str,
    template_explanation: Explanation,
    voice: NarratorVoice = DEFAULT_NARRATOR_VOICE,
    sentence_proofs: StoredSentenceProofs | None = None,
) -> tuple[Explanation, ExplanationOutcome]:
    model = provider.model_identity
    try:
        full = fact_sheet_from_lesson(build_narrator_facts(diagnosis, evidence, fen))
    except NarratorFactsError as error:
        logger.warning("Narrator facts unavailable: %s", error)
        return template_explanation, ExplanationOutcome("invalid_evidence", model)
    # The request and the validator read the same, possibly trimmed, fact sheet.
    sheet, request = fitted(
        ((sheet, _explanation_request(sheet, voice)) for sheet in trimmed_sheets(full)),
        lambda candidate: candidate[1],
        prompt_token_budget(provider),
    )
    context = _grounding_context(sheet, evidence, fen)
    try:
        generated = await provider.generate(request)
        explanation = validate_generated_explanation(
            generated, context, sentence_proofs=sentence_proofs
        )
    except (GroundedExplanationValidationError, LLMProviderError) as error:
        return template_explanation, outcome_for_failure(error, model)
    return explanation, ExplanationOutcome("accepted", model)


_FRAME_CHOICE_STYLE: Mapping[NarratorVoice, str] = {
    "coach": "Choose a short, helpful explanation. Use an opener only if it helps.",
    "terse": "Choose the fewest sentences needed. Skip the opener.",
    "playful": "Choose a short explanation and a fitting opener if one is offered.",
}


def _lesson_frame_request(offers: LessonFrameOffers, voice: NarratorVoice) -> FrameChoiceRequest:
    required = (
        f"\nInclude sentence {lead} (the point of this lesson)."
        if (lead := offers.detector_lead_id) is not None
        else ""
    )
    if offers.factor_pairs:
        pairs = "; ".join(f"{left} and {right}" for left, right in offers.factor_pairs)
        required += f"\nFor each factor pair, choose both sentences or neither: {pairs}."
    sentences = "\n".join(f"{frame.id}. {frame.text}" for frame in offers.frames)
    openers = "\n".join(f"{frame.id}. {frame.text}" for frame in offers.openers)
    return FrameChoiceRequest(
        messages=(
            LLMMessage(
                role="system",
                content=(
                    "Choose numbered sentences to explain the lesson. Return only a JSON object "
                    'with "frames" (a nonempty list of sentence IDs in your chosen order) and '
                    '"opener" (one opener ID or null). Do not repeat IDs or write any prose. '
                    + _FRAME_CHOICE_STYLE[voice]
                    + required
                ),
            ),
            LLMMessage(
                role="user",
                content=f"Lesson sentences:\n{sentences}\nOptional openers:\n{openers or 'None'}",
            ),
        ),
        frame_ids=tuple(frame.id for frame in offers.frames),
        opener_ids=tuple(frame.id for frame in offers.openers),
    )


async def _attempt_frame_choice(
    provider: LLMExplanationProvider,
    diagnosis: Diagnosis,
    evidence: Sequence[Evidence],
    fen: str,
    template_explanation: Explanation,
    voice: NarratorVoice,
    sentence_proofs: StoredSentenceProofs | None,
) -> tuple[Explanation, ExplanationOutcome]:
    chooser = require_frame_choice_provider(provider)
    model = provider.model_identity
    menus = lesson_frame_menus(diagnosis, evidence, fen)
    full = next(menus)
    if not full.frames:
        return template_explanation, ExplanationOutcome("invalid_evidence", model)
    offers, request = fitted(
        (
            (menu, _lesson_frame_request(menu, voice))
            for menu in chain((full,), menus)
            if menu.frames
        ),
        lambda candidate: candidate[1],
        prompt_token_budget(provider),
    )
    try:
        choice = await chooser.choose_frames(request)
        rendered = render_lesson_frame_choice(choice, offers)
    except (GroundedExplanationValidationError, LLMProviderError) as error:
        return template_explanation, outcome_for_failure(error, model)
    if sentence_proofs is not None:
        # Exactly one sentence per claim; its witness is a prefix of that claim.
        sentence_proofs.extend([(len(proof.text), proof.through)] for proof in rendered.proofs)
    return rendered.explanation, ExplanationOutcome("accepted", model)


class _BudgetedProvider:
    """All generations for this explanation must finish by the same monotonic deadline."""

    def __init__(
        self, provider: LLMExplanationProvider, seconds: float, deadline: float | None
    ) -> None:
        self.provider = provider
        configured = asyncio.get_running_loop().time() + seconds
        self.deadline = configured if deadline is None else min(configured, deadline)

    @property
    def model_identity(self) -> str:
        return self.provider.model_identity

    @property
    def prompt_token_budget(self) -> int:
        return prompt_token_budget(self.provider)

    async def generate(self, request: ExplanationRequest) -> GeneratedExplanation:
        check_prompt_budget(request, self.prompt_token_budget)
        return await self._within_budget(lambda: self.provider.generate(request))

    async def choose_frames(self, request: FrameChoiceRequest) -> object:
        provider = require_frame_choice_provider(self.provider)
        check_prompt_budget(request, self.prompt_token_budget)
        return await self._within_budget(lambda: provider.choose_frames(request))

    async def _within_budget[T](self, run: Callable[[], Awaitable[T]]) -> T:
        # timeout_at cancels on the next loop tick. Avoid even starting a new
        # local model probe or HTTP dispatch when the first call used the budget.
        if asyncio.get_running_loop().time() >= self.deadline:
            raise ExplanationDeadlineError("Explanation deadline expired")
        try:
            async with asyncio.timeout_at(self.deadline):
                return await run()
        except TimeoutError as error:
            raise ExplanationDeadlineError("Explanation deadline expired") from error


async def run_with_explanation_provider[T](
    template_result: T,
    attempt: Callable[[LLMExplanationProvider, NarratorVoice], Awaitable[T]],
    *,
    local_provider: LLMExplanationProvider | None,
    environment: Mapping[str, str] | None,
    client: httpx.AsyncClient | None,
    voice: NarratorVoice | None = None,
    deadline: float | None = None,
    attempt_local_frames: Callable[[LLMExplanationProvider, NarratorVoice], Awaitable[T]]
    | None = None,
) -> T:
    """Run ``attempt`` with the configured provider and voice, else return ``template_result``.

    Explicit operator configuration (``SPOT64_LLM_CONFIG``) takes precedence over
    the owner's installation-local model; with neither, or a ``template``
    operator config, the template result is returned without any provider call.

    The voice is ``voice`` when given (benchmark, tests), else the operator
    config's ``llm.voice``, else the voice saved with the local grant
    (``LocalNarratorProvider``), else ``DEFAULT_NARRATOR_VOICE``.
    """
    environment_values = os.environ if environment is None else environment
    raw_path = environment_values.get(OPERATOR_LLM_CONFIG)
    if raw_path is None:
        if local_provider is None:
            return template_result
        local_voice = DEFAULT_NARRATOR_VOICE
        inner = local_provider
        if isinstance(local_provider, LocalNarratorProvider):
            local_voice = local_provider.voice
            inner = local_provider.provider
        limits = (
            inner.limits
            if isinstance(inner, LocalOllamaExplanationProvider)
            else LocalOllamaLimits.from_environment(environment_values)
        )
        return await (attempt_local_frames or attempt)(
            _BudgetedProvider(local_provider, limits.operation_seconds, deadline),
            voice or local_voice,
        )

    config = LLMProviderConfig.from_toml(Path(raw_path))
    if config.provider == "template":
        return template_result
    operator_voice = voice or config.voice
    if config.provider == "ollama" and attempt_local_frames is not None:
        attempt = attempt_local_frames

    if client is not None:
        provider = create_llm_provider(config, client=client, environment=environment_values)
        if provider is None:
            return template_result
        return await attempt(
            _BudgetedProvider(provider, config.timeout_seconds, deadline), operator_voice
        )

    async with DeadlineClient(config.timeout_seconds) as owned_client:
        provider = create_llm_provider(config, client=owned_client, environment=environment_values)
        if provider is None:
            return template_result
        return await attempt(
            _BudgetedProvider(provider, config.timeout_seconds, deadline), operator_voice
        )


async def resolve_explanation(
    diagnosis: Diagnosis,
    evidence: Sequence[Evidence],
    fen: str,
    *,
    local_provider: LLMExplanationProvider | None = None,
    environment: Mapping[str, str] | None = None,
    client: httpx.AsyncClient | None = None,
    voice: NarratorVoice | None = None,
    accepted_moves: Collection[chess.Move] | None = None,
    deadline: float | None = None,
    sentence_proofs: StoredSentenceProofs | None = None,
) -> tuple[Explanation, ExplanationOutcome]:
    """Resolve the client-visible explanation for a diagnosis.

    Always computes the deterministic template explanation first -- it is the
    floor every diagnosis falls back to. Explicit operator configuration takes
    precedence over the owner's installation-local model. Both are subject to
    separate grounding boundaries: local models select checked sentences, while
    hosted models retain the checked slot wording path.

    ``client`` lets a caller (tests, or a host that already owns a shared
    client) supply one; when omitted, a client is opened and closed for the
    duration of this call.
    """
    template_explanation = await TemplateExplanationProvider().explain(
        diagnosis, evidence, accepted_moves=accepted_moves
    )

    started = False

    async def attempt(
        provider: LLMExplanationProvider, chosen: NarratorVoice
    ) -> tuple[Explanation, ExplanationOutcome]:
        nonlocal started
        record_narrator_attempt("lesson")
        started = True
        return await _attempt_grounded_generation(
            provider, diagnosis, evidence, fen, template_explanation, chosen, sentence_proofs
        )

    async def attempt_frames(
        provider: LLMExplanationProvider, chosen: NarratorVoice
    ) -> tuple[Explanation, ExplanationOutcome]:
        nonlocal started
        record_narrator_attempt("lesson")
        started = True
        return await _attempt_frame_choice(
            provider, diagnosis, evidence, fen, template_explanation, chosen, sentence_proofs
        )

    explanation, outcome = await run_with_explanation_provider(
        (template_explanation, ExplanationOutcome("not_attempted")),
        attempt,
        local_provider=local_provider,
        environment=environment,
        client=client,
        voice=voice,
        deadline=deadline,
        attempt_local_frames=attempt_frames,
    )
    # LessonSpec 1.0 keeps the rule-built text beside a narrated one.
    explanation.deterministic_text = template_explanation.text
    record_narrator_outcome(outcome, "lesson", started=started)
    return explanation, outcome
