"""Record repeat answers that did not count towards skills.

Every attempt saved before this revision counted, so the table starts empty. Downgrade
refuses while it holds a row, because the older version would replay that answer into
the profile.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261202_27"
down_revision: str | Sequence[str] | None = "20261127_26"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "uncountedcontentattempt"
_INDEX = "ix_uncountedcontentattempt_player_id"


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    # A partial legacy schema stamped past the baseline may lack attempts entirely.
    if "contentattempt" not in tables:
        return
    if _TABLE not in tables:
        op.create_table(
            _TABLE,
            sa.Column(
                "attempt_id", sa.String(), sa.ForeignKey("contentattempt.id"), primary_key=True
            ),
            sa.Column("player_id", sa.String(), nullable=False),
        )
    op.create_index(_INDEX, _TABLE, ["player_id"], if_not_exists=True)


def downgrade() -> None:
    connection = op.get_bind()
    if _TABLE not in sa.inspect(connection).get_table_names():
        return
    uncounted = sa.table(_TABLE, sa.column("attempt_id", sa.String()))
    if connection.execute(sa.select(uncounted.c.attempt_id).limit(1)).first() is not None:
        raise RuntimeError(
            "Cannot downgrade while repeat answers that did not count are retained; "
            "restore the pre-migration backup instead of counting them."
        )
    op.drop_index(_INDEX, table_name=_TABLE, if_exists=True)
    op.drop_table(_TABLE)
