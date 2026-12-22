from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy import Index, UniqueConstraint
from sqlmodel import Field, Session, SQLModel, select

from spot64.learning.exercises.transfer import TransferKind


class TransferMeasurementError(ValueError):
    """Raised when stored transfer measurements cannot be reported."""


class MeasurementPoint(StrEnum):
    """The three observations needed to distinguish transfer from memorization."""

    PRE_TEST = "pre_test"
    IMMEDIATE_POST_TEST = "immediate_post_test"
    DELAYED_TEST = "delayed_test"


MEASUREMENT_POINTS: tuple[MeasurementPoint, ...] = (
    MeasurementPoint.PRE_TEST,
    MeasurementPoint.IMMEDIATE_POST_TEST,
    MeasurementPoint.DELAYED_TEST,
)
PRODUCTION_TRANSFER_LIFECYCLE_PREFIX = "production-transfer"
# Every stored test used the positions withdrawn in `content.transfer_catalog`.
WITHDRAWN_REASON = (
    "These transfer tests were withdrawn. Their positions were lost whatever was played, "
    "had several equally good moves or repeated the same question, so the results do not "
    "show whether training carried over."
)


# Stored rows only: Spot64 no longer assigns, serves or grades transfer tests. The docstring
# is part of the published archive and training record schemas.
class TransferMeasurement(SQLModel, table=True):
    """One assigned unseen transfer exercise for a cohort member and skill."""

    __table_args__ = (
        UniqueConstraint(
            "cohort_id",
            "player_id",
            "skill_id",
            "measurement_point",
            name="uq_transfer_measurement_cohort_player_skill_point",
        ),
        Index(
            "ix_transfer_measurement_cohort_skill_point",
            "cohort_id",
            "skill_id",
            "measurement_point",
        ),
        Index("ix_transfer_measurement_player_scheduled", "player_id", "scheduled_for"),
    )

    id: str = Field(default_factory=lambda: str(uuid.uuid4()), primary_key=True)
    cohort_id: str
    player_id: str
    skill_id: str
    measurement_point: MeasurementPoint
    source_position_id: str
    target_position_id: str | None = None
    source_fen: str
    target_fen: str
    transfer_kind: TransferKind
    scheduled_for: datetime | None = None
    completed_at: datetime | None = None
    target_move_uci: str | None = None
    succeeded: bool | None = None


@dataclass(frozen=True)
class TransferSuccessMeasurement:
    """Aggregate transfer success for one measurement point without player-level data."""

    measurement_point: MeasurementPoint
    assigned_count: int
    completed_count: int
    successful_count: int
    success_rate: float | None


@dataclass(frozen=True)
class TransferMeasurementReport:
    """Stored transfer results for one learned skill, and why they are not evidence."""

    cohort_id: str
    skill_id: str
    measurements: tuple[TransferSuccessMeasurement, ...]
    valid_evidence: bool = False
    invalid_reason: str = WITHDRAWN_REASON


def build_transfer_measurement_report(
    session: Session,
    *,
    cohort_id: str,
    skill_id: str,
) -> TransferMeasurementReport:
    """Aggregate pre, immediate-post, and delayed transfer success for one cohort skill."""
    _require_identifier("cohort_id", cohort_id)
    _require_identifier("skill_id", skill_id)
    measurements = list(
        session.exec(
            select(TransferMeasurement)
            .where(TransferMeasurement.cohort_id == cohort_id)
            .where(TransferMeasurement.skill_id == skill_id)
        )
    )
    if not measurements:
        raise TransferMeasurementError("Transfer measurements do not exist for cohort and skill")

    player_ids = {measurement.player_id for measurement in measurements}
    summaries: list[TransferSuccessMeasurement] = []
    for measurement_point in MEASUREMENT_POINTS:
        point_measurements = [
            measurement
            for measurement in measurements
            if measurement.measurement_point is measurement_point
        ]
        if {measurement.player_id for measurement in point_measurements} != player_ids:
            raise TransferMeasurementError("Transfer measurement cohort lifecycle is incomplete")
        completed_measurements = [
            measurement
            for measurement in point_measurements
            if measurement.completed_at is not None
        ]
        successful_count = sum(
            measurement.succeeded is True for measurement in completed_measurements
        )
        completed_count = len(completed_measurements)
        summaries.append(
            TransferSuccessMeasurement(
                measurement_point=measurement_point,
                assigned_count=len(point_measurements),
                completed_count=completed_count,
                successful_count=successful_count,
                success_rate=(
                    successful_count / completed_count
                    if completed_count == len(point_measurements)
                    else None
                ),
            )
        )
    return TransferMeasurementReport(
        cohort_id=cohort_id,
        skill_id=skill_id,
        measurements=tuple(summaries),
    )


def _require_identifier(name: str, value: str) -> None:
    if not value.strip():
        raise TransferMeasurementError(f"{name} must not be empty")
