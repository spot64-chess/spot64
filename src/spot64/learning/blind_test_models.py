"""A player's blind transfer tests, and the positions each one showed (#648).

These rows are measurements: they export in the player archive, and deleting the
player's data or resetting learning progress removes them. They never update a
rating, a streak, a review schedule or a skill estimate. Each position keeps the
board, the idea and the verdict as they were when it was answered, so a later change
to the shipped positions or to the player's games does not change a finished test.
docs/evaluation/transfer-probes.md explains the test.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from sqlalchemy import JSON, CheckConstraint, Column, Index, UniqueConstraint, text
from sqlmodel import Field, SQLModel

# first: before the first lesson on an idea; second: at least 21 days after the last one.
BlindTestKind = Literal["first", "second"]
BLIND_TEST_KINDS: tuple[BlindTestKind, ...] = ("first", "second")
# A test uses one of the three sets of 80 positions, in up to five parts.
TEST_SETS = 3
TEST_PARTS = 5
TEST_POSITIONS = 80


def _now() -> datetime:
    return datetime.now(UTC)


class BlindTest(SQLModel, table=True):
    """One test. Its times say where it stands:

    - not opened, not closed: waiting, while the ideas in ``rest_ideas`` rest;
    - opened, not closed: under way;
    - opened and closed: finished, or stopped after a part;
    - closed without being opened: the player declined it.
    """

    __table_args__ = (
        CheckConstraint("kind IN ('first', 'second')", name="ck_blindtest_kind"),
        CheckConstraint(
            "(test_set IS NULL) = (opened_at IS NULL)"
            " AND (test_set IS NULL OR test_set BETWEEN 1 AND 3)",
            name="ck_blindtest_set",
        ),
        CheckConstraint("kind = 'second' OR rest_until IS NULL", name="ck_blindtest_rest"),
        # A test resumes; the player never has two at once.
        Index(
            "uq_blindtest_unclosed_player",
            "player_id",
            unique=True,
            sqlite_where=text("closed_at IS NULL"),
            postgresql_where=text("closed_at IS NULL"),
        ),
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)
    player_id: str = Field(foreign_key="player.id", index=True)
    kind: str
    created_at: datetime = Field(default_factory=_now)
    # Ideas whose lessons pause until `rest_until`, as the player agreed before a second test.
    rest_ideas: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    rest_until: datetime | None = None
    # The set of positions, chosen when the test opens.
    test_set: int | None = None
    opened_at: datetime | None = None
    closed_at: datetime | None = None


class BlindTestPosition(SQLModel, table=True):
    __table_args__ = (
        UniqueConstraint("test_id", "number", name="uq_blindtestposition_test_number"),
        # A player meets a position once, whatever the test.
        UniqueConstraint("player_id", "position_id", name="uq_blindtestposition_player_position"),
        CheckConstraint("number >= 0 AND part BETWEEN 1 AND 5", name="ck_blindtestposition_order"),
        CheckConstraint(
            "(answered_at IS NULL) = (move IS NULL) AND (move IS NULL) = (passed IS NULL)",
            name="ck_blindtestposition_answer",
        ),
        CheckConstraint(
            "answered_at IS NULL OR served_at IS NOT NULL", name="ck_blindtestposition_served"
        ),
        CheckConstraint(
            "last_trained_at IS NULL OR (idea IS NOT NULL AND answered_at IS NOT NULL)",
            name="ck_blindtestposition_trained",
        ),
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True)
    test_id: str = Field(foreign_key="blindtest.id", index=True)
    player_id: str = Field(foreign_key="player.id", index=True)
    # The part the position was shown in, from 1, and its place in the whole test, from 0.
    part: int
    number: int
    # The position in content/transfer_probes.json, and its board as it was shown.
    position_id: str
    fen: str
    # The kind of mistake measured; null for a safe position.
    idea: str | None = None
    # Shown to the player; a shown position is seen, answered or not.
    served_at: datetime | None = None
    answered_at: datetime | None = None
    move: str | None = None
    passed: bool | None = None
    # When the player had last trained the idea at the time of the answer; null in an
    # answered position means never.
    last_trained_at: datetime | None = None
