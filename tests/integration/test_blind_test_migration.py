from __future__ import annotations

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy.engine import Engine

from spot64.persistence.database import _migration_config, create_database_engine, migrate_database

_BEFORE = "20261222_36"
_REVISION = "20261224_37"
_TABLES = {"blindtest", "blindtestposition"}


def _migrate(engine: Engine, revision: str, *, down: bool = False) -> None:
    (command.downgrade if down else command.upgrade)(_migration_config(engine), revision)


def _tables(engine: Engine) -> set[str]:
    return set(sa.inspect(engine).get_table_names())


def test_an_upgrade_keeps_the_players_rows_and_a_downgrade_never_drops_a_test(
    tmp_path: Path,
) -> None:
    engine = create_database_engine(f"sqlite:///{tmp_path / 'blind.db'}")
    _migrate(engine, _BEFORE)
    assert not _TABLES & _tables(engine)
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO player (id, created_at, preferences) "
                "VALUES ('player', '2026-12-24 00:00:00', '{}')"
            )
        )

    migrate_database(engine)
    assert _TABLES <= _tables(engine)

    _migrate(engine, _BEFORE, down=True)
    assert not _TABLES & _tables(engine)

    _migrate(engine, _REVISION)
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO blindtest (id, player_id, kind, created_at, rest_ideas) "
                "VALUES ('test', 'player', 'first', '2026-12-24 00:00:00', '[]')"
            )
        )
    with pytest.raises(RuntimeError, match="Cannot downgrade while blind tests are recorded"):
        _migrate(engine, _BEFORE, down=True)
    with engine.connect() as connection:
        assert connection.execute(sa.text("SELECT id FROM blindtest")).scalars().all() == ["test"]
        assert connection.execute(sa.text("SELECT id FROM player")).scalars().all() == ["player"]
    engine.dispose()
