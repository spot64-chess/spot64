from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from alembic.script import ScriptDirectory

from spot64.persistence.database import (
    SQLITE_MIGRATION_HEAD,
    _migration_config,
    create_database_engine,
    migrate_database,
)


def test_sqlite_startup_revision_matches_the_shipped_graph() -> None:
    engine = create_database_engine("sqlite://")
    try:
        assert ScriptDirectory.from_config(_migration_config(engine)).get_heads() == [
            SQLITE_MIGRATION_HEAD
        ]
    finally:
        engine.dispose()


@pytest.mark.parametrize("already_current", [True, False])
def test_startup_imports_alembic_only_to_migrate_sqlite(
    tmp_path: Path, already_current: bool
) -> None:
    url = f"sqlite:///{tmp_path / 'player.db'}"
    if already_current:
        engine = create_database_engine(url)
        try:
            migrate_database(engine)
        finally:
            engine.dispose()
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; import spot64.api.app; "
            "assert 'alembic' not in sys.modules; "
            "from spot64.persistence.database import create_db_and_tables; "
            "create_db_and_tables(); "
            f"assert ('alembic' not in sys.modules) is {already_current}",
        ],
        env={**os.environ, "SPOT64_DATABASE_URL": url},
        check=True,
        timeout=15,
    )
