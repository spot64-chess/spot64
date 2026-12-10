"""Word a board-checked idea while preserving its evidence and replay."""

from collections.abc import Collection, Mapping
from typing import Protocol

import httpx
from chess_lesson_spec import ExplanationClaim

from spot64.explanations.assembly import run_with_explanation_provider
from spot64.explanations.group_lines import MoveIdea
from spot64.explanations.slots import Slot, SlotCatalogue
from spot64.explanations.validator import GroundedExplanationValidationError, render_slot_text
from spot64.explanations.voice import NarratorVoice, with_voice
from spot64.providers.llm import (
    ExplanationRequest,
    LLMConfigurationError,
    LLMExplanationProvider,
    LLMMessage,
    LLMProviderError,
)


class ReviewedWeakSquare(Protocol):
    """The read-only part of the detector's result that a narrator can express."""

    @property
    def side(self) -> str: ...
    @property
    def piece(self) -> str: ...
    @property
    def origin(self) -> str: ...
    @property
    def colour(self) -> str: ...
    @property
    def square(self) -> str: ...
    @property
    def move(self) -> str: ...
    @property
    def consequence(self) -> str: ...
    @property
    def defender(self) -> str: ...
    @property
    def line(self) -> tuple[str, ...]: ...
    def explanation(self) -> str: ...


# Only the narrator's connecting words vary. Complete frames prevent fluent but
# false paraphrases ("almost", "used to", swapping subject and object, etc.).
_FRAMES: dict[NarratorVoice, tuple[str, ...]] = {
    "coach": (
        "Follow {actor} to {entry}. With {move}, it {effect}. {cover}",
        "Look at {entry}. With {move}, {actor} gets there and {effect}. {cover}",
    ),
    "terse": (
        "{move} brings {actor} to {entry}. It {effect}. {cover}",
        "{actor} reaches {entry} with {move} and {effect}. {cover}",
    ),
    "playful": (
        "Where can {actor} get in? Try {entry}. With {move}, it {effect}. {cover}",
        "Spot the way in for {actor}! With {move}, it reaches {entry} and {effect}. {cover}",
    ),
}


_MOVE_FRAMES: dict[NarratorVoice, tuple[str, ...]] = {
    "coach": (
        "{observation} What does that change? {consequence}",
        "Look at the move. {observation} {consequence}",
    ),
    "terse": ("{observation} {consequence}", "{observation}\n{consequence}"),
    "playful": (
        "Spot the idea? {observation} {consequence}",
        "{observation} Now watch what follows. {consequence}",
    ),
}


def reviewed_claim(idea: ReviewedWeakSquare | MoveIdea, evidence_ref: str) -> ExplanationClaim:
    return ExplanationClaim(
        text=idea.explanation(), evidence_ref=evidence_ref, line=idea.line, disclosure_level=1
    )


def choice_is_offered(claim: ExplanationClaim, ref: str, frames: Collection[str]) -> bool:
    """Accept only a complete offered wording under its own evidence ID."""
    return (
        claim.evidence_ref == ref
        and not claim.line
        and claim.certainty == "observed"
        and claim.disclosure_level == 1
        and claim.text in frames
    )


async def generate_reviewed_claim(
    idea: ReviewedWeakSquare | MoveIdea,
    evidence_ref: str,
    provider: LLMExplanationProvider,
    voice: NarratorVoice,
) -> ExplanationClaim:
    """Use the selected provider and voice. Only a checked frame can replace the lead."""
    if isinstance(idea, MoveIdea):
        values = {"observation": idea.observation, "consequence": idea.consequence}
        frames = _MOVE_FRAMES[voice]
    else:
        values = {
            "actor": f"{idea.side}’s {idea.piece} on {idea.origin}",
            "entry": f"the {idea.colour} square {idea.square}",
            "move": idea.move,
            "effect": idea.consequence,
            "cover": (
                f"After that move, no {idea.defender.lower()} pawn guards {idea.square}, "
                "and none can reach a square that guards it just by moving straight ahead."
            ),
        }
        frames = _FRAMES[voice]
    # The model cites one prompt-local item. The caller owns the actual
    # evidence ID and replay moves, including the plies before the entry.
    ref = "idea"
    slots = SlotCatalogue({ref: {name: Slot(name, value, "") for name, value in values.items()}})
    prompt = (
        'Return one claim with evidence_ref "idea", line [], certainty "observed", '
        "disclosure_level 1. Choose one of the two texts below and copy it exactly, "
        "including its braces. Code fills in the chess facts."
    )
    request = ExplanationRequest(
        claim_text_choices=frames,
        messages=(
            LLMMessage(role="system", content=with_voice(prompt, voice)),
            LLMMessage(role="user", content=slots.prompt() + "\nChoose one:\n" + "\n".join(frames)),
        ),
    )
    generated = await provider.generate(request)
    if len(generated.claims) != 1:
        raise GroundedExplanationValidationError(
            "Expected one offered frame", reason="unsupported_claim"
        )
    claim = generated.claims[0]
    if not choice_is_offered(claim, ref, frames):
        raise GroundedExplanationValidationError(
            "Expected one offered frame", reason="unsupported_claim"
        )
    return ExplanationClaim(
        text=render_slot_text(claim.text, slots, ref),
        evidence_ref=evidence_ref,
        line=idea.line,
        disclosure_level=1,
    )


async def voice_reviewed_idea(
    idea: ReviewedWeakSquare | MoveIdea,
    evidence_ref: str,
    *,
    local_provider: LLMExplanationProvider | None = None,
    environment: Mapping[str, str] | None = None,
    client: httpx.AsyncClient | None = None,
    voice: NarratorVoice | None = None,
) -> ExplanationClaim:
    """Word a standalone reviewed idea using the same validation as the Board."""
    original = reviewed_claim(idea, evidence_ref)

    async def attempt(provider: LLMExplanationProvider, chosen: NarratorVoice) -> ExplanationClaim:
        return await generate_reviewed_claim(idea, evidence_ref, provider, chosen)

    try:
        return await run_with_explanation_provider(
            original,
            attempt,
            local_provider=local_provider,
            environment=environment,
            client=client,
            voice=voice,
        )
    except (GroundedExplanationValidationError, LLMProviderError, LLMConfigurationError, OSError):
        return original
