"""Robust baseline profile: median / MAD with sigma-clipping.

A plain mean/std baseline is dragged up by the very leak we want to
detect. The median is not, and one round of sigma-clipping (drop days
far above the median, recompute) keeps a sustained leak from inflating
the "normal" level or its spread.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass

from flowguard.data import Reading


def median(values: list[float]) -> float:
    return statistics.median(values)


def percentile(values: list[float], pct: float) -> float:
    """Linear-interpolation percentile, pct in [0, 100]."""
    if not values:
        raise ValueError("percentile of empty list")
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    frac = rank - low
    return ordered[low] * (1 - frac) + ordered[high] * frac


def mad_sigma(values: list[float], centre: float | None = None) -> float:
    """Median absolute deviation, scaled to a std-dev equivalent."""
    if not values:
        raise ValueError("mad_sigma of empty list")
    centre = median(values) if centre is None else centre
    return 1.4826 * median([abs(v - centre) for v in values])


@dataclass(frozen=True)
class BaselineProfile:
    median_litres: float        # robust normal level, all days
    sigma_litres: float         # robust spread (floored, see below)
    weekday_median: float
    weekend_median: float
    floor_litres: float         # 10th percentile: the quiet-day floor
    clipped_days: int           # days excluded as far-above-normal
    days_used: int

    @property
    def weekend_factor(self) -> float:
        if self.weekday_median <= 0:
            return 1.0
        return self.weekend_median / self.weekday_median

    def expected(self, is_weekend: bool) -> float:
        return self.weekend_median if is_weekend else self.weekday_median


def baseline_profile(readings: list[Reading]) -> BaselineProfile:
    if len(readings) < 7:
        raise ValueError("need at least 7 readings for a baseline profile")
    values = [r.litres for r in readings]
    centre = median(values)
    sigma = max(mad_sigma(values, centre), 0.05 * centre, 1.0)
    kept = [r for r in readings if r.litres <= centre + 2.5 * sigma]
    if len(kept) < 7:  # pathological series; fall back to everything
        kept = list(readings)
    kept_values = [r.litres for r in kept]
    centre = median(kept_values)
    # Floor sigma so a very steady household does not flag trivial wobbles.
    sigma = max(mad_sigma(kept_values, centre), 0.08 * centre, 10.0)
    weekday = [r.litres for r in kept if r.day.weekday() < 5]
    weekend = [r.litres for r in kept if r.day.weekday() >= 5]
    return BaselineProfile(
        median_litres=centre,
        sigma_litres=sigma,
        weekday_median=median(weekday) if weekday else centre,
        weekend_median=median(weekend) if weekend else centre,
        floor_litres=percentile(kept_values, 10),
        clipped_days=len(readings) - len(kept),
        days_used=len(kept),
    )


def rolling_median(values: list[float], window: int) -> list[float]:
    if window < 1:
        raise ValueError("window must be >= 1")
    return [
        median(values[max(0, i - window + 1): i + 1])
        for i in range(len(values))
    ]


def weighted_moving_average(values: list[float], window: int = 14) -> float:
    """Linearly-weighted average of the last ``window`` values."""
    tail = values[-window:]
    if not tail:
        raise ValueError("weighted_moving_average of empty list")
    weights = list(range(1, len(tail) + 1))
    return sum(v * w for v, w in zip(tail, weights)) / sum(weights)
