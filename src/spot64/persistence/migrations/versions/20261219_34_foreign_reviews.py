"""Keep reviews from another app's review log, apart from Spot64's own reviews.

``foreignreview`` is a new player table: one row of another app's review log per
player, with the source's values as written and the Spot64 review fields it cannot
supply always null. It starts empty, and nothing reads it to schedule, grade or count.

Downgrade refuses while any foreign review exists, because an earlier version would
drop them without a trace; restore the pre-migration backup instead.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261219_34"
down_revision: str | Sequence[str] | None = "20261216_33"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REVIEWS = "foreignreview"
_TYPES = ("learning", "review", "relearning", "filtered", "manual", "rescheduled")


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    if _REVIEWS in _tables():
        return
    op.create_table(
        _REVIEWS,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("player_id", sa.String(), nullable=False),
        sa.Column("source_card_id", sa.Integer(), nullable=False),
        sa.Column("source_review_id", sa.Integer(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(), nullable=False),
        sa.Column("source_review_type", sa.String(), nullable=False),
        sa.Column("source_grade", sa.Integer(), nullable=True),
        sa.Column("source_interval", sa.Integer(), nullable=False),
        sa.Column("source_previous_interval", sa.Integer(), nullable=False),
        sa.Column("source_factor", sa.Integer(), nullable=False),
        sa.Column("source_answer_ms", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.String(), nullable=True),
        sa.Column("success", sa.Boolean(), nullable=True),
        sa.Column("hints_used", sa.Integer(), nullable=True),
        sa.Column("elapsed_ms", sa.Integer(), nullable=True),
        sa.Column("rating", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["player_id"], ["player.id"]),
        sa.UniqueConstraint(
            "player_id", "source_card_id", "source_review_id", name="uq_foreign_review_source"
        ),
        sa.CheckConstraint(
            "source_review_type IN (" + ", ".join(f"'{kind}'" for kind in _TYPES) + ")",
            name="ck_foreignreview_type",
        ),
        sa.CheckConstraint(
            "source_grade IS NULL OR (source_grade >= 1 AND source_grade <= 4)",
            name="ck_foreignreview_grade",
        ),
        sa.CheckConstraint(
            "item_id IS NULL AND success IS NULL AND hints_used IS NULL "
            "AND elapsed_ms IS NULL AND rating IS NULL",
            name="ck_foreignreview_not_recorded",
        ),
    )
    op.create_index("ix_foreignreview_player_id", _REVIEWS, ["player_id"])


def downgrade() -> None:
    if _REVIEWS not in _tables():
        return
    reviews = sa.table(_REVIEWS, sa.column("id", sa.Uuid()))
    if op.get_bind().execute(sa.select(reviews.c.id).limit(1)).first() is not None:
        raise RuntimeError(
            "Cannot downgrade while foreign reviews are recorded; restore the "
            "pre-migration backup instead."
        )
    op.drop_index("ix_foreignreview_player_id", table_name=_REVIEWS)
    op.drop_table(_REVIEWS)
