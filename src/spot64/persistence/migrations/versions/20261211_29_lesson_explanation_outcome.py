"""Retain how each saved lesson's explanation was worded.

Existing lessons have no outcome. Downgrade refuses while any outcome data
would be lost; restore the pre-migration backup instead.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261211_29"
down_revision: str | Sequence[str] | None = "20261209_28"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "persistedlessonopportunity"
_COLUMNS = ("explanation_outcome", "explanation_reason", "explanation_model")


def _columns() -> set[str] | None:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(_TABLE):
        return None
    return {column["name"] for column in inspector.get_columns(_TABLE)}


def upgrade() -> None:
    columns = _columns()
    if columns is None:
        return
    with op.batch_alter_table(_TABLE) as batch:
        for column in _COLUMNS:
            if column not in columns:
                batch.add_column(sa.Column(column, sa.String(), nullable=True))


def downgrade() -> None:
    columns = _columns()
    present = [column for column in _COLUMNS if columns is not None and column in columns]
    if not present:
        return
    lessons = sa.table(_TABLE, *(sa.column(column, sa.String()) for column in present))
    recorded = sa.or_(*(lessons.c[column].is_not(None) for column in present))
    if op.get_bind().execute(sa.select(1).select_from(lessons).where(recorded).limit(1)).first():
        raise RuntimeError(
            "Cannot downgrade while saved lessons have recorded explanation outcomes; "
            "restore the pre-migration backup instead of dropping them."
        )
    with op.batch_alter_table(_TABLE) as batch:
        for column in present:
            batch.drop_column(column)
