"""Word a board-checked idea while preserving its evidence and replay."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Literal

import httpx
from chess_lesson_spec import ExplanationClaim

from spot64.explanations.assembly import run_with_explanation_provider
from spot64.explanations.group_lines import MoveIdea
from spot64.explanations.sentence_evidence import SentenceClaim, SentenceProof
from spot64.explanations.slots import Slot, SlotCatalogue, render
from spot64.explanations.validator import GroundedExplanationValidationError
from spot64.explanations.voice import NarratorVoice, with_voice
from spot64.explanations.weak_squares import WeakSquare
from spot64.providers.llm import (
    ExplanationRequest,
    LLMConfigurationError,
    LLMExplanationProvider,
    LLMMessage,
    LLMProviderError,
)


@dataclass(frozen=True)
class _Frame:
    parts: tuple[str, ...]
    separator: str = " "

    @property
    def choice(self) -> str:
        return self.separator.join(self.parts)


# Only the narrator's connecting words vary. Complete frames prevent fluent but
# false paraphrases ("almost", "used to", swapping subject and object, etc.).
_FRAMES = {
    "coach": (
        _Frame(("Follow {actor} to {entry}.", "With {move}, it {effect}.", "{cover}")),
        _Frame(("Look at {entry}.", "With {move}, {actor} gets there and {effect}.", "{cover}")),
    ),
    "terse": (
        _Frame(("{move} brings {actor} to {entry}.", "It {effect}.", "{cover}")),
        _Frame(("{actor} reaches {entry} with {move} and {effect}.", "{cover}")),
    ),
    "playful": (
        _Frame(
            ("Where can {actor} get in?", "Try {entry}.", "With {move}, it {effect}.", "{cover}")
        ),
        _Frame(
            (
                "Spot the way in for {actor}!",
                "With {move}, it reaches {entry} and {effect}.",
                "{cover}",
            )
        ),
    ),
}


_MOVE_FRAMES = {
    "coach": (
        _Frame(("{observation}", "What does that change?", "{consequence}")),
        _Frame(("Look at the move.", "{observation}", "{consequence}")),
    ),
    # Keep the second prompt choice distinct; display sentences are spaced uniformly.
    "terse": (
        _Frame(("{observation}", "{consequence}")),
        _Frame(("{observation}", "{consequence}"), "\n"),
    ),
    "playful": (
        _Frame(("Spot the idea?", "{observation}", "{consequence}")),
        _Frame(("{observation}", "Now watch what follows.", "{consequence}")),
    ),
}


def reviewed_claim(idea: WeakSquare | MoveIdea, evidence_ref: str) -> SentenceClaim:
    if isinstance(idea, MoveIdea):
        proofs = (*idea.observation_proofs(), *idea.consequence_proofs())
    else:
        ply = len(idea.line)
        proofs = (SentenceProof(idea.observation(), ply), SentenceProof(idea.pawn_cover(), ply))
    return SentenceClaim(
        ExplanationClaim(
            text=" ".join(proof.text for proof in proofs),
            evidence_ref=evidence_ref,
            line=idea.line,
            disclosure_level=1,
        ),
        proofs,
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
    idea: WeakSquare | MoveIdea,
    evidence_ref: str,
    provider: LLMExplanationProvider,
    voice: NarratorVoice,
) -> SentenceClaim:
    """Use the selected provider and voice. Only a checked frame can replace the lead."""
    if isinstance(idea, MoveIdea):
        idea_slots = {
            "{observation}": idea.observation_proofs(),
            "{consequence}": idea.consequence_proofs(),
        }
        values = {
            slot[1:-1]: " ".join(proof.text for proof in proofs)
            for slot, proofs in idea_slots.items()
        }
        frames = _MOVE_FRAMES[voice]
    else:
        values = {
            "actor": f"{idea.side}’s {idea.piece} on {idea.origin}",
            "entry": f"the {idea.colour} square {idea.square}",
            "move": idea.move,
            "effect": idea.consequence,
            "cover": idea.pawn_cover(),
        }
        frames = _FRAMES[voice]
    # The model cites one prompt-local item. The caller owns the actual
    # evidence ID and replay moves, including the plies before the entry.
    ref = "idea"
    # The reviewed idea is a fact of the candidate line it leads.
    slot_values = {
        name: Slot(name, value, "", fact_id=evidence_ref) for name, value in values.items()
    }
    slots = SlotCatalogue({ref: slot_values})
    prompt = (
        'Return one claim with evidence_ref "idea", line [], certainty "observed", '
        "disclosure_level 1. Choose one of the two texts below and copy it exactly, "
        "including its braces. Code fills in the chess facts."
    )
    choices = {frame.choice: frame for frame in frames}
    request = ExplanationRequest(
        claim_text_choices=tuple(choices),
        messages=(
            LLMMessage(role="system", content=with_voice(prompt, voice)),
            LLMMessage(
                role="user", content=slots.prompt() + "\nChoose one:\n" + "\n".join(choices)
            ),
        ),
    )
    generated = await provider.generate(request)
    if len(generated.claims) != 1:
        raise GroundedExplanationValidationError(
            "Expected one offered frame", reason="unsupported_claim"
        )
    claim = generated.claims[0]
    if not choice_is_offered(claim, ref, choices):
        raise GroundedExplanationValidationError(
            "Expected one offered frame", reason="unsupported_claim"
        )
    frame = choices[claim.text]
    # The whole frame was chosen verbatim; all chess statements come from the checked idea.
    text = render(" ".join(frame.parts), slot_values)
    proofs: list[SentenceProof] = []
    for part in frame.parts:
        if isinstance(idea, MoveIdea):
            if part in idea_slots:
                proofs.extend(idea_slots[part])
            else:
                proofs.append(SentenceProof(part, "advice"))
        else:
            # Move, effect and pawn cover were all checked on the entry ply. The piece on
            # its origin and the weak entry square hold just before the entry move, which
            # can come after earlier plies of the line, so they replay to that position.
            through: int | Literal["advice"]
            detail: str | None = None
            squares: tuple[str, ...] = ()
            if any(s in part for s in ("{move}", "{effect}", "{cover}")):
                through = len(idea.line)
            elif any(s in part for s in ("{actor}", "{entry}")):
                through = len(idea.line) - 1
                detail = (
                    f"{idea.side}’s {idea.piece} is on {idea.origin}, and the {idea.colour} "
                    f"square {idea.square} is weak."
                )
                if through == 0:
                    # Shown on the position itself: the piece and the square it can use.
                    squares = (idea.origin, idea.square)
            else:
                through = "advice"
            proofs.append(SentenceProof(render(part, slot_values), through, detail, squares))
    return SentenceClaim(
        ExplanationClaim(text=text, evidence_ref=evidence_ref, line=idea.line, disclosure_level=1),
        tuple(proofs),
    )


async def voice_reviewed_idea(
    idea: WeakSquare | MoveIdea,
    evidence_ref: str,
    *,
    local_provider: LLMExplanationProvider | None = None,
    environment: Mapping[str, str] | None = None,
    client: httpx.AsyncClient | None = None,
    voice: NarratorVoice | None = None,
) -> ExplanationClaim:
    """Word a standalone reviewed idea using the same validation as the Board."""
    original = reviewed_claim(idea, evidence_ref).claim

    async def attempt(provider: LLMExplanationProvider, chosen: NarratorVoice) -> ExplanationClaim:
        return (await generate_reviewed_claim(idea, evidence_ref, provider, chosen)).claim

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
