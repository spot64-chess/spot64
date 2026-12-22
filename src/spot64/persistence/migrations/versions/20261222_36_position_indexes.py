"""Index engine analyses and evidence by position.

Exports, game deletion and data deletion look these rows up by position, up to 500
positions at a time. Without an index each of those lookups reads the whole table. No row
changes.

Downgrade drops the two indexes.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261222_36"
down_revision: str | Sequence[str] | None = "20261221_35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEXES = {
    "engineanalysis": "ix_engineanalysis_position_id",
    "evidence": "ix_evidence_position_id",
}


def _missing_and_present() -> tuple[list[str], list[str]]:
    """The tables without and with their index.

    A database from before the migrations can lack either table (see the baseline). SQLite
    keeps an index that an interrupted run already created or dropped, so a retry does only
    what is left.
    """
    inspector = sa.inspect(op.get_bind())
    present: list[str] = []
    missing: list[str] = []
    for table in _INDEXES.keys() & set(inspector.get_table_names()):
        names = {index["name"] for index in inspector.get_indexes(table)}
        (present if _INDEXES[table] in names else missing).append(table)
    return missing, present


def upgrade() -> None:
    missing, _ = _missing_and_present()
    for table in missing:
        op.create_index(_INDEXES[table], table, ["position_id"])


def downgrade() -> None:
    _, present = _missing_and_present()
    for table in present:
        op.drop_index(_INDEXES[table], table_name=table)
