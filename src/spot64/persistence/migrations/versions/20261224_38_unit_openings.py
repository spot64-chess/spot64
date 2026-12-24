"""Record when a player first and last opened a unit of the foundations path.

``unitopening`` is a new player table. It starts empty: units opened before this
version were never recorded.

Downgrade refuses while any opening is recorded, because an earlier version would drop
the player's rows without a trace; restore the pre-migration backup instead.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261224_38"
down_revision: str | Sequence[str] | None = "20261224_37"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OPENINGS = "unitopening"


def _exists() -> bool:
    return _OPENINGS in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if _exists():
        return
    op.create_table(
        _OPENINGS,
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("player_id", sa.String(), nullable=False),
        sa.Column("pack_id", sa.String(), nullable=False),
        sa.Column("unit_id", sa.String(), nullable=False),
        sa.Column("first_opened_at", sa.DateTime(), nullable=False),
        sa.Column("last_opened_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["player_id"], ["player.id"]),
        sa.UniqueConstraint("player_id", "pack_id", "unit_id", name="uq_unitopening_unit"),
        sa.CheckConstraint("last_opened_at >= first_opened_at", name="ck_unitopening_order"),
    )
    op.create_index("ix_unitopening_player_id", _OPENINGS, ["player_id"])


def downgrade() -> None:
    if not _exists():
        return
    openings = sa.table(_OPENINGS, sa.column("id", sa.String()))
    if op.get_bind().execute(sa.select(openings.c.id).limit(1)).first() is not None:
        raise RuntimeError(
            "Cannot downgrade while opened units are recorded; restore the "
            "pre-migration backup instead."
        )
    op.drop_index("ix_unitopening_player_id", table_name=_OPENINGS)
    op.drop_table(_OPENINGS)
