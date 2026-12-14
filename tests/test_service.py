import pytest

from flowguard.config import Settings
from flowguard.data import Reading, generate_household
from flowguard.service import FlowGuard
from tests.conftest import flat_readings


def test_analyze_normal(guard, normal_readings):
    report = guard.analyze(normal_readings, household_size=4)
    assert not report.leak_suspected
    assert report.severity == "none"
    assert report.days_analysed == 90
    assert report.per_capita_litres_per_day == pytest.approx(
        report.baseline_median_litres / 4, abs=0.2
    )
    assert report.forecast_30d_litres > report.forecast_7d_litres > 0
    assert report.bill_30d_pkr > 0
    assert report.recommendations
    assert report.currency == "PKR"


def test_analyze_leak(guard, leak_readings):
    report = guard.analyze(leak_readings, household_size=5)
    assert report.leak_suspected
    assert report.estimated_leak_litres_per_day > 150
    assert report.estimated_wasted_litres > 0
    assert report.estimated_wasted_pkr > 0
    assert report.estimated_leak_start is not None
    # Fixing the leak must lower both forecast and bill.
    assert report.forecast_30d_if_fixed_litres < report.forecast_30d_litres
    assert report.bill_30d_if_fixed_pkr < report.bill_30d_pkr
    titles = [r.title for r in report.recommendations]
    assert any("meter test" in t for t in titles)
    assert any("float valve" in t for t in titles)
    assert any("flapper" in t for t in titles)


def test_analyze_spike_not_leak(guard):
    readings = generate_household("spike", seed=303, household_size=3)
    report = guard.analyze(readings, household_size=3)
    assert not report.leak_suspected
    assert report.anomaly_days  # spike days still surfaced


def test_analyze_guests_not_leak(guard):
    readings = generate_household("guests", seed=404, household_size=6)
    report = guard.analyze(readings, household_size=6)
    assert not report.leak_suspected


def test_analyze_without_household_size(guard, normal_readings):
    report = guard.analyze(normal_readings)
    assert report.household_size is None
    assert report.per_capita_litres_per_day is None


def test_analyze_bad_household_size(guard, normal_readings):
    with pytest.raises(ValueError):
        guard.analyze(normal_readings, household_size=0)


def test_analyze_too_short(guard):
    with pytest.raises(ValueError, match="too short"):
        guard.analyze(flat_readings(500, 13))


def test_analyze_minimum_length_ok(guard):
    report = guard.analyze(flat_readings(500, 14))
    assert report.days_analysed == 14
    assert not report.leak_suspected


def test_analyze_gap_warnings(guard):
    readings = flat_readings(500, 60)
    del readings[20:25]
    report = guard.analyze(readings)
    assert any("missing" in w for w in report.warnings)


def test_analyze_high_per_capita_tip(guard):
    readings = flat_readings(900, 60)
    report = guard.analyze(readings, household_size=3)
    assert report.per_capita_litres_per_day == 300
    assert any(
        "Per-person" in r.title for r in report.recommendations
    )


def test_recommendations_sorted_by_priority(guard, leak_readings):
    report = guard.analyze(leak_readings, household_size=5)
    priorities = [r.priority for r in report.recommendations]
    assert priorities == sorted(priorities)


def test_report_to_dict_json_friendly(guard, leak_readings):
    import json

    payload = guard.analyze(leak_readings, household_size=5).to_dict()
    json.dumps(payload)  # must not raise
    assert payload["leak_suspected"] is True


def test_bill_via_service(guard):
    bill = guard.bill(20_000)
    assert bill.total_pkr == 1300.0


def test_custom_settings_threshold():
    strict = FlowGuard(Settings(sustained_ratio=3.0, floor_ratio=3.0))
    readings = generate_household("leak", seed=202, household_size=5)
    assert not strict.analyze(readings).leak_suspected


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("FLOWGUARD_FIXED_CHARGE_PKR", "350")
    monkeypatch.setenv("FLOWGUARD_ANOMALY_Z", "not-a-number")
    settings = Settings.from_env()
    assert settings.fixed_charge_pkr == 350
    assert settings.anomaly_z == Settings().anomaly_z  # falls back


@pytest.mark.parametrize("size", [1, 2, 5, 10])
def test_baseline_scales_with_household(guard, size):
    readings = generate_household(
        "normal", seed=42, household_size=size
    )
    report = guard.analyze(readings, household_size=size)
    assert 60 < report.per_capita_litres_per_day < 180


def test_zero_usage_days_do_not_crash(guard):
    readings = flat_readings(500, 60)
    for i in (5, 6, 7):
        readings[i] = Reading(readings[i].day, 0)
    report = guard.analyze(readings)
    assert any("zero" in w for w in report.warnings)
