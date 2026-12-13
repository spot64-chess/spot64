"""Saved lessons may record a request too large for its model.

Such a lesson has the outcome ``not_attempted`` with a model and the reason
``request_too_large``, which earlier versions cannot read. The schema does not
change; downgrade refuses while any such lesson exists. Restore the
pre-migration backup instead.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261214_31"
down_revision: str | Sequence[str] | None = "20261212_30"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "persistedlessonopportunity"
_REASON = "explanation_reason"


def upgrade() -> None:
    pass


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(_TABLE) or _REASON not in {
        column["name"] for column in inspector.get_columns(_TABLE)
    }:
        return
    lessons = sa.table(_TABLE, sa.column(_REASON, sa.String()))
    too_large = lessons.c[_REASON] == "request_too_large"
    if op.get_bind().execute(sa.select(1).select_from(lessons).where(too_large).limit(1)).first():
        raise RuntimeError(
            "Cannot downgrade while saved lessons record a request too large for its model; "
            "restore the pre-migration backup instead."
        )
