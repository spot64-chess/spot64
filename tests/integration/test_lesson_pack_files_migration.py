"""Packs added before Spot64 kept files keep their lessons, in file order, after upgrade."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy.exc import IntegrityError

from spot64.persistence.database import _migration_config, create_database_engine

_PREVIOUS = "20261214_31"
# Not alphabetical, so an order by lesson id would not pass for file order.
_FILE_ORDER = ["zugzwang", "back-rank", "mate-in-one"]


def _add_pack(engine: sa.Engine, slug: str, lesson_ids: list[str]) -> str:
    """Rows as revision 31 wrote them: one lesson after another, in file order."""
    players = sa.Table("player", sa.MetaData(), autoload_with=engine)
    packs = sa.Table("lessonpack", sa.MetaData(), autoload_with=engine)
    lessons = sa.Table("packlesson", sa.MetaData(), autoload_with=engine)
    pack_id = uuid4().hex
    with engine.begin() as connection:
        if (
            connection.execute(sa.select(players.c.id).where(players.c.id == "owner")).first()
            is None
        ):
            connection.execute(
                players.insert().values(
                    id="owner", preferences={}, created_at=datetime(2026, 12, 1, tzinfo=UTC)
                )
            )
        connection.execute(
            packs.insert().values(
                id=pack_id,
                player_id="owner",
                pack_id=slug,
                title=slug,
                author="Author",
                licence="CC0-1.0",
                version="1.0",
                sha256="0" * 64,
                installed_at=datetime(2026, 12, 1, tzinfo=UTC),
                state="verified",
            )
        )
        for lesson_id in lesson_ids:
            connection.execute(
                lessons.insert().values(
                    id=uuid4().hex,
                    pack_id=pack_id,
                    lesson_id=lesson_id,
                    title=lesson_id,
                    payload={"id": lesson_id},
                    state="verified",
                )
            )
    return pack_id


def test_upgrade_orders_earlier_lessons_as_their_file_and_keeps_no_file(tmp_path: Path) -> None:
    engine = create_database_engine(f"sqlite:///{tmp_path / 'earlier.db'}")
    config = _migration_config(engine)
    try:
        command.upgrade(config, _PREVIOUS)
        first = _add_pack(engine, "first", _FILE_ORDER)
        # Interleaved rowids: a second pack added later must not shift the first's order.
        second = _add_pack(engine, "second", ["only", "after"])
        command.upgrade(config, "head")

        with engine.connect() as connection:
            rows = connection.execute(
                sa.text(
                    "SELECT pack_id, lesson_id, position, chapter_id, answers FROM packlesson "
                    "ORDER BY pack_id, position"
                )
            ).all()
            packs = connection.execute(
                sa.text("SELECT id, format_version, original FROM lessonpack")
            ).all()
        assert [(row.lesson_id, row.position) for row in rows if row.pack_id == first] == [
            ("zugzwang", 0),
            ("back-rank", 1),
            ("mate-in-one", 2),
        ]
        assert [(row.lesson_id, row.position) for row in rows if row.pack_id == second] == [
            ("only", 0),
            ("after", 1),
        ]
        assert {(row.chapter_id, row.answers) for row in rows} == {(None, None)}
        assert {(row.format_version, row.original) for row in packs} == {(1, None)}

        # Every earlier constraint stays, and each lesson has its own place.
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(sa.text("UPDATE packlesson SET failing_ply = 0"))
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(sa.text("UPDATE packlesson SET state = 'trusted'"))
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(
                sa.text("UPDATE packlesson SET position = 0 WHERE lesson_id = 'back-rank'")
            )
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(sa.text("UPDATE packlesson SET position = NULL"))
    finally:
        engine.dispose()


def test_downgrade_keeps_format_1_packs(tmp_path: Path) -> None:
    engine = create_database_engine(f"sqlite:///{tmp_path / 'format-1.db'}")
    config = _migration_config(engine)
    try:
        command.upgrade(config, _PREVIOUS)
        _add_pack(engine, "kept", _FILE_ORDER)
        command.upgrade(config, "head")

        command.downgrade(config, _PREVIOUS)
        with engine.connect() as connection:
            lessons = connection.execute(sa.text("SELECT lesson_id FROM packlesson")).all()
        assert sorted(row.lesson_id for row in lessons) == sorted(_FILE_ORDER)
        assert "position" not in {
            column["name"] for column in sa.inspect(engine).get_columns("packlesson")
        }
    finally:
        engine.dispose()


def test_downgrade_refuses_while_a_pack_keeps_its_file(tmp_path: Path) -> None:
    engine = create_database_engine(f"sqlite:///{tmp_path / 'kept.db'}")
    config = _migration_config(engine)
    try:
        command.upgrade(config, _PREVIOUS)
        _add_pack(engine, "kept-file", _FILE_ORDER)
        command.upgrade(config, "head")
        with engine.begin() as connection:
            connection.execute(sa.text("UPDATE lessonpack SET original = X'7b7d'"))

        with pytest.raises(RuntimeError, match="lesson packs keep their files"):
            command.downgrade(config, _PREVIOUS)
        with engine.connect() as connection:
            assert connection.scalar(sa.text("SELECT original FROM lessonpack")) == b"{}"
    finally:
        engine.dispose()


def test_downgrade_refuses_while_a_format_2_pack_is_installed(tmp_path: Path) -> None:
    engine = create_database_engine(f"sqlite:///{tmp_path / 'format-2.db'}")
    config = _migration_config(engine)
    try:
        command.upgrade(config, _PREVIOUS)
        _add_pack(engine, "course", _FILE_ORDER)
        command.upgrade(config, "head")
        with engine.begin() as connection:
            connection.execute(sa.text("UPDATE lessonpack SET format_version = 2"))

        with pytest.raises(RuntimeError, match="format 2 lesson pack"):
            command.downgrade(config, _PREVIOUS)
        with engine.connect() as connection:
            assert connection.scalar(sa.text("SELECT format_version FROM lessonpack")) == 2
            assert connection.scalar(sa.text("SELECT COUNT(*) FROM packlesson")) == 3
    finally:
        engine.dispose()
