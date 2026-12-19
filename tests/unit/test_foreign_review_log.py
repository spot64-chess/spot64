"""A flashcard review log maps to foreign reviews field by field, inventing nothing."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from spot64.learning.foreign_reviews import (
    ReviewLogRefused,
    convert_review_log,
    foreign_review_id,
)

LOG = Path(__file__).resolve().parents[1] / "fixtures" / "flashcard_review_log" / "review-log.json"
ROWS: list[dict[str, Any]] = json.loads(LOG.read_text(encoding="utf-8"))["review_log"]


def test_every_source_value_is_kept_as_written_and_nothing_spot64_is_invented() -> None:
    reviews = convert_review_log("player", ROWS)

    assert len(reviews) == len(ROWS)
    for row, review in zip(ROWS, reviews, strict=True):
        assert review.id == foreign_review_id("player", row["cid"], row["id"])
        assert review.source_card_id == row["cid"]
        assert review.source_review_id == row["id"]
        assert review.reviewed_at == datetime.fromtimestamp(row["id"] / 1000, UTC)
        assert review.source_grade == (row["ease"] or None)
        assert review.source_interval == row["ivl"]
        assert review.source_previous_interval == row["lastIvl"]
        assert review.source_factor == row["factor"]
        assert review.source_answer_ms == row["time"]
        assert (review.item_id, review.success, review.hints_used) == (None, None, None)
        assert (review.elapsed_ms, review.rating) == (None, None)
    assert [review.source_review_type for review in reviews] == [
        "learning",
        "learning",
        "review",
        "review",
        "relearning",
        "filtered",
        "manual",
        "rescheduled",
    ]


def test_converting_the_same_log_twice_gives_the_same_reviews() -> None:
    first = [review.model_dump() for review in convert_review_log("player", ROWS)]
    again = [review.model_dump() for review in convert_review_log("player", list(reversed(ROWS)))]
    assert first == again


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"type": 6}, "row 0: malformed field type"),
        ({"ease": 5}, "row 0: malformed field ease"),
        ({"time": "8400"}, "row 0: malformed field time"),
        ({"factor": 2.5}, "row 0: malformed field factor"),
        ({"id": 0}, "row 0: malformed field id"),
        ({"id": 10**16}, "row 0: malformed field id"),
        ({"cid": 2**63}, "row 0: malformed field cid"),
        ({"ivl": 2**70}, "row 0: malformed field ivl"),
        ({"lastIvl": -(2**63) - 1}, "row 0: malformed field lastIvl"),
        ({"usn": 2**63}, "row 0: malformed field usn"),
        ({"due": 3}, "row 0: malformed field due"),
    ],
)
def test_a_row_outside_the_source_layout_refuses_the_log(
    change: dict[str, Any], reason: str
) -> None:
    rows = [dict(ROWS[0], **change), *ROWS[1:]]
    with pytest.raises(ReviewLogRefused, match=reason):
        convert_review_log("player", rows)


def test_a_missing_field_refuses_the_log() -> None:
    row = dict(ROWS[0])
    del row["lastIvl"]
    with pytest.raises(ReviewLogRefused, match="row 0: malformed field lastIvl"):
        convert_review_log("player", [row])


def test_the_same_review_twice_refuses_the_log() -> None:
    with pytest.raises(ReviewLogRefused, match="row 1: the same review appears twice"):
        convert_review_log("player", [ROWS[0], ROWS[0]])
