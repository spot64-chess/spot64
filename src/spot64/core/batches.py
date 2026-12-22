"""``column IN (...)`` statements for ID lists that grow with a player's data.

SQLite binds one variable per listed value and refuses a statement with more than its
limit (32766 by default, 999 before SQLite 3.32). Batches keep every statement far
below both. They run in the caller's transaction or read snapshot; nothing here commits.
"""

from __future__ import annotations

from collections.abc import Iterable
from itertools import batched
from typing import Any
from uuid import UUID

from sqlalchemy import Delete, Update
from sqlalchemy.orm import Mapped
from sqlmodel import Session
from sqlmodel.sql.expression import SelectOfScalar

IN_BATCH_SIZE = 500


def select_in[T](
    session: Session,
    statement: SelectOfScalar[T],
    column: Mapped[Any],
    values: Iterable[str | UUID],
) -> list[T]:
    """Rows of ``statement`` whose ``column`` is one of ``values``.

    Rows arrive batch by batch, so a caller that needs an order sorts them itself.
    """
    return [
        value
        for batch in batched(values, IN_BATCH_SIZE)
        for value in session.exec(statement.where(column.in_(batch))).all()
    ]


def execute_in(
    session: Session,
    statement: Delete | Update,
    column: Mapped[Any],
    values: Iterable[str | UUID],
) -> None:
    """Run ``statement`` on the rows whose ``column`` is one of ``values``.

    The session learns which of its loaded rows changed from the database ("fetch"). By
    default SQLAlchemy compares every loaded row with every listed value in Python, for
    every batch, which took 30 s for a player with 400 analysed games.
    """
    for batch in batched(values, IN_BATCH_SIZE):
        session.execute(
            statement.where(column.in_(batch)),
            execution_options={"synchronize_session": "fetch"},
        )
