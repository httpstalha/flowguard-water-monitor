"""Offline evaluation on synthetic households with known ground truth.

120 seeded households (40 leak, 40 normal, 20 spike, 20 guests).
Leak magnitude and start day vary. Only the leak scenario is a
positive label. Forecast MAPE is measured on held-out last-7-days of
normal households. These are synthetic-data results, not real-world
accuracy claims. Writes eval/results.json; exits 0.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from flowguard.data import generate_household  # noqa: E402
from flowguard.features import baseline_profile  # noqa: E402
from flowguard.metrics import mae, mape, precision_recall_f1  # noqa: E402
from flowguard.model import forecast  # noqa: E402
from flowguard.service import FlowGuard  # noqa: E402


def main() -> int:
    guard = FlowGuard()
    rng = random.Random(7)
    y_true: list[bool] = []
    y_pred: list[bool] = []
    plan = (
        [("leak", 40), ("normal", 40), ("spike", 20), ("guests", 20)]
    )
    for scenario_index, (scenario, count) in enumerate(plan):
        for i in range(count):
            size = rng.randint(2, 8)
            readings = generate_household(
                scenario,
                seed=10_000 + scenario_index * 1_000 + i,
                household_size=size,
                leak_litres_per_day=rng.uniform(150, 500),
                leak_start_day=rng.randint(45, 75),
            )
            report = guard.analyze(readings, household_size=size)
            y_true.append(scenario == "leak")
            y_pred.append(report.leak_suspected)
    detection = precision_recall_f1(y_true, y_pred)

    actual: list[float] = []
    predicted: list[float] = []
    for i in range(40):
        size = rng.randint(2, 8)
        readings = generate_household(
            "normal", seed=50_000 + i, household_size=size
        )
        train, holdout = readings[:-7], readings[-7:]
        profile = baseline_profile(train)
        fc = forecast(train, profile, 7)
        actual.extend(r.litres for r in holdout)
        predicted.extend(fc.daily_litres)

    results = {
        "dataset": "synthetic seeded households (not real meter data)",
        "households": len(y_true),
        "leak_detection": detection,
        "forecast_7d_normal_households": {
            "mape_pct": mape(actual, predicted),
            "mae_litres_per_day": mae(actual, predicted),
            "days_scored": len(actual),
        },
    }
    out = ROOT / "eval" / "results.json"
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
