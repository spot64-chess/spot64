"""Word one board-checked weak-square idea without changing its replay or meaning."""

from collections.abc import Mapping
from typing import Protocol

from chess_lesson_spec import ExplanationClaim

from spot64.explanations.assembly import run_with_explanation_provider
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


async def voice_reviewed_idea(
    idea: ReviewedWeakSquare,
    evidence_ref: str,
    *,
    local_provider: LLMExplanationProvider | None = None,
    environment: Mapping[str, str] | None = None,
) -> ExplanationClaim:
    """Return the reviewed lead for either surface, keeping its full cited prefix."""
    original = ExplanationClaim(
        text=idea.explanation(), evidence_ref=evidence_ref, line=idea.line, disclosure_level=1
    )

    async def attempt(provider: LLMExplanationProvider, voice: NarratorVoice) -> ExplanationClaim:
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
        # The model cites one prompt-local item. The caller owns the actual
        # evidence ID and replay moves, including the plies before the entry.
        ref = "idea"
        slots = SlotCatalogue(
            {ref: {name: Slot(name, value, "") for name, value in values.items()}}
        )
        frames = _FRAMES[voice]
        prompt = (
            'Return one claim with evidence_ref "idea", line [], certainty "observed", '
            "disclosure_level 1. Choose one of the two texts below and copy it exactly, "
            "including its braces. Code fills in the chess facts."
        )
        request = ExplanationRequest(
            claim_text_choices=frames,
            messages=(
                LLMMessage(role="system", content=with_voice(prompt, voice)),
                LLMMessage(
                    role="user", content=slots.prompt() + "\nChoose one:\n" + "\n".join(frames)
                ),
            ),
        )
        generated = await provider.generate(request)
        if len(generated.claims) != 1:
            return original
        claim = generated.claims[0]
        if (
            claim.evidence_ref != ref
            or claim.line
            or claim.certainty != "observed"
            or claim.disclosure_level != 1
            or claim.text not in frames
        ):
            return original
        return original.model_copy(update={"text": render_slot_text(claim.text, slots, ref)})

    try:
        return await run_with_explanation_provider(
            original, attempt, local_provider=local_provider, environment=environment, client=None
        )
    except (GroundedExplanationValidationError, LLMProviderError, LLMConfigurationError, OSError):
        return original
