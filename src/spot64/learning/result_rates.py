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


def difference_bounds(first: tuple[int, int], second: tuple[int, int]) -> tuple[float, float]:
    """95% bounds of how much the second rate differs from the first, each as (successes, trials).

    Newcombe's method: it combines the Wilson bounds of the two independent rates.
    """
    before, after = first[0] / first[1], second[0] / second[1]
    before_low, before_high = wilson_bounds(before, first[1])
    after_low, after_high = wilson_bounds(after, second[1])
    return (
        after - before - math.hypot(after - after_low, before_high - before),
        after - before + math.hypot(after_high - after, before - before_low),
    )
