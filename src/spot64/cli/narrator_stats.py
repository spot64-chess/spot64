"""``spot64-cli narrator stats``: how often each model's lesson wording passed the checks.

The counts come from the saved lessons in the Spot64 database, per player and
model, as Settings shows them. A SQLite database is opened read-only, so its
saved data is unchanged; SQLite may leave its ``-wal`` and ``-shm`` side files
beside it. The command makes no network call of its own.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import Engine, create_engine, make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from spot64.api.explanation_settings import acceptance_read
from spot64.explanations.acceptance import (
    MINIMUM_TRIED_FOR_RATE,
    ModelAcceptance,
    lesson_acceptance,
)
from spot64.persistence.database import database_url_from_environment


def add_stats_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    stats = commands.add_parser(
        "stats",
        help="Show, per player and model, how often model wording of saved lessons passed "
        "Spot64's checks. Reads the database set by SPOT64_DATABASE_URL.",
    )
    stats.add_argument("--player", default=None, help="Show only this player ID.")
    stats.add_argument("--json", action="store_true", help="Print JSON.")


def read_only_engine(database_url: str) -> Engine:
    """Open SQLite read-only; another database is only ever queried."""
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        return create_engine(url)
    if not url.database or url.database == ":memory:":
        raise ValueError("SPOT64_DATABASE_URL names no SQLite database file")
    path = Path(url.database).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"No Spot64 database at {path}")
    uri = f"{path.as_uri()}?mode=ro"
    return create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True))


def stats_command(
    args: argparse.Namespace,
    database_url: str | None = None,
    out: Callable[[str], None] = print,
) -> int:
    try:
        engine = read_only_engine(database_url or database_url_from_environment())
        try:
            with Session(engine) as session:
                players = lesson_acceptance(session, args.player)
        finally:
            engine.dispose()
    except (OSError, ValueError, SQLAlchemyError) as error:
        print(f"error: could not read saved lesson outcomes: {error}", file=sys.stderr)
        return 1
    if args.json:
        out(
            json.dumps(
                {
                    "minimum_tried": MINIMUM_TRIED_FOR_RATE,
                    "players": {
                        player: [acceptance_read(entry).model_dump(mode="json") for entry in models]
                        for player, models in players.items()
                    },
                },
                sort_keys=True,
            )
        )
        return 0
    if not players:
        out("No saved lesson explanations where a model was tried.")
        return 0
    for player, models in players.items():
        out(f"Player {player}")
        for entry in models:
            out(f"  {_summary(entry)}")
            if entry.fallbacks:
                out(f"    built-in wording: {_fallbacks(entry)}")
            if entry.too_large:
                out(f"    not sent, over the prompt budget: {entry.too_large}")
    return 0


def _percent(value: float) -> str:
    return f"{round(value * 100)}%"


def _summary(entry: ModelAcceptance) -> str:
    noun = "explanation" if entry.tried == 1 else "explanations"
    counts = f"{entry.model}: worded {entry.passed} of {entry.tried} lesson {noun} it tried"
    rate = entry.rate
    if rate is None:
        return f"{counts}; too few to estimate a rate (needs {MINIMUM_TRIED_FOR_RATE})"
    interval = f"95% between {_percent(rate.low)} and {_percent(rate.high)}"
    return f"{counts} ({_percent(rate.rate)}, {interval})"


def _fallbacks(entry: ModelAcceptance) -> str:
    parts = []
    for kind, count in sorted(entry.fallbacks.items()):
        if kind == "rejected":
            reasons = ", ".join(f"{reason} {n}" for reason, n in sorted(entry.rejections.items()))
            parts.append(f"rejected {count} ({reasons})")
        else:
            parts.append(f"{kind} {count}")
    return ", ".join(parts)
