"""Keep each installed lesson pack's file and its lessons' order, ready for format 2.

``lessonpack`` gains ``format_version`` (every earlier pack is format 1) and
``original``, the uploaded bytes; packs installed before this revision have no
copy, because Spot64 never kept one. ``packlesson`` gains ``position``, the
lesson's place in the file, plus ``chapter_id`` and ``answers`` for format 2
courses. Earlier rows get positions in the order they were added, which is the
order of their file: install added them one by one in file order, and SQLite
gives each new row a higher ``rowid``.

Downgrade refuses while a format 2 pack is installed, because earlier versions
cannot read it, and while any pack keeps its file, because dropping the column
would lose the only copy that Save pack file returns; restore the pre-migration
backup instead. Otherwise, with only earlier installs, it drops the new columns.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261216_32"
down_revision: str | Sequence[str] | None = "20261214_31"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PACKS = "lessonpack"
_LESSONS = "packlesson"
_POSITION_UNIQUE = "uq_packlesson_pack_position"


def _columns(table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if "format_version" not in _columns(_PACKS):
        with op.batch_alter_table(_PACKS) as batch:
            batch.add_column(
                sa.Column("format_version", sa.Integer(), nullable=False, server_default="1")
            )
            batch.add_column(sa.Column("original", sa.LargeBinary(), nullable=True))
    if "position" not in _columns(_LESSONS):
        # Columns and an index only: rebuilding the table would reflect every table its
        # foreign keys reach, which a partly created legacy database may lack.
        with op.batch_alter_table(_LESSONS) as batch:
            batch.add_column(
                sa.Column("position", sa.Integer(), nullable=False, server_default="0")
            )
            batch.add_column(sa.Column("chapter_id", sa.String(), nullable=True))
            batch.add_column(sa.Column("answers", sa.JSON(), nullable=True))
        op.execute(
            """
            UPDATE packlesson SET position = (
                SELECT COUNT(*) FROM packlesson AS earlier
                WHERE earlier.pack_id = packlesson.pack_id AND earlier.rowid < packlesson.rowid
            )
            """
        )
        op.create_index(_POSITION_UNIQUE, _LESSONS, ["pack_id", "position"], unique=True)


def downgrade() -> None:
    if "format_version" not in _columns(_PACKS):
        return
    packs = sa.table(
        _PACKS, sa.column("format_version", sa.Integer()), sa.column("original", sa.LargeBinary())
    )
    for refused, reason in (
        (packs.c.format_version != 1, "a format 2 lesson pack is installed"),
        (packs.c.original.is_not(None), "lesson packs keep their files"),
    ):
        if op.get_bind().execute(sa.select(1).select_from(packs).where(refused).limit(1)).first():
            raise RuntimeError(
                f"Cannot downgrade while {reason}; restore the pre-migration backup instead."
            )
    op.drop_index(_POSITION_UNIQUE, table_name=_LESSONS)
    # Native DROP COLUMN, as upgrade avoids rebuilding the tables.
    for column in ("answers", "chapter_id", "position"):
        op.drop_column(_LESSONS, column)
    for column in ("original", "format_version"):
        op.drop_column(_PACKS, column)
