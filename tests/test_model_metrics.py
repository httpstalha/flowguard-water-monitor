from datetime import timedelta

import pytest

from flowguard.config import DEFAULT_TARIFF, Settings, TariffSlab
from flowguard.data import Reading, generate_household
from flowguard.features import baseline_profile
from flowguard.metrics import mae, mape, precision_recall_f1
from flowguard.model import (
    detect_leak,
    estimate_bill,
    forecast,
    score_days,
)
from tests.conftest import flat_readings

SETTINGS = Settings()


def test_score_days_flags_spike_only():
    readings = flat_readings(500, 60)
    readings[59] = Reading(readings[59].day, 1500)
    profile = baseline_profile(readings)
    scored = score_days(readings, profile, SETTINGS)
    assert scored[-1].is_anomaly and scored[-1].is_spike
    assert scored[-1].ratio == 3.0
    assert not any(a.is_anomaly for a in scored[:-1])


def test_score_days_normal_day_not_anomaly(normal_readings):
    profile = baseline_profile(normal_readings)
    scored = score_days(normal_readings, profile, SETTINGS)
    assert sum(a.is_anomaly for a in scored) <= 3


def test_detect_leak_flat_series_clean():
    readings = flat_readings(500, 90)
    finding = detect_leak(readings, baseline_profile(readings), SETTINGS)
    assert not finding.suspected
    assert finding.severity == "none"
    assert finding.estimated_wasted_litres == 0


def test_detect_leak_synthetic(leak_readings):
    finding = detect_leak(
        leak_readings, baseline_profile(leak_readings), SETTINGS
    )
    assert finding.suspected
    assert finding.sustained_shift
    assert finding.estimated_leak_litres_per_day > 150
    assert finding.estimated_days_leaking >= 14
    assert finding.estimated_wasted_litres > 3000
    assert finding.severity in ("low", "medium", "high", "critical")


@pytest.mark.parametrize("scenario", ["normal", "spike", "guests"])
def test_detect_no_leak_other_scenarios(scenario):
    readings = generate_household(scenario, seed=77, household_size=5)
    finding = detect_leak(
        readings, baseline_profile(readings), SETTINGS
    )
    assert not finding.suspected


def test_detect_big_leak_severity_high():
    readings = generate_household(
        "leak", seed=5, household_size=3, leak_litres_per_day=700
    )
    finding = detect_leak(
        readings, baseline_profile(readings), SETTINGS
    )
    assert finding.suspected
    assert finding.severity in ("high", "critical")


def test_forecast_lengths_and_totals(normal_readings):
    profile = baseline_profile(normal_readings)
    for horizon in (7, 30):
        fc = forecast(normal_readings, profile, horizon)
        assert len(fc.daily_litres) == horizon
        assert fc.total_litres == pytest.approx(
            sum(fc.daily_litres), abs=0.2
        )
        assert all(v > 0 for v in fc.daily_litres)


def test_forecast_baseline_near_median():
    readings = flat_readings(500, 60)
    fc = forecast(readings, baseline_profile(readings), 30, basis="baseline")
    assert fc.total_litres == pytest.approx(15_000, abs=1)


def test_forecast_weekend_factor_applied(normal_readings):
    profile = baseline_profile(normal_readings)
    fc = forecast(normal_readings, profile, 14, basis="baseline")
    last = normal_readings[-1].day
    for i, value in enumerate(fc.daily_litres, start=1):
        day = last + timedelta(days=i)
        expected = profile.expected(day.weekday() >= 5)
        assert value == pytest.approx(expected, abs=0.2)


def test_forecast_bad_args(normal_readings):
    profile = baseline_profile(normal_readings)
    with pytest.raises(ValueError):
        forecast(normal_readings, profile, 0)
    with pytest.raises(ValueError):
        forecast(normal_readings, profile, 7, basis="magic")


def test_forecast_spike_clipped():
    readings = flat_readings(500, 60)
    readings[59] = Reading(readings[59].day, 9000)
    fc = forecast(readings, baseline_profile(readings), 7)
    # Clipped at 1.8x median, so the week stays near normal.
    assert fc.total_litres < 7 * 500 * 1.35


@pytest.mark.parametrize(
    "litres,expected_total",
    [
        (0, 200.0),                    # fixed charge only
        (10_000, 200 + 400.0),         # exactly slab 1
        (20_000, 200 + 400 + 700.0),   # slabs 1+2
        (40_000, 200 + 400 + 700 + 2200.0),
        (50_000, 200 + 400 + 700 + 2200 + 1600.0),
    ],
)
def test_estimate_bill_slabs(litres, expected_total):
    bill = estimate_bill(litres, DEFAULT_TARIFF, 200.0)
    assert bill.total_pkr == expected_total
    assert sum(
        s["litres_in_slab"] for s in bill.slab_charges
    ) == pytest.approx(litres)


def test_estimate_bill_effective_rate_rises_with_use():
    small = estimate_bill(5_000, DEFAULT_TARIFF, 200.0)
    big = estimate_bill(60_000, DEFAULT_TARIFF, 200.0)
    assert big.effective_rate_pkr_per_1000l > (
        small.effective_rate_pkr_per_1000l
    )


def test_estimate_bill_custom_tariff():
    tariff = (TariffSlab(None, 0.10),)
    bill = estimate_bill(10_000, tariff, 0.0)
    assert bill.total_pkr == 1000.0
    assert len(bill.slab_charges) == 1


def test_estimate_bill_errors():
    with pytest.raises(ValueError):
        estimate_bill(-1, DEFAULT_TARIFF, 200.0)
    with pytest.raises(ValueError):
        estimate_bill(100, (), 200.0)


def test_precision_recall_f1_perfect():
    result = precision_recall_f1([True, False], [True, False])
    assert result["precision"] == result["recall"] == result["f1"] == 1.0


def test_precision_recall_f1_mixed():
    result = precision_recall_f1(
        [True, True, False, False], [True, False, True, False]
    )
    assert (result["tp"], result["fp"], result["fn"], result["tn"]) == (
        1, 1, 1, 1
    )
    assert result["precision"] == result["recall"] == 0.5


def test_precision_recall_f1_no_positives():
    result = precision_recall_f1([False], [False])
    assert result["precision"] == 0.0 and result["f1"] == 0.0
    with pytest.raises(ValueError):
        precision_recall_f1([True], [True, False])


def test_mape_and_mae():
    assert mape([100, 200], [110, 180]) == 10.0
    assert mae([100, 200], [110, 180]) == 15.0
    with pytest.raises(ValueError):
        mape([], [])
    with pytest.raises(ValueError):
        mae([1], [1, 2])
