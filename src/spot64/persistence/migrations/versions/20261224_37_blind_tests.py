"""Record blind transfer tests and the positions each one showed.

``blindtest`` and ``blindtestposition`` are new player tables. They start empty, and
the withdrawn results in ``transfermeasurement`` do not change.

Downgrade refuses while any blind test exists, because an earlier version would drop
the player's results without a trace; restore the pre-migration backup instead.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261224_37"
down_revision: str | Sequence[str] | None = "20261222_36"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TESTS = "blindtest"
_POSITIONS = "blindtestposition"


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    tables = _tables()
    if _TESTS not in tables:
        op.create_table(
            _TESTS,
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("player_id", sa.String(), nullable=False),
            sa.Column("kind", sa.String(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("rest_ideas", sa.JSON(), nullable=False),
            sa.Column("rest_until", sa.DateTime(), nullable=True),
            sa.Column("test_set", sa.Integer(), nullable=True),
            sa.Column("opened_at", sa.DateTime(), nullable=True),
            sa.Column("closed_at", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["player_id"], ["player.id"]),
            sa.CheckConstraint("kind IN ('first', 'second')", name="ck_blindtest_kind"),
            sa.CheckConstraint(
                "(test_set IS NULL) = (opened_at IS NULL)"
                " AND (test_set IS NULL OR test_set BETWEEN 1 AND 3)",
                name="ck_blindtest_set",
            ),
            sa.CheckConstraint("kind = 'second' OR rest_until IS NULL", name="ck_blindtest_rest"),
        )
        op.create_index("ix_blindtest_player_id", _TESTS, ["player_id"])
        op.create_index(
            "uq_blindtest_unclosed_player",
            _TESTS,
            ["player_id"],
            unique=True,
            sqlite_where=sa.text("closed_at IS NULL"),
            postgresql_where=sa.text("closed_at IS NULL"),
        )
    if _POSITIONS not in tables:
        op.create_table(
            _POSITIONS,
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("test_id", sa.String(), nullable=False),
            sa.Column("player_id", sa.String(), nullable=False),
            sa.Column("part", sa.Integer(), nullable=False),
            sa.Column("number", sa.Integer(), nullable=False),
            sa.Column("position_id", sa.String(), nullable=False),
            sa.Column("fen", sa.String(), nullable=False),
            sa.Column("idea", sa.String(), nullable=True),
            sa.Column("served_at", sa.DateTime(), nullable=True),
            sa.Column("answered_at", sa.DateTime(), nullable=True),
            sa.Column("move", sa.String(), nullable=True),
            sa.Column("passed", sa.Boolean(), nullable=True),
            sa.Column("last_trained_at", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["test_id"], [f"{_TESTS}.id"]),
            sa.ForeignKeyConstraint(["player_id"], ["player.id"]),
            sa.UniqueConstraint("test_id", "number", name="uq_blindtestposition_test_number"),
            sa.UniqueConstraint(
                "player_id", "position_id", name="uq_blindtestposition_player_position"
            ),
            sa.CheckConstraint(
                "number >= 0 AND part BETWEEN 1 AND 5", name="ck_blindtestposition_order"
            ),
            sa.CheckConstraint(
                "(answered_at IS NULL) = (move IS NULL) AND (move IS NULL) = (passed IS NULL)",
                name="ck_blindtestposition_answer",
            ),
            sa.CheckConstraint(
                "answered_at IS NULL OR served_at IS NOT NULL", name="ck_blindtestposition_served"
            ),
            sa.CheckConstraint(
                "last_trained_at IS NULL OR (idea IS NOT NULL AND answered_at IS NOT NULL)",
                name="ck_blindtestposition_trained",
            ),
        )
        op.create_index("ix_blindtestposition_test_id", _POSITIONS, ["test_id"])
        op.create_index("ix_blindtestposition_player_id", _POSITIONS, ["player_id"])


def downgrade() -> None:
    connection = op.get_bind()
    tables = _tables()
    if _TESTS in tables:
        tests = sa.table(_TESTS, sa.column("id", sa.String()))
        if connection.execute(sa.select(tests.c.id).limit(1)).first() is not None:
            raise RuntimeError(
                "Cannot downgrade while blind tests are recorded; restore the "
                "pre-migration backup instead."
            )
    if _POSITIONS in tables:
        op.drop_index("ix_blindtestposition_player_id", table_name=_POSITIONS)
        op.drop_index("ix_blindtestposition_test_id", table_name=_POSITIONS)
        op.drop_table(_POSITIONS)
    if _TESTS in tables:
        op.drop_index("uq_blindtest_unclosed_player", table_name=_TESTS)
        op.drop_index("ix_blindtest_player_id", table_name=_TESTS)
        op.drop_table(_TESTS)
