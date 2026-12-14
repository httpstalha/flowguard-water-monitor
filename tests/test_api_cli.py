import json

import pytest
from fastapi.testclient import TestClient

from flowguard.api import app
from flowguard.cli import format_report, main
from flowguard.data import generate_household
from flowguard.service import FlowGuard

client = TestClient(app)


def _payload(scenario="leak", size=5):
    readings = generate_household(scenario, seed=202, household_size=size)
    return {
        "readings": [
            {"date": r.day.isoformat(), "litres": r.litres}
            for r in readings
        ],
        "household_size": size,
    }


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_tariff_endpoint():
    body = client.get("/tariff").json()
    assert body["currency"] == "PKR"
    assert len(body["slabs"]) == 4
    assert body["slabs"][0]["rate_pkr_per_1000l"] == 40.0
    assert body["slabs"][-1]["up_to_litres"] is None


def test_analyze_endpoint_leak():
    response = client.post("/analyze", json=_payload("leak"))
    assert response.status_code == 200
    body = response.json()
    assert body["leak_suspected"] is True
    assert body["estimated_wasted_litres"] > 0
    assert body["recommendations"]


def test_analyze_endpoint_normal():
    response = client.post("/analyze", json=_payload("normal", size=4))
    assert response.status_code == 200
    assert response.json()["leak_suspected"] is False


def test_analyze_endpoint_too_short_422():
    payload = _payload("normal")
    payload["readings"] = payload["readings"][:5]
    response = client.post("/analyze", json=payload)
    assert response.status_code == 422
    assert "too short" in response.json()["detail"]


def test_analyze_endpoint_negative_rejected():
    payload = _payload("normal")
    payload["readings"][0]["litres"] = -10
    assert client.post("/analyze", json=payload).status_code == 422


def test_analyze_endpoint_duplicate_422():
    payload = _payload("normal")
    payload["readings"].append(payload["readings"][0])
    response = client.post("/analyze", json=payload)
    assert response.status_code == 422
    assert "duplicate" in response.json()["detail"]


def test_bill_endpoint():
    response = client.post("/bill", json={"monthly_litres": 20_000})
    assert response.status_code == 200
    body = response.json()
    assert body["total_pkr"] == 1300.0
    assert body["currency"] == "PKR"


def test_bill_endpoint_negative_rejected():
    assert client.post(
        "/bill", json={"monthly_litres": -1}
    ).status_code == 422


def test_cli_demo_leak(capsys):
    assert main(["demo", "--scenario", "leak"]) == 0
    out = capsys.readouterr().out
    assert "LEAK SUSPECTED" in out
    assert "meter test" in out


def test_cli_demo_normal_json(capsys):
    assert main(["demo", "--scenario", "normal", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["leak_suspected"] is False


def test_cli_bill(capsys):
    assert main(["bill", "20000"]) == 0
    out = capsys.readouterr().out
    assert "1,300.00" in out


def test_cli_bill_json(capsys):
    assert main(["bill", "10000", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["total_pkr"] == 600.0


def test_cli_analyze_sample_csv(capsys):
    assert main([
        "analyze", "data/sample_readings.csv",
        "--household-id", "HH-02", "--household-size", "5",
    ]) == 0
    assert "LEAK SUSPECTED" in capsys.readouterr().out


def test_cli_analyze_missing_file(capsys):
    assert main(["analyze", "data/nope.csv"]) == 2
    assert "error" in capsys.readouterr().err


def test_cli_analyze_bad_csv(tmp_path, capsys):
    bad = tmp_path / "bad.csv"
    bad.write_text("date,litres\n2026-09-01,-5\n", encoding="utf-8")
    assert main(["analyze", str(bad)]) == 2
    assert "error" in capsys.readouterr().err


@pytest.mark.parametrize("scenario", ["normal", "spike", "guests"])
def test_cli_demo_other_scenarios(scenario, capsys):
    assert main(["demo", "--scenario", scenario]) == 0
    assert "no leak pattern" in capsys.readouterr().out


def test_format_report_contains_key_lines(leak_readings):
    report = FlowGuard().analyze(leak_readings, household_size=5)
    text = format_report(report)
    for needle in (
        "Normal usage", "Forecast next 30d", "If leak fixed",
        "What to do, in order:",
    ):
        assert needle in text
