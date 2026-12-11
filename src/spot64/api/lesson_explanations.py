"""Project saved wording metadata without changing the LessonSpec document."""

from __future__ import annotations

from pydantic import BaseModel

from spot64.chess.analysis.models import PersistedLessonOpportunity


class SavedExplanationOutcomeRead(BaseModel):
    kind: str
    model: str | None
    reason: str | None

    @classmethod
    def from_opportunity(
        cls, opportunity: PersistedLessonOpportunity
    ) -> SavedExplanationOutcomeRead | None:
        if opportunity.explanation_outcome is None:
            return None
        return cls(
            kind=opportunity.explanation_outcome,
            model=opportunity.explanation_model,
            reason=opportunity.explanation_reason,
        )
