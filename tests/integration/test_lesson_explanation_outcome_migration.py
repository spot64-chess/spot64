"""Saved narrator outcomes survive upgrades; downgrades cannot discard them."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from sqlmodel import create_engine

from spot64.persistence.database import _migration_config

_PREVIOUS = "20261209_28"
_TABLE = "persistedlessonopportunity"
_VALUES = {
    "explanation_outcome": "rejected",
    "explanation_reason": "unrecognised_claim",
    "explanation_model": "ollama/test-model",
}


def test_upgrading_keeps_legacy_lessons_unrecorded_and_allows_empty_downgrade(
    tmp_path: Path,
) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'outcome.sqlite'}")
    config = _migration_config(engine)
    try:
        command.upgrade(config, _PREVIOUS)
        lessons = sa.Table(_TABLE, sa.MetaData(), autoload_with=engine)
        with engine.begin() as connection:
            connection.execute(
                lessons.insert().values(
                    id=uuid4().hex,
                    game_id=uuid4().hex,
                    source_position_id=uuid4().hex,
                    created_at=datetime(2026, 12, 9, tzinfo=UTC),
                    lesson_spec={"lesson_id": "legacy"},
                    explanation_digest="existing-digest",
                )
            )

        command.upgrade(config, "head")
        lessons = sa.Table(_TABLE, sa.MetaData(), autoload_with=engine)
        with engine.connect() as connection:
            row = connection.execute(sa.select(lessons)).mappings().one()
        assert {column: row[column] for column in _VALUES} == dict.fromkeys(_VALUES)
        assert row["explanation_digest"] == "existing-digest"

        command.downgrade(config, _PREVIOUS)
        lessons = sa.Table(_TABLE, sa.MetaData(), autoload_with=engine)
        assert _VALUES.keys().isdisjoint(lessons.c.keys())
        with engine.connect() as connection:
            assert connection.scalar(sa.select(lessons.c.lesson_spec)) == {"lesson_id": "legacy"}
    finally:
        engine.dispose()


@pytest.mark.parametrize("column", _VALUES)
def test_downgrade_refuses_to_discard_any_outcome_data(tmp_path: Path, column: str) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'recorded-outcome.sqlite'}")
    config = _migration_config(engine)
    try:
        command.upgrade(config, "head")
        lessons = sa.Table(_TABLE, sa.MetaData(), autoload_with=engine)
        with engine.begin() as connection:
            connection.execute(
                lessons.insert().values(
                    id=uuid4().hex,
                    game_id=uuid4().hex,
                    source_position_id=uuid4().hex,
                    created_at=datetime(2026, 12, 11, tzinfo=UTC),
                    lesson_spec={},
                    **{column: _VALUES[column]},
                )
            )

        with pytest.raises(RuntimeError, match="recorded explanation outcomes"):
            command.downgrade(config, _PREVIOUS)
        with engine.connect() as connection:
            assert connection.scalar(sa.select(lessons.c[column])) == _VALUES[column]
    finally:
        engine.dispose()
