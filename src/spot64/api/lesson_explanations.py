"""Project saved wording metadata without changing the LessonSpec document."""

from __future__ import annotations

from spot64.chess.analysis.models import PersistedLessonOpportunity
from spot64.explanations.acceptance import saved_outcome
from spot64.explanations.assembly import ExplanationOutcome


def saved_explanation_outcome(opportunity: PersistedLessonOpportunity) -> ExplanationOutcome | None:
    """Read a complete outcome or an unrecorded historical row."""
    return saved_outcome(
        opportunity.explanation_outcome,
        opportunity.explanation_model,
        opportunity.explanation_reason,
    )
