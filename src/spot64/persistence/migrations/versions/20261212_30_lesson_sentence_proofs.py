"""Keep checked model sentence attribution beside the saved lesson."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261212_30"
down_revision: str | Sequence[str] | None = "20261211_29"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "persistedlessonopportunity"
_COLUMN = "explanation_sentence_proofs"


def _columns() -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(_TABLE):
        return set()
    return {column["name"] for column in inspector.get_columns(_TABLE)}


def upgrade() -> None:
    columns = _columns()
    if columns and _COLUMN not in columns:
        op.add_column(_TABLE, sa.Column(_COLUMN, sa.JSON(), nullable=True))


def downgrade() -> None:
    if _COLUMN in _columns():
        with op.batch_alter_table(_TABLE) as batch:
            batch.drop_column(_COLUMN)
