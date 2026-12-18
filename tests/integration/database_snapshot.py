"""Every row of every table, to prove that a refused request changed nothing."""

from __future__ import annotations

import json

from sqlmodel import Session, SQLModel


def snapshot(session: Session) -> dict[str, list[str]]:
    session.expire_all()
    return {
        str(table): sorted(
            json.dumps(dict(row), sort_keys=True, default=str)
            for row in session.connection().execute(table.select()).mappings()
        )
        for table in SQLModel.metadata.sorted_tables
    }
