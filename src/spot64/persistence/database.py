from __future__ import annotations

from collections.abc import Callable, Generator
from datetime import UTC, datetime
from os import environ
from pathlib import Path
from sqlite3 import Connection as SQLiteConnection
from typing import TYPE_CHECKING, Any, Final

from sqlalchemy import DateTime, event, inspect
from sqlalchemy.dialects.sqlite import DATETIME as SQLiteDateTime
from sqlalchemy.engine import Connection, Dialect, Engine, make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import ConnectionPoolEntry
from sqlmodel import Session, create_engine

from spot64.learning.diagnosis.taxonomy.migration import (
    DEFAULT_MIGRATION_TABLE,
    migrate_live_rows,
)
from spot64.persistence.models import load_models

if TYPE_CHECKING:
    from alembic.config import Config

DEFAULT_DATABASE_URL: Final = "sqlite:///database.db"
# Kept in step with the shipped Alembic graph by test_database_startup.py.
SQLITE_MIGRATION_HEAD: Final = "20261224_38"


def database_url_from_environment() -> str:
    database_url = environ.get("SPOT64_DATABASE_URL")
    if database_url is None:
        return DEFAULT_DATABASE_URL

    database_url = database_url.strip()
    if not database_url:
        raise ValueError("SPOT64_DATABASE_URL must not be blank")
    return database_url


sqlite_url: str = database_url_from_environment()


def _configure_sqlite(connection: SQLiteConnection, _: ConnectionPoolEntry) -> None:
    cursor = connection.cursor()
    try:
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA journal_mode=WAL")
    finally:
        cursor.close()


class UTCDateTime(SQLiteDateTime):
    """SQLite stores datetimes without an offset; Spot64 stores only UTC, so reads restore it.

    Without this, a loaded datetime is naive and the API returns it without an offset, which a
    browser reads as local time.
    """

    def result_processor(
        self, dialect: Dialect, coltype: object
    ) -> Callable[[Any], datetime | None]:
        parse = super().result_processor(dialect, coltype)

        def process(value: Any) -> datetime | None:
            parsed = parse(value) if parse is not None else value
            if isinstance(parsed, datetime) and parsed.tzinfo is None:
                return parsed.replace(tzinfo=UTC)
            return parsed

        return process


def create_database_engine(database_url: str) -> Engine:
    """Configure only SQLite; other database drivers retain their own defaults."""
    if make_url(database_url).get_backend_name() != "sqlite":
        return create_engine(database_url, echo=False)
    database_engine = create_engine(
        database_url, echo=False, connect_args={"check_same_thread": False}
    )
    # Every DateTime column of this engine reads back as an aware UTC datetime.
    database_engine.dialect.colspecs = {
        **database_engine.dialect.colspecs,
        DateTime: UTCDateTime,
    }
    event.listen(database_engine, "connect", _configure_sqlite)
    return database_engine


engine = create_database_engine(sqlite_url)


def _migration_config(database_engine: Engine) -> Config:
    from alembic.config import Config

    config = Config()
    config.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
    config.set_main_option(
        "sqlalchemy.url",
        database_engine.url.render_as_string(hide_password=False).replace("%", "%%"),
    )
    return config


def _has_user_tables(connection: Connection) -> bool:
    return any(
        table_name != "alembic_version" for table_name in inspect(connection).get_table_names()
    )


def _sqlite_has_current_revision(connection: Connection) -> bool:
    if connection.dialect.name != "sqlite":
        return False
    try:
        revisions = connection.exec_driver_sql("SELECT version_num FROM alembic_version LIMIT 2")
        return list(revisions.scalars()) == [SQLITE_MIGRATION_HEAD]
    except OperationalError:
        # Missing or unreadable version metadata goes through the full migration path.
        return False


def migrate_database(database_engine: Engine) -> None:
    load_models()
    with database_engine.begin() as connection:
        if _sqlite_has_current_revision(connection):
            return
        from alembic import command

        config = _migration_config(database_engine)
        config.attributes["connection"] = connection
        if not inspect(connection).has_table("alembic_version") and _has_user_tables(connection):
            command.stamp(config, "20260727_01")
        command.upgrade(config, "head")


def create_db_and_tables() -> None:
    migrate_database(engine)
    with Session(engine) as session:
        migrate_live_rows(session, DEFAULT_MIGRATION_TABLE)


def get_session() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session


def begin_read_snapshot(session: Session) -> None:
    """Make every following read of the session see one snapshot of the database."""
    connection = session.connection()
    driver_connection = connection.connection.driver_connection
    if isinstance(driver_connection, SQLiteConnection) and not driver_connection.in_transaction:
        # sqlite3's legacy SELECT mode otherwise observes a new WAL snapshot per query.
        connection.exec_driver_sql("BEGIN")
