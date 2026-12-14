"""Daily meter readings: parsing, validation, synthetic scenarios.

A reading is one household's total water use for one day, in litres,
as read from the meter (today's meter value minus yesterday's).
"""

from __future__ import annotations

import csv
import io
import random
from dataclasses import dataclass
from datetime import date, timedelta

SCENARIOS = ("normal", "leak", "spike", "guests")


@dataclass(frozen=True)
class Reading:
    day: date
    litres: float


@dataclass(frozen=True)
class ValidationReport:
    readings: list[Reading]        # sorted, de-duplicated-checked
    missing_days: list[date]       # gaps inside the covered range
    warnings: list[str]

    @property
    def span_days(self) -> int:
        if not self.readings:
            return 0
        return (self.readings[-1].day - self.readings[0].day).days + 1


def validate_readings(
    readings: list[Reading],
    *,
    min_days: int = 14,
    max_daily_litres: float = 100_000,
) -> ValidationReport:
    """Validate and sort readings; raise ValueError with a clear message."""
    if not readings:
        raise ValueError("no readings provided")
    seen: set[date] = set()
    for r in readings:
        if r.litres < 0:
            raise ValueError(
                f"negative reading on {r.day.isoformat()}: {r.litres} litres"
            )
        if r.litres > max_daily_litres:
            raise ValueError(
                f"implausible reading on {r.day.isoformat()}: "
                f"{r.litres} litres in one day for a household"
            )
        if r.day in seen:
            raise ValueError(f"duplicate reading for {r.day.isoformat()}")
        seen.add(r.day)
    ordered = sorted(readings, key=lambda r: r.day)
    if len(ordered) < min_days:
        raise ValueError(
            f"history too short: {len(ordered)} day(s); "
            f"at least {min_days} days are needed to learn a baseline"
        )
    span = (ordered[-1].day - ordered[0].day).days + 1
    missing = [
        ordered[0].day + timedelta(days=i)
        for i in range(span)
        if ordered[0].day + timedelta(days=i) not in seen
    ]
    warnings: list[str] = []
    if missing:
        warnings.append(
            f"{len(missing)} day(s) missing inside the range "
            f"({missing[0].isoformat()} .. {missing[-1].isoformat()}); "
            "analysis uses the days present"
        )
    if len(missing) > span / 2:
        warnings.append(
            "more than half the days in the range are missing; "
            "results are low-confidence"
        )
    zero_days = [r.day for r in ordered if r.litres == 0]
    if zero_days:
        warnings.append(
            f"{len(zero_days)} day(s) with zero usage "
            "(house empty, supply cut, or meter not read)"
        )
    return ValidationReport(ordered, missing, warnings)


def parse_csv_text(text: str, *, household_id: str | None = None) -> list[Reading]:
    """Parse CSV with ``date,litres`` columns (extra columns ignored).

    If the CSV has a ``household_id`` column and ``household_id`` is
    given, only that household's rows are returned.
    """
    reader = csv.DictReader(io.StringIO(text.strip()))
    if reader.fieldnames is None:
        raise ValueError("empty CSV")
    fields = {f.strip().lower(): f for f in reader.fieldnames if f}
    if "date" not in fields or "litres" not in fields:
        raise ValueError(
            "CSV must have 'date' and 'litres' columns; "
            f"found: {', '.join(reader.fieldnames)}"
        )
    readings: list[Reading] = []
    for line_no, row in enumerate(reader, start=2):
        if household_id is not None and "household_id" in fields:
            if (row[fields["household_id"]] or "").strip() != household_id:
                continue
        raw_day = (row[fields["date"]] or "").strip()
        raw_litres = (row[fields["litres"]] or "").strip()
        if not raw_day and not raw_litres:
            continue
        try:
            day = date.fromisoformat(raw_day)
        except ValueError:
            raise ValueError(
                f"line {line_no}: bad date {raw_day!r} (want YYYY-MM-DD)"
            ) from None
        try:
            litres = float(raw_litres.replace(",", ""))
        except ValueError:
            raise ValueError(
                f"line {line_no}: bad litres value {raw_litres!r}"
            ) from None
        readings.append(Reading(day, litres))
    if not readings:
        suffix = f" for household {household_id!r}" if household_id else ""
        raise ValueError(f"no data rows found{suffix}")
    return readings


def parse_csv_file(path: str, *, household_id: str | None = None) -> list[Reading]:
    with open(path, encoding="utf-8") as fh:
        return parse_csv_text(fh.read(), household_id=household_id)


def generate_household(
    scenario: str = "normal",
    *,
    days: int = 90,
    seed: int = 42,
    household_size: int = 5,
    start: date = date(2026, 9, 1),
    leak_litres_per_day: float = 280.0,
    leak_start_day: int = 61,
) -> list[Reading]:
    """Seeded synthetic household with a known ground-truth scenario.

    Base use is ~110 L/person/day, weekends ~18% higher, day-to-day
    noise ~12%. Scenarios inject a leak (constant extra flow from
    ``leak_start_day``), one-off spikes, or a 10-day guests visit that
    ends well before the series ends.
    """
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario {scenario!r}; choose from {SCENARIOS}")
    if days < 21:
        raise ValueError("days must be at least 21")
    rng = random.Random(seed)
    base = household_size * 110.0 * rng.uniform(0.85, 1.15)
    readings: list[Reading] = []
    for i in range(days):
        day = start + timedelta(days=i)
        level = base * (1.18 if day.weekday() >= 5 else 1.0)
        litres = max(30.0, rng.gauss(level, level * 0.12))
        if scenario == "leak" and i + 1 >= leak_start_day:
            litres += leak_litres_per_day * rng.uniform(0.9, 1.1)
        elif scenario == "spike" and i + 1 in (days - 20, days - 5):
            litres *= rng.uniform(2.2, 2.8)
        elif scenario == "guests" and days - 40 <= i + 1 <= days - 31:
            litres *= rng.uniform(1.5, 1.7)
        readings.append(Reading(day, round(litres, 1)))
    return readings


def sample_rows() -> list[dict[str, object]]:
    """The committed sample dataset: 4 households, one per scenario."""
    rows: list[dict[str, object]] = []
    specs = [
        ("HH-01", "normal", 101, 4),
        ("HH-02", "leak", 202, 5),
        ("HH-03", "spike", 303, 3),
        ("HH-04", "guests", 404, 6),
    ]
    for household_id, scenario, seed, size in specs:
        for r in generate_household(
            scenario, seed=seed, household_size=size
        ):
            rows.append(
                {
                    "household_id": household_id,
                    "scenario": scenario,
                    "household_size": size,
                    "date": r.day.isoformat(),
                    "litres": r.litres,
                }
            )
    return rows
