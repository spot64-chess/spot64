"""Positions of the blind transfer test, with the moves each one accepts (#648).

`transfer_probes.json` is written by `benchmarks/transfer_probes/build.py`. The rules
every position keeps, and the engine scores behind its accepted moves, are in
`benchmarks/transfer_probes`; docs/evaluation/transfer-probes.md explains the method.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, TypeAdapter, model_validator

PROBES_PATH = Path(__file__).with_name("transfer_probes.json")

SetNumber = Literal[1, 2, 3]
SafeKind = Literal["fork", "capture", "check", "attacked"]


class ProbePosition(BaseModel):
    """One position. Only ``id`` and ``fen`` may reach a player before the last test."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    id: str
    fen: str
    # A move passes when it is one of these; every other legal move fails.
    accepted_moves: tuple[str, ...]
    # Three sets of equal difficulty: one per test and a spare.
    test_set: SetNumber
    # The puzzle the position comes from, so that a player's own puzzles can be left out.
    puzzle_id: str
    # The kind of mistake measured, and the puzzle's rating. A safe position has neither.
    idea: str | None = None
    rating: int | None = None
    # What looks like a chance or a danger in a safe position, and isn't. For the first
    # three, ``tempting_move`` is the move a real player fell for.
    safe_kind: SafeKind | None = None
    tempting_move: str | None = None

    @model_validator(mode="after")
    def _is_measured_or_safe(self) -> Self:
        measured = self.idea is not None
        if measured != (self.rating is not None) or measured == (self.safe_kind is not None):
            raise ValueError("a position has an idea and a rating, or it is safe and has neither")
        return self


_POSITIONS = TypeAdapter(tuple[ProbePosition, ...])


@cache
def probe_positions() -> tuple[ProbePosition, ...]:
    return _POSITIONS.validate_json(PROBES_PATH.read_bytes())


@cache
def probe_item_ids() -> frozenset[str]:
    """The puzzles the positions come from, by content item ID; no puzzle mode offers them."""
    return frozenset(f"lichess:{position.puzzle_id}" for position in probe_positions())
