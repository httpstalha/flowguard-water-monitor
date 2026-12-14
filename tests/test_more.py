"""Edge cases: sample data, eval helpers, severity ladder, determinism."""

from pathlib import Path

import pytest

from flowguard.config import Settings
from flowguard.data import generate_household, parse_csv_file
from flowguard.features import baseline_profile
from flowguard.model import _severity, detect_leak
from flowguard.service import FlowGuard

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "household_id,size,expect_leak",
    [
        ("HH-01", 4, False),
        ("HH-02", 5, True),
        ("HH-03", 3, False),
        ("HH-04", 6, False),
    ],
)
def test_sample_households(household_id, size, expect_leak):
    readings = parse_csv_file(
        str(ROOT / "data" / "sample_readings.csv"),
        household_id=household_id,
    )
    report = FlowGuard().analyze(readings, household_size=size)
    assert report.leak_suspected is expect_leak
    assert report.days_analysed == 90


@pytest.mark.parametrize(
    "ratio,per_day,expected",
    [
        (1.0, 0, "none"),
        (1.2, 100, "low"),
        (1.4, 100, "medium"),
        (1.2, 200, "medium"),
        (1.7, 100, "high"),
        (1.2, 500, "high"),
        (2.1, 100, "critical"),
        (1.2, 900, "critical"),
    ],
)
def test_severity_ladder(ratio, per_day, expected):
    assert _severity(ratio, per_day) == expected


@pytest.mark.parametrize("leak_rate", [200, 300, 450])
def test_bigger_leak_wastes_more(leak_rate):
    readings = generate_household(
        "leak", seed=11, household_size=5,
        leak_litres_per_day=leak_rate,
    )
    report = FlowGuard().analyze(readings, household_size=5)
    assert report.leak_suspected
    assert report.estimated_leak_litres_per_day == pytest.approx(
        leak_rate, rel=0.45
    )


def test_small_leak_may_be_missed_honestly():
    # A 60 L/day drip in a 5-person house is inside normal noise;
    # the detector is not required to catch it, but must not crash
    # or invent a huge waste figure.
    readings = generate_household(
        "leak", seed=11, household_size=5, leak_litres_per_day=60
    )
    report = FlowGuard().analyze(readings, household_size=5)
    assert report.estimated_wasted_litres < 20_000


def test_leak_start_estimate_near_truth():
    readings = generate_household(
        "leak", seed=202, household_size=5, leak_start_day=61
    )
    report = FlowGuard().analyze(readings, household_size=5)
    true_start = readings[60].day
    assert report.estimated_leak_start is not None
    from datetime import date

    estimated = date.fromisoformat(report.estimated_leak_start)
    assert abs((estimated - true_start).days) <= 10


def test_analysis_is_deterministic(leak_readings):
    guard = FlowGuard()
    first = guard.analyze(leak_readings, household_size=5).to_dict()
    second = guard.analyze(leak_readings, household_size=5).to_dict()
    assert first == second


def test_floor_rise_signal_on_leak(leak_readings):
    finding = detect_leak(
        leak_readings, baseline_profile(leak_readings), Settings()
    )
    assert finding.floor_rise
    assert finding.recent_floor_litres > finding.recent_median_litres * 0.7


def test_recent_spike_reported_not_leak():
    readings = generate_household("normal", seed=3, household_size=4)
    from flowguard.data import Reading

    readings[-2] = Reading(readings[-2].day, readings[-2].litres * 3)
    report = FlowGuard().analyze(readings, household_size=4)
    assert not report.leak_suspected
    assert any(a["is_spike"] for a in report.anomaly_days)
