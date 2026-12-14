"""Sanity-check the committed sample CSV against the analyser."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from flowguard.data import parse_csv_file  # noqa: E402
from flowguard.service import FlowGuard  # noqa: E402

EXPECTED = {"HH-01": False, "HH-02": True, "HH-03": False, "HH-04": False}
SIZES = {"HH-01": 4, "HH-02": 5, "HH-03": 3, "HH-04": 6}


def main() -> int:
    guard = FlowGuard()
    path = str(ROOT / "data" / "sample_readings.csv")
    ok = True
    for household_id, expect_leak in EXPECTED.items():
        readings = parse_csv_file(path, household_id=household_id)
        report = guard.analyze(
            readings, household_size=SIZES[household_id]
        )
        match = report.leak_suspected == expect_leak
        ok = ok and match
        print(
            f"{household_id}: {len(readings)} days, "
            f"leak_suspected={report.leak_suspected} "
            f"(expected {expect_leak}) severity={report.severity} "
            f"{'OK' if match else 'MISMATCH'}"
        )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
