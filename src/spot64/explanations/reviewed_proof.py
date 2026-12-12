"""Positions in a reviewed line that support the detector's own wording."""

from dataclasses import dataclass


@dataclass(frozen=True)
class IdeaMatch:
    observation_ply: int
    ply: int
    observation: str | tuple[str, ...]
    consequence: str
    # A recapture can confirm a separate sentence one ply after the consequence.
    recapture: str | None = None
