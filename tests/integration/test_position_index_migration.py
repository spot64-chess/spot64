from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from spot64.chess.analysis.models import EngineAnalysis
from spot64.core.batches import select_in
from spot64.learning.evidence.models import Evidence
from spot64.persistence.database import _migration_config, create_database_engine, migrate_database

_BEFORE = "20261221_35"
_INDEXES = {
    "engineanalysis": "ix_engineanalysis_position_id",
    "evidence": "ix_evidence_position_id",
}


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = create_database_engine(f"sqlite:///{tmp_path / 'positions.db'}")
    yield engine
    engine.dispose()


def _indexed(engine: Engine) -> dict[str, list[str | None]]:
    """The columns of each position index the database has."""
    inspector = sa.inspect(engine)
    return {
        str(index["name"]): index["column_names"]
        for table in _INDEXES
        for index in inspector.get_indexes(table)
        if index["name"] == _INDEXES[table]
    }


def _insert_rows(engine: Engine) -> None:
    with engine.begin() as connection:
        for number in range(3):
            connection.execute(
                sa.text(
                    "INSERT INTO engineanalysis (id, position_id, config, created_at, raw_result) "
                    "VALUES (:id, :position, '{}', '2026-12-21 00:00:00', '[]')"
                ),
                {"id": f"{number:032x}", "position": f"{number % 2:032x}"},
            )
            connection.execute(
                sa.text(
                    "INSERT INTO evidence (evidence_id, kind, position_id, engine_analysis_id, "
                    "claim, payload, producer) VALUES (:id, 'k', :position, 'a', 'c', '{}', '{}')"
                ),
                {"id": f"evidence-{number}", "position": f"position-{number % 2}"},
            )


def _rows(engine: Engine) -> list[list[tuple[object, ...]]]:
    with engine.connect() as connection:
        return [
            [tuple(row) for row in connection.execute(sa.text(f"SELECT * FROM {table} ORDER BY 1"))]
            for table in _INDEXES
        ]


def test_upgrade_and_downgrade_change_the_indexes_and_no_row(engine: Engine) -> None:
    config = _migration_config(engine)
    command.upgrade(config, _BEFORE)
    _insert_rows(engine)
    rows = _rows(engine)
    assert [len(table) for table in rows] == [3, 3]
    assert _indexed(engine) == {}

    command.upgrade(config, "head")
    # Several rows share a position, so the indexes are not unique.
    assert _indexed(engine) == {name: ["position_id"] for name in _INDEXES.values()}
    assert _rows(engine) == rows

    command.downgrade(config, _BEFORE)
    assert _indexed(engine) == {}
    assert _rows(engine) == rows
    command.upgrade(config, "head")
    assert set(_indexed(engine)) == set(_INDEXES.values())


@pytest.mark.parametrize("table", _INDEXES)
def test_an_interrupted_upgrade_or_downgrade_finishes_on_retry(engine: Engine, table: str) -> None:
    config = _migration_config(engine)
    command.upgrade(config, _BEFORE)
    create = sa.text(f"CREATE INDEX {_INDEXES[table]} ON {table} (position_id)")
    with engine.begin() as connection:
        connection.execute(create)
    command.upgrade(config, "head")
    assert set(_indexed(engine)) == set(_INDEXES.values())

    with engine.begin() as connection:
        connection.execute(sa.text(f"DROP INDEX {_INDEXES[table]}"))
    command.downgrade(config, _BEFORE)
    assert _indexed(engine) == {}


def test_a_database_without_the_tables_upgrades(engine: Engine) -> None:
    config = _migration_config(engine)
    command.upgrade(config, _BEFORE)
    with engine.begin() as connection:
        for table in _INDEXES:
            connection.execute(sa.text(f"DROP TABLE {table}"))
    command.upgrade(config, "head")
    command.downgrade(config, _BEFORE)


def test_reads_by_position_use_the_indexes(engine: Engine) -> None:
    migrate_database(engine)
    statements: list[tuple[str, Any]] = []

    def capture(_1: Any, _2: Any, statement: str, parameters: Any, *_: Any) -> None:
        statements.append((statement, parameters))

    ids = [uuid4(), uuid4()]
    with Session(engine) as session:
        connection = session.connection()
        event.listen(connection, "before_cursor_execute", capture)
        # The reads of the archive export and of deletion.
        select_in(session, select(EngineAnalysis), col(EngineAnalysis.position_id), ids)
        select_in(session, select(Evidence), col(Evidence.position_id), map(str, ids))
        event.remove(connection, "before_cursor_execute", capture)
        plans = [
            [row[3] for row in connection.exec_driver_sql("EXPLAIN QUERY PLAN " + sql, parameters)]
            for sql, parameters in statements
        ]
    assert len(plans) == 2
    for index, plan in zip(_INDEXES.values(), plans, strict=True):
        assert any(index in step for step in plan), plan
        assert not any(step.startswith("SCAN") for step in plan), plan
