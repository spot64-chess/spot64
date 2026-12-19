from __future__ import annotations

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from spot64.persistence.database import _migration_config, create_database_engine

_PREVIOUS = "20261216_33"


def _insert_player_with_review(engine: sa.Engine) -> None:
    with engine.begin() as connection:
        connection.execute(
            sa.text("INSERT INTO player (id, created_at, preferences) VALUES ('p', :at, '{}')"),
            {"at": "2026-12-19 00:00:00"},
        )
        connection.execute(
            sa.text(
                "INSERT INTO foreignreview (id, player_id, source_card_id, source_review_id, "
                "reviewed_at, source_review_type, source_grade, source_interval, "
                "source_previous_interval, source_factor, source_answer_ms) VALUES "
                "('00000000000000000000000000000001', 'p', 1, 2, :at, 'review', 3, 1, 0, 0, 0)"
            ),
            {"at": "1970-01-01 00:00:00.002"},
        )


def test_upgrade_adds_an_empty_foreign_review_table(tmp_path: Path) -> None:
    engine = create_database_engine(f"sqlite:///{tmp_path / 'earlier.db'}")
    config = _migration_config(engine)
    try:
        command.upgrade(config, _PREVIOUS)
        assert "foreignreview" not in sa.inspect(engine).get_table_names()
        command.upgrade(config, "head")
        with engine.connect() as connection:
            assert connection.execute(sa.text("SELECT count(*) FROM foreignreview")).scalar() == 0
    finally:
        engine.dispose()


def test_a_spot64_field_the_source_cannot_supply_stays_null(tmp_path: Path) -> None:
    engine = create_database_engine(f"sqlite:///{tmp_path / 'reviews.db'}")
    config = _migration_config(engine)
    try:
        command.upgrade(config, "head")
        _insert_player_with_review(engine)
        with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
            connection.execute(sa.text("UPDATE foreignreview SET rating = 3"))
    finally:
        engine.dispose()


def test_downgrade_refuses_while_foreign_reviews_exist(tmp_path: Path) -> None:
    engine = create_database_engine(f"sqlite:///{tmp_path / 'reviews.db'}")
    config = _migration_config(engine)
    try:
        command.upgrade(config, "head")
        _insert_player_with_review(engine)
        with pytest.raises(RuntimeError, match="foreign reviews are recorded"):
            command.downgrade(config, _PREVIOUS)
        with engine.begin() as connection:
            connection.execute(sa.text("DELETE FROM foreignreview"))
        command.downgrade(config, _PREVIOUS)
        assert "foreignreview" not in sa.inspect(engine).get_table_names()
    finally:
        engine.dispose()
