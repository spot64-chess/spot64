"""Record checkpoint attempts in courses with units, and mark packs Spot64 installs itself.

``checkpointattempt`` and ``checkpointposition`` are new player tables: a player's
attempts at a unit's checkpoint and the positions each attempt showed. They start
empty. ``lessonpack`` gains ``builtin``; every earlier pack was added by its player.

Downgrade refuses while any checkpoint attempt exists, because an earlier version
would drop the player's progress without a trace, and while a built-in pack is
installed, because an earlier version would count it toward the player's pack
limit and offer to uninstall it; restore the pre-migration backup instead.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261216_33"
down_revision: str | Sequence[str] | None = "20261216_32"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ATTEMPTS = "checkpointattempt"
_POSITIONS = "checkpointposition"
_PACKS = "lessonpack"


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    tables = _tables()
    if _ATTEMPTS not in tables:
        op.create_table(
            _ATTEMPTS,
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("player_id", sa.String(), nullable=False),
            sa.Column("pack_id", sa.String(), nullable=False),
            sa.Column("pack_version", sa.String(), nullable=False),
            sa.Column("pack_sha256", sa.String(), nullable=False),
            sa.Column("unit_id", sa.String(), nullable=False),
            sa.Column("state", sa.String(), nullable=False),
            sa.Column("positions", sa.Integer(), nullable=False),
            sa.Column("review", sa.Integer(), nullable=False),
            sa.Column("pass_mark", sa.Integer(), nullable=False),
            sa.Column("started_at", sa.DateTime(), nullable=False),
            sa.Column("finished_at", sa.DateTime(), nullable=True),
            sa.Column("retry_from", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["player_id"], ["player.id"]),
            sa.CheckConstraint(
                "state IN ('open', 'passed', 'failed', 'interrupted')",
                name="ck_checkpointattempt_state",
            ),
            sa.CheckConstraint(
                "review >= 0 AND review < positions AND pass_mark >= 1 AND pass_mark <= positions",
                name="ck_checkpointattempt_numbers",
            ),
            sa.CheckConstraint(
                "(state = 'open') = (finished_at IS NULL)", name="ck_checkpointattempt_finished"
            ),
            sa.CheckConstraint(
                "(state = 'failed') = (retry_from IS NOT NULL)", name="ck_checkpointattempt_retry"
            ),
        )
        op.create_index("ix_checkpointattempt_player_id", _ATTEMPTS, ["player_id"])
        op.create_index(
            "uq_checkpointattempt_open_unit",
            _ATTEMPTS,
            ["player_id", "pack_id", "unit_id"],
            unique=True,
            sqlite_where=sa.text("state = 'open'"),
            postgresql_where=sa.text("state = 'open'"),
        )
    if _POSITIONS not in tables:
        op.create_table(
            _POSITIONS,
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("attempt_id", sa.String(), nullable=False),
            sa.Column("player_id", sa.String(), nullable=False),
            sa.Column("position", sa.Integer(), nullable=False),
            sa.Column("page_id", sa.String(), nullable=False),
            sa.Column("review", sa.Boolean(), nullable=False),
            sa.Column("position_key", sa.String(), nullable=False),
            sa.Column("concepts", sa.JSON(), nullable=False),
            sa.Column("served_at", sa.DateTime(), nullable=True),
            sa.Column("answered_at", sa.DateTime(), nullable=True),
            sa.Column("move", sa.String(), nullable=True),
            sa.Column("verdict", sa.String(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["attempt_id"], [f"{_ATTEMPTS}.id"]),
            sa.ForeignKeyConstraint(["player_id"], ["player.id"]),
            sa.UniqueConstraint(
                "attempt_id", "position", name="uq_checkpointposition_attempt_position"
            ),
            sa.CheckConstraint(
                "verdict IS NULL OR verdict IN ('accepted', 'sound', 'not_accepted')",
                name="ck_checkpointposition_verdict",
            ),
            sa.CheckConstraint(
                "(answered_at IS NULL) = (move IS NULL) AND (move IS NULL) = (verdict IS NULL)",
                name="ck_checkpointposition_answer",
            ),
            sa.CheckConstraint(
                "answered_at IS NULL OR served_at IS NOT NULL",
                name="ck_checkpointposition_served",
            ),
        )
        op.create_index("ix_checkpointposition_attempt_id", _POSITIONS, ["attempt_id"])
        op.create_index("ix_checkpointposition_player_id", _POSITIONS, ["player_id"])
    if _PACKS in tables and "builtin" not in {
        column["name"] for column in sa.inspect(op.get_bind()).get_columns(_PACKS)
    }:
        # Native ADD COLUMN, as revision 32 does, so packlesson's foreign keys are not rebuilt.
        op.add_column(
            _PACKS, sa.Column("builtin", sa.Boolean(), nullable=False, server_default=sa.false())
        )


def downgrade() -> None:
    connection = op.get_bind()
    tables = _tables()
    if _ATTEMPTS in tables:
        attempts = sa.table(_ATTEMPTS, sa.column("id", sa.String()))
        if connection.execute(sa.select(attempts.c.id).limit(1)).first() is not None:
            raise RuntimeError(
                "Cannot downgrade while checkpoint attempts are recorded; restore the "
                "pre-migration backup instead."
            )
    if _PACKS in tables and "builtin" in {
        column["name"] for column in sa.inspect(connection).get_columns(_PACKS)
    }:
        packs = sa.table(_PACKS, sa.column("builtin", sa.Boolean()))
        if connection.execute(
            sa.select(1).select_from(packs).where(packs.c.builtin.is_(True)).limit(1)
        ).first():
            raise RuntimeError(
                "Cannot downgrade while a built-in lesson pack is installed; restore the "
                "pre-migration backup instead."
            )
        op.drop_column(_PACKS, "builtin")
    if _POSITIONS in tables:
        op.drop_index("ix_checkpointposition_player_id", table_name=_POSITIONS)
        op.drop_index("ix_checkpointposition_attempt_id", table_name=_POSITIONS)
        op.drop_table(_POSITIONS)
    if _ATTEMPTS in tables:
        op.drop_index("uq_checkpointattempt_open_unit", table_name=_ATTEMPTS)
        op.drop_index("ix_checkpointattempt_player_id", table_name=_ATTEMPTS)
        op.drop_table(_ATTEMPTS)
