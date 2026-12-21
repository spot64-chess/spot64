"""Remove ``foreignreview``, the table of foreign reviews.

Spot64 no longer keeps foreign reviews. Any rows Previews 0.3.12 and 0.3.13 stored are
deleted with the table; they never moved a schedule, a competency or a statistic.

Downgrade recreates the table empty, as migration 34 creates it.
"""

import importlib.util
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

import sqlalchemy as sa
from alembic import op

revision: str = "20261221_35"
down_revision: str | Sequence[str] | None = "20261219_34"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REVIEWS = "foreignreview"


def _migration_34() -> ModuleType:
    path = Path(__file__).with_name("20261219_34_foreign_reviews.py")
    spec = importlib.util.spec_from_file_location("_spot64_migration_34", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {path.name}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def upgrade() -> None:
    if _REVIEWS not in sa.inspect(op.get_bind()).get_table_names():
        return
    op.drop_index("ix_foreignreview_player_id", table_name=_REVIEWS)
    op.drop_table(_REVIEWS)


def downgrade() -> None:
    _migration_34().upgrade()
