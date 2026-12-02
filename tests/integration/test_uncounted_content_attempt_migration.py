"""Legacy content attempts all counted; uncounted repeat answers cannot be downgraded away."""

from __future__ import annotations

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from sqlmodel import create_engine

from spot64.persistence.database import _migration_config

INSERT_ATTEMPT = sa.text(
    "INSERT INTO contentattempt (id, item_id, player_id, started_at, completed_at, success, "
    "hint_assisted, response_payload) VALUES (:id, 'item', 'owner', '2026-11-30 10:00:00', "
    "'2026-11-30 10:00:01', 1, 0, '{\"move\": \"Nxb5\"}')"
)


def _tables(engine: sa.Engine) -> set[str]:
    return set(sa.inspect(engine).get_table_names())


def test_legacy_attempts_count_and_downgrade_refuses_uncounted_answers(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'uncounted.sqlite'}")
    config = _migration_config(engine)
    try:
        command.upgrade(config, "head")
        command.downgrade(config, "20261127_26")
        assert "uncountedcontentattempt" not in _tables(engine)
        with engine.begin() as connection:
            connection.execute(INSERT_ATTEMPT, {"id": "legacy"})

        command.upgrade(config, "head")
        with engine.begin() as connection:
            assert (
                connection.execute(
                    sa.text("SELECT COUNT(*) FROM uncountedcontentattempt")
                ).scalar_one()
                == 0
            )
            connection.execute(INSERT_ATTEMPT, {"id": "repeat"})
            connection.execute(
                sa.text(
                    "INSERT INTO uncountedcontentattempt (attempt_id, player_id) "
                    "VALUES ('repeat', 'owner')"
                )
            )

        with pytest.raises(RuntimeError, match="Cannot downgrade"):
            command.downgrade(config, "20261127_26")
        assert "uncountedcontentattempt" in _tables(engine)

        with engine.begin() as connection:
            connection.execute(sa.text("DELETE FROM uncountedcontentattempt"))
        command.downgrade(config, "20261127_26")
        assert "uncountedcontentattempt" not in _tables(engine)
        with engine.connect() as connection:
            assert connection.execute(
                sa.text("SELECT id FROM contentattempt ORDER BY id")
            ).all() == [("legacy",), ("repeat",)]
    finally:
        engine.dispose()
