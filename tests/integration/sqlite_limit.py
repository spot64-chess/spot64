"""Hold a test session to SQLite's default limit on the variables of one statement."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from sqlmodel import Session

SQLITE_VARIABLE_LIMIT = 32_766


@contextmanager
def sqlite_variable_limit(session: Session) -> Iterator[None]:
    """Some SQLite builds raise the limit, which would hide an unbounded ``IN`` list."""
    connection = session.connection().connection.driver_connection
    assert isinstance(connection, sqlite3.Connection)
    previous = connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, SQLITE_VARIABLE_LIMIT)
    try:
        yield
    finally:
        connection.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, previous)
