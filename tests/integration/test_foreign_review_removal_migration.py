from __future__ import annotations

from pathlib import Path

import sqlalchemy as sa
from alembic import command

from spot64.persistence.database import _migration_config, create_database_engine

_BEFORE_TABLE = "20261216_33"
_WITH_TABLE = "20261219_34"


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


def test_upgrade_deletes_stored_foreign_reviews_with_their_table(tmp_path: Path) -> None:
    engine = create_database_engine(f"sqlite:///{tmp_path / 'reviews.db'}")
    config = _migration_config(engine)
    try:
        command.upgrade(config, _WITH_TABLE)
        _insert_player_with_review(engine)
        command.upgrade(config, "head")
        assert "foreignreview" not in sa.inspect(engine).get_table_names()
        with engine.connect() as connection:
            assert connection.execute(sa.text("SELECT count(*) FROM player")).scalar() == 1
    finally:
        engine.dispose()


def test_a_database_from_before_the_table_upgrades_without_it(tmp_path: Path) -> None:
    engine = create_database_engine(f"sqlite:///{tmp_path / 'earlier.db'}")
    config = _migration_config(engine)
    try:
        command.upgrade(config, _BEFORE_TABLE)
        command.upgrade(config, "head")
        assert "foreignreview" not in sa.inspect(engine).get_table_names()
    finally:
        engine.dispose()


def test_downgrade_recreates_the_empty_table_and_continues(tmp_path: Path) -> None:
    engine = create_database_engine(f"sqlite:///{tmp_path / 'reviews.db'}")
    config = _migration_config(engine)
    try:
        command.upgrade(config, "head")
        command.downgrade(config, _WITH_TABLE)
        with engine.connect() as connection:
            assert connection.execute(sa.text("SELECT count(*) FROM foreignreview")).scalar() == 0
        command.downgrade(config, _BEFORE_TABLE)
        assert "foreignreview" not in sa.inspect(engine).get_table_names()
    finally:
        engine.dispose()
