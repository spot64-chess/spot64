from __future__ import annotations

from typing import Literal

from chess_lesson_spec import ExplanationClaim
from pydantic import BaseModel, ConfigDict, Field


class LLMMessage(BaseModel):
    """One prompt message sent to an explanation provider."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    role: Literal["system", "user"]
    content: str = Field(min_length=1)


class GeneratedExplanation(BaseModel):
    """Schema-constrained explanation output before grounding validation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    claims: tuple[ExplanationClaim, ...] = Field(min_length=1)


class ExplanationRequest(BaseModel):
    """Prompt package supplied by the explanation assembly layer."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    messages: tuple[LLMMessage, ...] = Field(min_length=1)
    # Board candidates and reviewed ideas offer vetted ways to express their facts.
    claim_text_choices: tuple[str, ...] = ()
    max_selected_claims: int = Field(default=1, ge=1)


class FrameChoiceRequest(BaseModel):
    """A local lesson menu whose response may contain only offered IDs."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    messages: tuple[LLMMessage, ...] = Field(min_length=1)
    frame_ids: tuple[int, ...] = Field(min_length=1)
    opener_ids: tuple[int, ...]

    def response_schema(self) -> dict[str, object]:
        return {
            "type": "object",
            "additionalProperties": False,
            "required": ["frames", "opener"],
            "properties": {
                "frames": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": len(self.frame_ids),
                    "uniqueItems": True,
                    "items": {"type": "integer", "enum": list(self.frame_ids)},
                },
                "opener": {"enum": [None, *self.opener_ids]},
            },
        }
