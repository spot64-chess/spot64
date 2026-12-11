"""Project saved wording metadata without changing the LessonSpec document."""

from __future__ import annotations

from pydantic import TypeAdapter

from spot64.chess.analysis.models import PersistedLessonOpportunity
from spot64.explanations.assembly import ExplanationOutcome

_OUTCOME = TypeAdapter(ExplanationOutcome)


def saved_explanation_outcome(opportunity: PersistedLessonOpportunity) -> ExplanationOutcome | None:
    """Read a complete outcome or an unrecorded historical row."""
    kind = opportunity.explanation_outcome
    model = opportunity.explanation_model
    reason = opportunity.explanation_reason
    if kind is None:
        if model is not None or reason is not None:
            raise ValueError("Saved explanation metadata requires an outcome")
        return None
    if (kind == "not_attempted" and model is not None) or (kind != "not_attempted" and not model):
        raise ValueError("Only attempted explanations have a model")
    if (kind == "rejected") != (reason is not None):
        raise ValueError("Only rejected explanations have a rejection reason")
    return _OUTCOME.validate_python({"kind": kind, "model": model, "reason": reason})
