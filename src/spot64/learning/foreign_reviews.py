"""Reviews recorded by another app, kept apart from the reviews Spot64 observed.

A review log from a widely used flashcard app can be brought into Spot64:
``convert_review_log`` maps its rows (``docs/training-record.md`` maps each field) and
the training record import stores them. Each of its rows becomes one
``ForeignReview``: the source's own values are kept as written, under their source
meaning, and every Spot64 review field the source cannot supply is ``null``, not
recorded. A foreign review is never a ``ScheduleReviewObservation``: it moves no
schedule, no competency and no statistic.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal, Self
from uuid import UUID, uuid5

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator
from pydantic import Field as PydanticField
from sqlalchemy import Boolean, CheckConstraint, Column, Integer, String, UniqueConstraint
from sqlmodel import Field, SQLModel

# The kinds of row the source writes: answers while learning, in review or while
# relearning, an early review in a filtered deck, and two schedule changes with no
# answer (a manual change and a rescheduling).
ForeignReviewType = Literal["learning", "review", "relearning", "filtered", "manual", "rescheduled"]
FOREIGN_REVIEW_TYPES: tuple[ForeignReviewType, ...] = (
    "learning",
    "review",
    "relearning",
    "filtered",
    "manual",
    "rescheduled",
)

# Fixed forever: a foreign review's ID is derived from its source identity, so
# converting the same log twice gives the same records.
FOREIGN_REVIEW_NAMESPACE = UUID("6f0a4f63-2a5e-4c0e-9a8e-5d1b0f3c7e21")
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def foreign_review_id(player_id: str, source_card_id: int, source_review_id: int) -> UUID:
    """The ID of one source review for one player."""
    return uuid5(FOREIGN_REVIEW_NAMESPACE, f"{player_id}\0{source_card_id}\0{source_review_id}")


def foreign_review_time(source_review_id: int) -> datetime:
    """The review time the source wrote as its review ID, in milliseconds since 1970 UTC."""
    return _EPOCH + timedelta(milliseconds=source_review_id)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class ForeignReview(SQLModel, table=True):
    """One row of another app's review log, for one player."""

    __table_args__ = (
        UniqueConstraint(
            "player_id", "source_card_id", "source_review_id", name="uq_foreign_review_source"
        ),
        CheckConstraint(
            "source_review_type IN ("
            + ", ".join(f"'{kind}'" for kind in FOREIGN_REVIEW_TYPES)
            + ")",
            name="ck_foreignreview_type",
        ),
        CheckConstraint(
            "source_grade IS NULL OR (source_grade >= 1 AND source_grade <= 4)",
            name="ck_foreignreview_grade",
        ),
        CheckConstraint(
            "item_id IS NULL AND success IS NULL AND hints_used IS NULL "
            "AND elapsed_ms IS NULL AND rating IS NULL",
            name="ck_foreignreview_not_recorded",
        ),
    )

    id: UUID = Field(primary_key=True)
    player_id: str = Field(foreign_key="player.id", index=True)
    # The source's identity of the card and of the review; opaque here.
    source_card_id: int = Field(ge=1)
    source_review_id: int = Field(ge=1)
    reviewed_at: datetime
    source_review_type: ForeignReviewType = Field(sa_column=Column(String, nullable=False))
    # The button pressed, 1 to 4; null when the row records no answer.
    source_grade: int | None = Field(ge=1, le=4)
    # As written: days when positive, seconds when negative.
    source_interval: int
    source_previous_interval: int
    # As written and not interpreted: an ease or an encoded difficulty, depending on
    # the scheduler the source used for that card.
    source_factor: int = Field(ge=0)
    # As written: capped by a source setting, so it is not a solve time.
    source_answer_ms: int = Field(ge=0)
    # Spot64 review fields the source cannot supply: always null, not recorded.
    item_id: None = Field(default=None, sa_column=Column(String, nullable=True))
    success: None = Field(default=None, sa_column=Column(Boolean, nullable=True))
    hints_used: None = Field(default=None, sa_column=Column(Integer, nullable=True))
    elapsed_ms: None = Field(default=None, sa_column=Column(Integer, nullable=True))
    rating: None = Field(default=None, sa_column=Column(Integer, nullable=True))

    @model_validator(mode="after")
    def validate_source_identity(self) -> Self:
        if self.id != foreign_review_id(self.player_id, self.source_card_id, self.source_review_id):
            raise ValueError("Foreign review ID does not match its source identity")
        if _utc(self.reviewed_at) != foreign_review_time(self.source_review_id):
            raise ValueError("Foreign review time does not match its source review ID")
        return self


