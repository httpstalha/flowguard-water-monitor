from datetime import date, timedelta

import pytest

from flowguard.data import (
    Reading,
    generate_household,
    parse_csv_text,
    sample_rows,
    validate_readings,
)
from flowguard.features import (
    baseline_profile,
    mad_sigma,
    median,
    percentile,
    rolling_median,
    weighted_moving_average,
)
from tests.conftest import flat_readings


def test_median_odd_and_even():
    assert median([3, 1, 2]) == 2
    assert median([4, 1, 2, 3]) == 2.5


@pytest.mark.parametrize(
    "pct,expected", [(0, 0), (25, 25), (50, 50), (90, 90), (100, 100)]
)
def test_percentile_linear(pct, expected):
    assert percentile(list(range(101)), pct) == expected


def test_percentile_single_and_empty():
    assert percentile([7], 90) == 7
    with pytest.raises(ValueError):
        percentile([], 50)


def test_mad_sigma_robust_to_outlier():
    values = [100.0] * 20 + [10_000.0]
    assert mad_sigma(values) == 0.0


def test_rolling_median():
    assert rolling_median([1, 100, 2, 3], 3) == [1, 50.5, 2, 3]
    with pytest.raises(ValueError):
        rolling_median([1], 0)


def test_weighted_moving_average_weights_recent():
    assert weighted_moving_average([0, 0, 30], window=3) == 15
    assert weighted_moving_average([10] * 20, window=14) == 10
    with pytest.raises(ValueError):
        weighted_moving_average([])


def test_baseline_profile_flat():
    profile = baseline_profile(flat_readings(500, 60))
    assert profile.median_litres == 500
    assert profile.weekday_median == 500
    assert profile.weekend_median == 500
    assert profile.weekend_factor == 1.0
    assert profile.floor_litres == 500
    assert profile.clipped_days == 0


def test_baseline_profile_clips_spikes():
    readings = flat_readings(500, 60)
    readings[30] = Reading(readings[30].day, 5000)
    profile = baseline_profile(readings)
    assert profile.median_litres == 500
    assert profile.clipped_days == 1


def test_baseline_profile_weekend_higher(normal_readings):
    profile = baseline_profile(normal_readings)
    assert profile.weekend_median > profile.weekday_median
    assert profile.weekend_factor > 1.0
    assert profile.sigma_litres >= 0.08 * profile.median_litres


def test_baseline_profile_too_few():
    with pytest.raises(ValueError):
        baseline_profile(flat_readings(500, 5))


def test_validate_sorts_and_reports_span():
    readings = flat_readings(500, 30)[::-1]
    report = validate_readings(readings)
    assert report.readings[0].day < report.readings[-1].day
    assert report.span_days == 30
    assert report.missing_days == []


def test_validate_gap_warning():
    readings = flat_readings(500, 30)
    del readings[10:13]
    report = validate_readings(readings)
    assert len(report.missing_days) == 3
    assert any("missing" in w for w in report.warnings)


def test_validate_zero_day_warning():
    readings = flat_readings(500, 30)
    readings[3] = Reading(readings[3].day, 0)
    report = validate_readings(readings)
    assert any("zero" in w for w in report.warnings)


@pytest.mark.parametrize(
    "bad,match",
    [
        ([], "no readings"),
        (flat_readings(500, 10), "too short"),
    ],
)
def test_validate_rejects(bad, match):
    with pytest.raises(ValueError, match=match):
        validate_readings(bad)


def test_validate_negative():
    readings = flat_readings(500, 30)
    readings[0] = Reading(readings[0].day, -5)
    with pytest.raises(ValueError, match="negative"):
        validate_readings(readings)


def test_validate_duplicate():
    readings = flat_readings(500, 30)
    readings.append(Reading(readings[0].day, 400))
    with pytest.raises(ValueError, match="duplicate"):
        validate_readings(readings)


def test_validate_implausible():
    readings = flat_readings(500, 30)
    readings[0] = Reading(readings[0].day, 500_000)
    with pytest.raises(ValueError, match="implausible"):
        validate_readings(readings)


def test_parse_csv_basic():
    rows = parse_csv_text("date,litres\n2026-09-01,540\n2026-09-02,565.5\n")
    assert rows == [
        Reading(date(2026, 9, 1), 540.0),
        Reading(date(2026, 9, 2), 565.5),
    ]


def test_parse_csv_household_filter():
    text = (
        "household_id,date,litres\n"
        "HH-01,2026-09-01,400\nHH-02,2026-09-01,900\n"
    )
    rows = parse_csv_text(text, household_id="HH-02")
    assert len(rows) == 1 and rows[0].litres == 900


@pytest.mark.parametrize(
    "text,match",
    [
        ("day,litres\n2026-09-01,5", "columns"),
        ("date,litres\n01/09/2026,5", "bad date"),
        ("date,litres\n2026-09-01,abc", "bad litres"),
        ("date,litres\n", "no data rows"),
    ],
)
def test_parse_csv_errors(text, match):
    with pytest.raises(ValueError, match=match):
        parse_csv_text(text)


@pytest.mark.parametrize("scenario", ["normal", "leak", "spike", "guests"])
def test_generate_scenarios_deterministic(scenario):
    a = generate_household(scenario, seed=9)
    b = generate_household(scenario, seed=9)
    assert a == b
    assert len(a) == 90
    assert all(r.litres > 0 for r in a)


def test_generate_leak_raises_tail():
    leak = generate_household("leak", seed=9)
    head = median([r.litres for r in leak[:50]])
    tail = median([r.litres for r in leak[-14:]])
    assert tail > head + 150


def test_generate_bad_scenario_and_days():
    with pytest.raises(ValueError):
        generate_household("flood")
    with pytest.raises(ValueError):
        generate_household("normal", days=10)


def test_sample_rows_shape():
    rows = sample_rows()
    assert len(rows) == 360
    assert {r["household_id"] for r in rows} == {
        "HH-01", "HH-02", "HH-03", "HH-04"
    }
    first = rows[0]
    assert first["date"] == "2026-09-01"
    assert date.fromisoformat(str(rows[-1]["date"])) == date(
        2026, 9, 1
    ) + timedelta(days=89)
