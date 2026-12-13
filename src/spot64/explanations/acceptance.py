"""How often a model's wording passed the checks, counted from saved lessons.

Each model has its own counts; models are never pooled. Lessons whose outcome
was not recorded, and lessons where no model was tried, are left out. A
lesson whose request was over the model's prompt budget was not sent to it:
it counts apart (``too_large``), not as tried.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from math import sqrt
from typing import Literal, TypeGuard, get_args

from pydantic import TypeAdapter
from sqlalchemy import func, select
from sqlmodel import Session, col

from spot64.chess.analysis.models import PersistedLessonOpportunity
from spot64.explanations.assembly import ExplanationOutcome
from spot64.explanations.validator import RejectionReason

# Below this many tried explanations a rate is too uncertain to show.
MINIMUM_TRIED_FOR_RATE = 20
# Two-sided 95% normal quantile for the Wilson score interval.
_Z = 1.959963984540054

FallbackKind = Literal["rejected", "timeout", "provider_error", "invalid_evidence"]

_OUTCOME = TypeAdapter(ExplanationOutcome)
_REJECTION_REASONS: frozenset[object] = frozenset(get_args(RejectionReason))


def _is_rejection(reason: object) -> TypeGuard[RejectionReason]:
    return reason in _REJECTION_REASONS


def saved_outcome(
    kind: str | None, model: str | None, reason: str | None
) -> ExplanationOutcome | None:
    """Read a complete saved outcome; ``None`` is a lesson saved before outcomes were kept."""
    if kind is None:
        if model is not None or reason is not None:
            raise ValueError("Saved explanation metadata requires an outcome")
        return None
    too_large = kind == "not_attempted" and reason == "request_too_large"
    if (kind == "not_attempted" and (model is not None) != too_large) or (
        kind != "not_attempted" and not model
    ):
        raise ValueError("Only attempted or too-large explanations have a model")
    if (kind == "rejected" or too_large) != (reason is not None):
        raise ValueError("Only rejected or too-large explanations have a reason")
    return _OUTCOME.validate_python({"kind": kind, "model": model, "reason": reason})


@dataclass(frozen=True)
class AcceptanceRate:
    rate: float
    low: float
    high: float


def wilson_interval(passed: int, tried: int) -> AcceptanceRate:
    """The observed rate with its 95% Wilson score interval."""
    if not 0 <= passed <= tried or tried == 0:
        raise ValueError("Need 0 <= passed <= tried and tried > 0")
    rate = passed / tried
    z2 = _Z * _Z
    denominator = 1 + z2 / tried
    centre = (rate + z2 / (2 * tried)) / denominator
    half = _Z * sqrt(rate * (1 - rate) / tried + z2 / (4 * tried * tried)) / denominator
    return AcceptanceRate(rate, max(0.0, centre - half), min(1.0, centre + half))


@dataclass(frozen=True)
class ModelAcceptance:
    """One model's saved lesson explanations for one player."""

    model: str
    passed: int = 0
    fallbacks: Counter[FallbackKind] = field(default_factory=Counter)
    # Validator reasons of the ``rejected`` fallbacks.
    rejections: Counter[RejectionReason] = field(default_factory=Counter)
    last_saved_at: datetime | None = None
    # Lessons not sent to the model: their request was over its prompt budget.
    too_large: int = 0

    @property
    def tried(self) -> int:
        return self.passed + self.fallbacks.total()

    @property
    def rate(self) -> AcceptanceRate | None:
        if self.tried < MINIMUM_TRIED_FOR_RATE:
            return None
        return wilson_interval(self.passed, self.tried)


@dataclass
class _Tally:
    passed: int = 0
    last_saved_at: datetime | None = None
    fallbacks: Counter[FallbackKind] = field(default_factory=Counter)
    rejections: Counter[RejectionReason] = field(default_factory=Counter)
    too_large: int = 0


def lesson_acceptance(
    session: Session, player_id: str | None = None
) -> dict[str, list[ModelAcceptance]]:
    """Per player, each model's outcomes, latest saved model first."""
    lesson = PersistedLessonOpportunity
    statement = (
        select(
            col(lesson.player_id),
            col(lesson.explanation_outcome),
            col(lesson.explanation_model),
            col(lesson.explanation_reason),
            func.count(),
            func.max(col(lesson.created_at)),
        )
        .where(col(lesson.player_id).is_not(None), col(lesson.explanation_outcome).is_not(None))
        .group_by(
            col(lesson.player_id),
            col(lesson.explanation_outcome),
            col(lesson.explanation_model),
            col(lesson.explanation_reason),
        )
    )
    if player_id is not None:
        statement = statement.where(col(lesson.player_id) == player_id)
    tallies: dict[str, dict[str, _Tally]] = {}
    for owner, kind, model, reason, count, last_saved_at in session.execute(statement):
        outcome = saved_outcome(kind, model, reason)
        if owner is None or outcome is None or outcome.model is None:
            continue
        tally = tallies.setdefault(owner, {}).setdefault(outcome.model, _Tally())
        if tally.last_saved_at is None or last_saved_at > tally.last_saved_at:
            tally.last_saved_at = last_saved_at
        if outcome.kind == "accepted":
            tally.passed += count
        elif outcome.kind == "not_attempted":
            tally.too_large += count
        else:
            tally.fallbacks[outcome.kind] += count
            if _is_rejection(outcome.reason):
                tally.rejections[outcome.reason] += count
    return {
        owner: ordered_models(
            [
                ModelAcceptance(
                    model,
                    tally.passed,
                    tally.fallbacks,
                    tally.rejections,
                    tally.last_saved_at,
                    tally.too_large,
                )
                for model, tally in models.items()
            ]
        )
        for owner, models in sorted(tallies.items())
    }


def ordered_models(
    models: list[ModelAcceptance], current: str | None = None
) -> list[ModelAcceptance]:
    """The current model first, even before it has tried a lesson, then latest saved first."""
    rest = sorted(
        (entry for entry in models if entry.model != current),
        key=lambda entry: entry.model,
    )
    rest.sort(
        key=lambda entry: entry.last_saved_at.timestamp() if entry.last_saved_at else float("-inf"),
        reverse=True,
    )
    if current is None:
        return rest
    found = next((entry for entry in models if entry.model == current), None)
    return [found or ModelAcceptance(current), *rest]
