"""Saved sentence proofs survive upgrades; downgrades cannot discard them."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from sqlmodel import create_engine

from spot64.persistence.database import _migration_config

_PREVIOUS = "20261211_29"
_TABLE = "persistedlessonopportunity"
_COLUMN = "explanation_sentence_proofs"


def _insert(engine: sa.Engine, **values: object) -> None:
    lessons = sa.Table(_TABLE, sa.MetaData(), autoload_with=engine)
    with engine.begin() as connection:
        connection.execute(
            lessons.insert().values(
                id=uuid4().hex,
                game_id=uuid4().hex,
                source_position_id=uuid4().hex,
                created_at=datetime(2026, 12, 12, tzinfo=UTC),
                lesson_spec={"lesson_id": "legacy"},
                **values,
            )
        )


def test_upgrading_leaves_legacy_lessons_without_proofs_and_allows_empty_downgrade(
    tmp_path: Path,
) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'proofs.sqlite'}")
    config = _migration_config(engine)
    try:
        command.upgrade(config, _PREVIOUS)
        _insert(engine, explanation_digest="existing-digest")

        command.upgrade(config, "head")
        lessons = sa.Table(_TABLE, sa.MetaData(), autoload_with=engine)
        with engine.connect() as connection:
            row = connection.execute(sa.select(lessons)).mappings().one()
        assert row[_COLUMN] is None
        assert row["explanation_digest"] == "existing-digest"

        command.downgrade(config, _PREVIOUS)
        lessons = sa.Table(_TABLE, sa.MetaData(), autoload_with=engine)
        assert _COLUMN not in lessons.c
        with engine.connect() as connection:
            assert connection.scalar(sa.select(lessons.c.lesson_spec)) == {"lesson_id": "legacy"}
    finally:
        engine.dispose()


def test_downgrade_refuses_to_discard_recorded_proofs(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'recorded-proofs.sqlite'}")
    config = _migration_config(engine)
    proofs = [{"claim": 0, "sentences": [[0, 12, 1]]}]
    try:
        command.upgrade(config, "head")
        _insert(engine, **{_COLUMN: proofs})

        with pytest.raises(RuntimeError, match="recorded sentence proofs"):
            command.downgrade(config, _PREVIOUS)
        lessons = sa.Table(_TABLE, sa.MetaData(), autoload_with=engine)
        with engine.connect() as connection:
            assert connection.scalar(sa.select(lessons.c[_COLUMN])) == proofs
    finally:
        engine.dispose()
