"""Lessons refused as too large for their model block a downgrade that cannot read them."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from sqlmodel import create_engine

from spot64.persistence.database import _migration_config

_PREVIOUS = "20261212_30"
_TABLE = "persistedlessonopportunity"


def _insert(engine: sa.Engine, outcome: str, model: str | None, reason: str | None) -> None:
    lessons = sa.Table(_TABLE, sa.MetaData(), autoload_with=engine)
    with engine.begin() as connection:
        connection.execute(
            lessons.insert().values(
                id=uuid4().hex,
                game_id=uuid4().hex,
                source_position_id=uuid4().hex,
                created_at=datetime(2026, 12, 14, tzinfo=UTC),
                lesson_spec={"lesson_id": "saved"},
                explanation_outcome=outcome,
                explanation_model=model,
                explanation_reason=reason,
            )
        )


def test_downgrade_keeps_lessons_earlier_versions_can_read(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'readable.sqlite'}")
    config = _migration_config(engine)
    try:
        command.upgrade(config, "head")
        _insert(engine, "rejected", "ollama/fixture", "unknown_slot")
        _insert(engine, "not_attempted", None, None)

        command.downgrade(config, _PREVIOUS)
        lessons = sa.Table(_TABLE, sa.MetaData(), autoload_with=engine)
        with engine.connect() as connection:
            assert connection.scalar(sa.select(sa.func.count()).select_from(lessons)) == 2
    finally:
        engine.dispose()


def test_downgrade_refuses_while_a_lesson_was_too_large_for_its_model(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'too-large.sqlite'}")
    config = _migration_config(engine)
    try:
        command.upgrade(config, "head")
        _insert(engine, "not_attempted", "ollama/fixture", "request_too_large")

        with pytest.raises(RuntimeError, match="request too large"):
            command.downgrade(config, _PREVIOUS)
        lessons = sa.Table(_TABLE, sa.MetaData(), autoload_with=engine)
        with engine.connect() as connection:
            assert connection.scalar(sa.select(lessons.c.explanation_reason)) == (
                "request_too_large"
            )
    finally:
        engine.dispose()
