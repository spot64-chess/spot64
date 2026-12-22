from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from spot64.content.transfer_catalog import (
    WITHDRAWN_TRANSFER_POSITIONS,
    seed_transfer_positions,
)
from spot64.learning.evaluation.transfer_measurement import (
    MEASUREMENT_POINTS,
    MeasurementPoint,
    TransferMeasurement,
    TransferMeasurementError,
    build_transfer_measurement_report,
)
from spot64.learning.exercises.transfer import TransferKind, TransferPosition

NOW = datetime(2026, 7, 20, 12, 0, tzinfo=UTC)
COHORT = "cohort-july"
SKILL = "tactics.pin"


@pytest.fixture
def session() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as database_session:
        yield database_session


def store_tests(session: Session, player_id: str, results: tuple[bool | None, ...]) -> None:
    """One player's saved tests, one per measurement point; None is an unanswered test."""
    position = WITHDRAWN_TRANSFER_POSITIONS[3]
    for days, (point, succeeded) in enumerate(zip(MEASUREMENT_POINTS, results, strict=False)):
        session.add(
            TransferMeasurement(
                cohort_id=COHORT,
                player_id=player_id,
                skill_id=SKILL,
                measurement_point=point,
                source_position_id=position.id,
                source_fen=position.fen,
                target_fen=position.fen,
                transfer_kind=TransferKind.NEAR,
                scheduled_for=NOW,
                completed_at=None if succeeded is None else NOW + timedelta(days=days),
                succeeded=succeeded,
            )
        )
    session.commit()


def test_report_reads_stored_results_and_says_they_are_not_evidence(session: Session) -> None:
    store_tests(session, "player-a", (True, False, True))
    store_tests(session, "player-b", (False, True, None))

    report = build_transfer_measurement_report(session, cohort_id=COHORT, skill_id=SKILL)

    counts = {
        summary.measurement_point: (
            summary.assigned_count,
            summary.completed_count,
            summary.successful_count,
            summary.success_rate,
        )
        for summary in report.measurements
    }
    assert counts == {
        MeasurementPoint.PRE_TEST: (2, 2, 1, 0.5),
        MeasurementPoint.IMMEDIATE_POST_TEST: (2, 2, 1, 0.5),
        MeasurementPoint.DELAYED_TEST: (2, 1, 1, None),
    }
    assert report.valid_evidence is False
    assert "do not show whether training carried over" in report.invalid_reason


def test_report_rejects_missing_measurements(session: Session) -> None:
    with pytest.raises(TransferMeasurementError, match="do not exist"):
        build_transfer_measurement_report(session, cohort_id=COHORT, skill_id=SKILL)


def test_report_rejects_an_incomplete_lifecycle(session: Session) -> None:
    store_tests(session, "player-a", (True, False))

    with pytest.raises(TransferMeasurementError, match="lifecycle is incomplete"):
        build_transfer_measurement_report(session, cohort_id=COHORT, skill_id=SKILL)


def test_every_install_keeps_the_withdrawn_positions_that_saved_tests_name(
    session: Session,
) -> None:
    seed_transfer_positions(session)
    seed_transfer_positions(session)

    positions = {position.id: position for position in session.exec(select(TransferPosition))}
    for definition in WITHDRAWN_TRANSFER_POSITIONS:
        assert positions[definition.id].fen == definition.fen
        assert positions[definition.id].solution_uci == definition.solution_uci
