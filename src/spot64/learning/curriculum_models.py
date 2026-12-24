"""The units of a course a player opened, their checkpoint attempts and the positions shown.

These rows are the player's own progress: they export in the player archive, and
deleting the player's data or resetting learning progress removes them. They are
not skill evidence: nothing here updates a skill estimate. The unit, page and pack
IDs refer into the pack file, which stays installation-local, so progress
survives a revised file that keeps its IDs. Each position keeps its page's
concept IDs and normalised position as they were when it was shown.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from sqlalchemy import JSON, CheckConstraint, Column, Index, UniqueConstraint, text
from sqlmodel import Field, SQLModel

AttemptState = Literal["open", "passed", "failed", "interrupted"]
# accepted: one of the position's checked answers; sound: the engine rated the move
# as good when it was answered; not_accepted: neither.
Verdict = Literal["accepted", "sound", "not_accepted"]
ATTEMPT_STATES: tuple[AttemptState, ...] = ("open", "passed", "failed", "interrupted")
VERDICTS: tuple[Verdict, ...] = ("accepted", "sound", "not_accepted")


def _now() -> datetime:
    return datetime.now(UTC)


class UnitOpening(SQLModel, table=True):
    """When the player first and last opened a unit, which names its idea and teaches it."""

    __table_args__ = (
        UniqueConstraint("player_id", "pack_id", "unit_id", name="uq_unitopening_unit"),
        CheckConstraint("last_opened_at >= first_opened_at", name="ck_unitopening_order"),
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)
    player_id: str = Field(foreign_key="player.id", index=True)
    pack_id: str
    unit_id: str
    first_opened_at: datetime
    last_opened_at: datetime


class CheckpointAttempt(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint(
            "state IN ('open', 'passed', 'failed', 'interrupted')",
            name="ck_checkpointattempt_state",
        ),
        CheckConstraint(
            "review >= 0 AND review < positions AND pass_mark >= 1 AND pass_mark <= positions",
            name="ck_checkpointattempt_numbers",
        ),
        CheckConstraint(
            "(state = 'open') = (finished_at IS NULL)", name="ck_checkpointattempt_finished"
        ),
        CheckConstraint(
            "(state = 'failed') = (retry_from IS NOT NULL)", name="ck_checkpointattempt_retry"
        ),
        # One open attempt per unit: a test resumes, it never starts over.
        Index(
            "uq_checkpointattempt_open_unit",
            "player_id",
            "pack_id",
            "unit_id",
            unique=True,
            sqlite_where=text("state = 'open'"),
            postgresql_where=text("state = 'open'"),
        ),
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)
    player_id: str = Field(foreign_key="player.id", index=True)
    # The pack's own ID, version and file SHA-256 when the attempt started.
    pack_id: str
    pack_version: str
    pack_sha256: str
    unit_id: str
    state: str = Field(default="open")
    # The unit's checkpoint numbers when the attempt started.
    positions: int
    review: int
    pass_mark: int
    started_at: datetime = Field(default_factory=_now)
    finished_at: datetime | None = None
    # A failed attempt: when the next attempt may start.
    retry_from: datetime | None = None


class CheckpointPosition(SQLModel, table=True):
    __table_args__ = (
        UniqueConstraint("attempt_id", "position", name="uq_checkpointposition_attempt_position"),
        CheckConstraint(
            "verdict IS NULL OR verdict IN ('accepted', 'sound', 'not_accepted')",
            name="ck_checkpointposition_verdict",
        ),
        CheckConstraint(
            "(answered_at IS NULL) = (move IS NULL) AND (move IS NULL) = (verdict IS NULL)",
            name="ck_checkpointposition_answer",
        ),
        CheckConstraint(
            "answered_at IS NULL OR served_at IS NOT NULL", name="ck_checkpointposition_served"
        ),
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)
    attempt_id: str = Field(foreign_key="checkpointattempt.id", index=True)
    player_id: str = Field(foreign_key="player.id", index=True)
    # The position's place in its attempt, from 0.
    position: int
    page_id: str
    review: bool
    # The position as a player sees it (schema.position_key) and the concepts it tests.
    position_key: str
    concepts: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    # Shown to the player; a shown position is seen, answered or not.
    served_at: datetime | None = None
    answered_at: datetime | None = None
    move: str | None = None
    verdict: str | None = None
