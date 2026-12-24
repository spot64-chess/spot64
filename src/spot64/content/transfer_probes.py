"""Positions of the blind transfer test, with the moves each one accepts (#648).

`transfer_probes.json` is written by `benchmarks/transfer_probes/build.py`. The rules
every position keeps, and the engine scores behind its accepted moves, are in
`benchmarks/transfer_probes`; docs/evaluation/transfer-probes.md explains the method.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, TypeAdapter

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


_POSITIONS = TypeAdapter(tuple[ProbePosition, ...])


@cache
def probe_positions() -> tuple[ProbePosition, ...]:
    return _POSITIONS.validate_json(PROBES_PATH.read_bytes())