# The source and the database hold whole numbers in 64 bits.
_INT64_MIN = -(2**63)
_INT64_MAX = 2**63 - 1
_LATEST_REVIEW_MS = (datetime(9999, 12, 31, 23, 59, 59, 999000, tzinfo=UTC) - _EPOCH) // timedelta(
    milliseconds=1
)
# The source writes its review type as a number.
_REVIEW_TYPES: dict[int, ForeignReviewType] = dict(enumerate(FOREIGN_REVIEW_TYPES))


class ReviewLogRow(BaseModel):
    """One row of the source's review log, its nine whole-number fields, as written."""

    model_config = ConfigDict(extra="forbid", strict=True, populate_by_name=False)

    # The review time in milliseconds since 1970, which is also the review's identity;
    # at most the last millisecond of the year 9999, the latest time Spot64 holds.
    id: int = PydanticField(ge=1, le=_LATEST_REVIEW_MS)
    # The card's identity in the source.
    cid: int = PydanticField(ge=1, le=_INT64_MAX)
    # The source's sync counter: meaningless outside the source, and dropped.
    usn: int = PydanticField(ge=_INT64_MIN, le=_INT64_MAX)
    # The button pressed: 1 to 4, or 0 when the row records no answer.
    ease: int = PydanticField(ge=0, le=4)
    # The new and the previous interval: days when positive, seconds when negative.
    ivl: int = PydanticField(ge=_INT64_MIN, le=_INT64_MAX)
    last_ivl: int = PydanticField(alias="lastIvl", ge=_INT64_MIN, le=_INT64_MAX)
    # An ease or an encoded difficulty, depending on the source's scheduler.
    factor: int = PydanticField(ge=0, le=_INT64_MAX)
    # The answer time in milliseconds, capped by a source setting.
    time: int = PydanticField(ge=0, le=_INT64_MAX)
    # 0 learning, 1 review, 2 relearning, 3 filtered, 4 manual, 5 rescheduled.
    type: int = PydanticField(ge=0, le=5)


class ReviewLogRefused(ValueError):
    """A review log row this version of Spot64 does not map, with the reason."""


def convert_review_log(player_id: str, rows: object) -> list[ForeignReview]:
    """Map the source's review log rows to foreign reviews, inventing nothing.

    Each source value is kept as written under its source meaning; every Spot64 review
    field the source cannot supply stays null. A row with an unknown, missing or
    wrongly typed field, or a value outside the source's own range, refuses the log.
    """
    if not isinstance(rows, list):
        raise ReviewLogRefused("review_log must be a list of rows")
    reviews: list[ForeignReview] = []
    seen: set[tuple[int, int]] = set()
    for index, data in enumerate(rows):
        if not isinstance(data, dict):
            raise ReviewLogRefused(f"row {index}: not an object")
        try:
            row = ReviewLogRow.model_validate(data)
        except ValidationError as error:
            location = error.errors()[0]["loc"]
            field = location[0] if location else "row"
            raise ReviewLogRefused(f"row {index}: malformed field {field}") from error
        if (row.cid, row.id) in seen:
            raise ReviewLogRefused(f"row {index}: the same review appears twice")
        seen.add((row.cid, row.id))
        reviews.append(
            ForeignReview(
                id=foreign_review_id(player_id, row.cid, row.id),
                player_id=player_id,
                source_card_id=row.cid,
                source_review_id=row.id,
                reviewed_at=foreign_review_time(row.id),
                source_review_type=_REVIEW_TYPES[row.type],
                source_grade=row.ease or None,
                source_interval=row.ivl,
                source_previous_interval=row.last_ivl,
                source_factor=row.factor,
                source_answer_ms=row.time,
            )
        )
    return sorted(reviews, key=lambda review: (review.source_review_id, review.source_card_id))
