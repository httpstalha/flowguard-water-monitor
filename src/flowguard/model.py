"""Detection model: anomaly scoring, leak rules, forecast, tariff.

Three complementary leak signals, all against the robust baseline:

1. **Sustained shift** — the last 7 days' median sits well above the
   normal level and most of those days are individually elevated.
   Catches a leak that started recently and is still running.
2. **Rising floor** — even the quietest recent days (10th percentile
   of the last 14) are far above the normal quiet-day floor. With
   daily readings this is the proxy for continuous minimum flow: a
   running toilet or faulty tank float valve never lets a day be
   truly quiet.
3. **Spike** — a single day at 2x+ normal. Not called a leak by
   itself (guests, tank cleaning, a filled tanker all spike), but
   reported so the household can explain or investigate it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from flowguard.config import Settings, TariffSlab
from flowguard.data import Reading
from flowguard.features import (
    BaselineProfile,
    median,
    percentile,
    rolling_median,
    weighted_moving_average,
)


@dataclass(frozen=True)
class DayAnomaly:
    day: date
    litres: float
    expected_litres: float
    ratio: float          # litres / expected
    robust_z: float
    is_anomaly: bool
    is_spike: bool


def score_days(
    readings: list[Reading], profile: BaselineProfile, settings: Settings
) -> list[DayAnomaly]:
    scored: list[DayAnomaly] = []
    for r in readings:
        expected = profile.expected(r.day.weekday() >= 5)
        ratio = r.litres / expected if expected > 0 else 0.0
        z = (r.litres - expected) / profile.sigma_litres
        scored.append(
            DayAnomaly(
                day=r.day,
                litres=r.litres,
                expected_litres=round(expected, 1),
                ratio=round(ratio, 3),
                robust_z=round(z, 2),
                is_anomaly=z >= settings.anomaly_z
                and ratio >= settings.anomaly_ratio,
                is_spike=ratio >= settings.spike_ratio
                and z >= settings.anomaly_z,
            )
        )
    return scored


@dataclass(frozen=True)
class LeakFinding:
    suspected: bool
    severity: str                    # none | low | medium | high | critical
    sustained_shift: bool
    floor_rise: bool
    recent_spikes: list[date]
    recent_median_litres: float      # median of last 7 days
    recent_floor_litres: float       # 10th pct of last 14 days
    excess_ratio: float              # recent median / baseline median
    estimated_leak_litres_per_day: float
    estimated_start: date | None
    estimated_days_leaking: int
    estimated_wasted_litres: float


def _severity(excess_ratio: float, leak_per_day: float) -> str:
    if leak_per_day <= 0:
        return "none"
    if excess_ratio >= 2.0 or leak_per_day >= 800:
        return "critical"
    if excess_ratio >= 1.6 or leak_per_day >= 400:
        return "high"
    if excess_ratio >= 1.35 or leak_per_day >= 150:
        return "medium"
    return "low"


def detect_leak(
    readings: list[Reading], profile: BaselineProfile, settings: Settings
) -> LeakFinding:
    values = [r.litres for r in readings]
    last7 = values[-7:]
    last14 = values[-14:]
    recent_median = median(last7)
    recent_floor = percentile(last14, 10)
    excess_ratio = (
        recent_median / profile.median_litres if profile.median_litres else 0.0
    )
    elevated_days = sum(
        1 for v in last7 if v >= profile.median_litres * 1.2
    )
    sustained = (
        excess_ratio >= settings.sustained_ratio and elevated_days >= 5
    )
    floor_rise = (
        recent_floor >= profile.floor_litres * settings.floor_ratio
        and recent_floor - profile.floor_litres >= settings.floor_min_litres
        and excess_ratio >= 1.15
    )
    scored = score_days(readings, profile, settings)
    recent_spikes = [a.day for a in scored[-7:] if a.is_spike]
    suspected = sustained or floor_rise

    leak_per_day = 0.0
    start: date | None = None
    days_leaking = 0
    if suspected:
        leak_per_day = max(
            recent_median - profile.median_litres,
            recent_floor - profile.floor_litres,
            0.0,
        )
        # Walk back while the 3-day rolling median stays elevated:
        # that is the estimated start of the sustained elevation.
        roll = rolling_median(values, 3)
        threshold = profile.median_litres * 1.2
        # Walk back through the elevated stretch, tolerating a few
        # noisy dips below the threshold before calling it the start.
        start_idx = len(values) - 1
        quiet_streak = 0
        for idx in range(len(values) - 1, -1, -1):
            if roll[idx] >= threshold:
                start_idx = idx
                quiet_streak = 0
            else:
                quiet_streak += 1
                if quiet_streak >= 5:
                    break
        start = readings[start_idx].day
        days_leaking = (readings[-1].day - start).days + 1
    return LeakFinding(
        suspected=suspected,
        severity=_severity(excess_ratio, leak_per_day) if suspected else "none",
        sustained_shift=sustained,
        floor_rise=floor_rise,
        recent_spikes=recent_spikes,
        recent_median_litres=round(recent_median, 1),
        recent_floor_litres=round(recent_floor, 1),
        excess_ratio=round(excess_ratio, 3),
        estimated_leak_litres_per_day=round(leak_per_day, 1),
        estimated_start=start,
        estimated_days_leaking=days_leaking,
        estimated_wasted_litres=round(leak_per_day * days_leaking, 1),
    )


@dataclass(frozen=True)
class Forecast:
    horizon_days: int
    daily_litres: list[float]        # per-day forecast, starting tomorrow
    total_litres: float
    basis: str                       # "recent_trend" | "baseline"


def forecast(
    readings: list[Reading],
    profile: BaselineProfile,
    horizon_days: int,
    *,
    basis: str = "recent_trend",
) -> Forecast:
    """Weighted-moving-average level x weekday/weekend factor.

    ``recent_trend`` projects the last 14 days (so an unfixed leak
    stays in the bill forecast); ``baseline`` projects the normal
    profile (what usage should return to once a leak is fixed).
    Spike days are clipped so one tanker-filling day cannot inflate
    the whole forecast.
    """
    if horizon_days < 1:
        raise ValueError("horizon_days must be >= 1")
    if basis not in ("recent_trend", "baseline"):
        raise ValueError(f"unknown forecast basis {basis!r}")
    if basis == "baseline":
        level = profile.weekday_median
    else:
        cap = profile.median_litres * 1.8
        clipped = [min(r.litres, cap) for r in readings]
        level = weighted_moving_average(clipped, window=14)
        # Express the level as a weekday level before applying factors.
        recent_weekend_share = 2 / 7
        level = level / (
            (1 - recent_weekend_share)
            + recent_weekend_share * profile.weekend_factor
        )
    daily: list[float] = []
    last_day = readings[-1].day
    for i in range(1, horizon_days + 1):
        day = last_day + timedelta(days=i)
        factor = profile.weekend_factor if day.weekday() >= 5 else 1.0
        daily.append(round(level * factor, 1))
    return Forecast(
        horizon_days=horizon_days,
        daily_litres=daily,
        total_litres=round(sum(daily), 1),
        basis=basis,
    )


@dataclass(frozen=True)
class BillEstimate:
    monthly_litres: float
    fixed_charge_pkr: float
    slab_charges: list[dict[str, float | None]]
    total_pkr: float
    effective_rate_pkr_per_1000l: float


def estimate_bill(
    monthly_litres: float,
    tariff: tuple[TariffSlab, ...],
    fixed_charge_pkr: float,
) -> BillEstimate:
    if monthly_litres < 0:
        raise ValueError("monthly_litres cannot be negative")
    if not tariff:
        raise ValueError("tariff must have at least one slab")
    charges: list[dict[str, float | None]] = []
    remaining = monthly_litres
    previous_cap = 0.0
    variable_total = 0.0
    for slab in tariff:
        if remaining <= 0:
            break
        if slab.up_to_litres is None:
            in_slab = remaining
        else:
            in_slab = min(remaining, slab.up_to_litres - previous_cap)
            previous_cap = slab.up_to_litres
        if in_slab <= 0:
            continue
        charge = in_slab * slab.rate_pkr_per_litre
        variable_total += charge
        charges.append(
            {
                "up_to_litres": slab.up_to_litres,
                "rate_pkr_per_litre": slab.rate_pkr_per_litre,
                "litres_in_slab": round(in_slab, 1),
                "charge_pkr": round(charge, 2),
            }
        )
        remaining -= in_slab
    total = fixed_charge_pkr + variable_total
    return BillEstimate(
        monthly_litres=round(monthly_litres, 1),
        fixed_charge_pkr=fixed_charge_pkr,
        slab_charges=charges,
        total_pkr=round(total, 2),
        effective_rate_pkr_per_1000l=(
            round(1000 * total / monthly_litres, 2) if monthly_litres else 0.0
        ),
    )
