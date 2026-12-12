"""Saved sentence proofs survive upgrades; downgrades cannot discard them."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from sqlmodel import Session, create_engine

from spot64.chess.analysis.models import PersistedLessonOpportunity, StoredSentenceProofs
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


def _insert_orm(engine: sa.Engine, proofs: StoredSentenceProofs | None) -> None:
    with Session(engine) as session:
        session.add(
            PersistedLessonOpportunity(
                game_id=uuid4(),
                source_position_id=uuid4(),
                lesson_spec={"lesson_id": "new"},
                explanation_sentence_proofs=proofs,
            )
        )
        session.commit()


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

        _insert_orm(engine, None)
        _insert(engine, **{_COLUMN: sa.JSON.NULL})
        with engine.connect() as connection:
            stored = connection.scalars(sa.select(sa.cast(lessons.c[_COLUMN], sa.String))).all()
        assert stored.count(None) == 2
        assert stored.count("null") == 1

        command.downgrade(config, _PREVIOUS)
        lessons = sa.Table(_TABLE, sa.MetaData(), autoload_with=engine)
        assert _COLUMN not in lessons.c
        with engine.connect() as connection:
            assert {"lesson_id": "legacy"} in connection.scalars(sa.select(lessons.c.lesson_spec))
    finally:
        engine.dispose()


def test_downgrade_refuses_to_discard_recorded_proofs(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'recorded-proofs.sqlite'}")
    config = _migration_config(engine)
    proofs: StoredSentenceProofs = [[(12, 1), (30, None), (52, "advice")]]
    try:
        command.upgrade(config, "head")
        _insert_orm(engine, proofs)

        with pytest.raises(RuntimeError, match="recorded sentence proofs"):
            command.downgrade(config, _PREVIOUS)
        lessons = sa.Table(_TABLE, sa.MetaData(), autoload_with=engine)
        with engine.connect() as connection:
            assert connection.scalar(sa.select(lessons.c[_COLUMN])) == [
                [[12, 1], [30, None], [52, "advice"]]
            ]
    finally:
        engine.dispose()
