"""Recency weighting shared by read-only reports of saved results."""

import math
from collections.abc import Iterable
from datetime import datetime

DECAY_DAYS = 90.0
Z_95 = 1.959963984540054


def weighted_proportion(samples: Iterable[tuple[datetime, int, int]]) -> tuple[float, float]:
    """Return the rate and effective exposure over (date, trials, successes)."""
    rows = [row for row in samples if row[1]]
    # Only the ratios of the weights matter. Old results alone must not all vanish.
    newest = max(when for when, _, _ in rows)
    exposure = successes = squared = 0.0
    for when, trials, found in rows:
        weight = math.exp(-(newest - when).total_seconds() / 86_400 / DECAY_DAYS)
        exposure += weight * trials
        successes += weight * found
        squared += weight**2 * trials
    return successes / exposure, exposure**2 / squared


def wilson_bounds(proportion: float, trials: float) -> tuple[float, float]:
    """95% Wilson bounds at an actual or effective number of trials."""
    offset = Z_95**2 / trials
    denominator = 1 + offset
    centre = (proportion + offset / 2) / denominator
    half = Z_95 * math.sqrt((proportion * (1 - proportion) + offset / 4) / trials) / denominator
    return max(0.0, centre - half), min(1.0, centre + half)
