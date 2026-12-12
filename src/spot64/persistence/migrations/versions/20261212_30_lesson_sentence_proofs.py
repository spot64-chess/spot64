"""Keep checked model sentence attribution beside the saved lesson.

Existing lessons have no record, so their model-worded sentences read as
evidence unavailable. Downgrade refuses while any record would be lost; restore
the pre-migration backup instead.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261212_30"
down_revision: str | Sequence[str] | None = "20261211_29"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "persistedlessonopportunity"
_COLUMN = "explanation_sentence_proofs"


def _columns() -> set[str] | None:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(_TABLE):
        return None
    return {column["name"] for column in inspector.get_columns(_TABLE)}


def upgrade() -> None:
    columns = _columns()
    if columns is None or _COLUMN in columns:
        return
    with op.batch_alter_table(_TABLE) as batch:
        batch.add_column(sa.Column(_COLUMN, sa.JSON(none_as_null=True), nullable=True))


def downgrade() -> None:
    columns = _columns()
    if columns is None or _COLUMN not in columns:
        return
    lessons = sa.table(_TABLE, sa.column(_COLUMN, sa.JSON()))
    proofs = lessons.c[_COLUMN]
    recorded = (
        sa.select(1)
        .select_from(lessons)
        .where(proofs.is_not(None), sa.cast(proofs, sa.String) != "null")
        .limit(1)
    )
    if op.get_bind().execute(recorded).first():
        raise RuntimeError(
            "Cannot downgrade while saved lessons have recorded sentence proofs; "
            "restore the pre-migration backup instead of dropping them."
        )
    with op.batch_alter_table(_TABLE) as batch:
        batch.drop_column(_COLUMN)
