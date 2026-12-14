"""CLI: flowguard analyze|bill|demo."""

from __future__ import annotations

import argparse
import json
import sys

from flowguard.data import generate_household, parse_csv_file
from flowguard.service import FlowGuard, WaterReport


def format_report(report: WaterReport) -> str:
    lines = [
        f"FlowGuard report  {report.period_start} .. {report.period_end}"
        f"  ({report.days_analysed} days)",
        f"Normal usage      : {report.baseline_median_litres:,.0f} L/day"
        f"  (weekday {report.weekday_median_litres:,.0f},"
        f" weekend {report.weekend_median_litres:,.0f})",
    ]
    if report.per_capita_litres_per_day is not None:
        lines.append(
            f"Per person        : "
            f"{report.per_capita_litres_per_day:,.0f} L/day"
            f"  (household of {report.household_size})"
        )
    lines.append(
        f"Recent 7-day level: {report.recent_median_litres:,.0f} L/day"
    )
    if report.leak_suspected:
        lines += [
            f"LEAK SUSPECTED    : severity {report.severity.upper()}",
            f"  signals         : sustained shift="
            f"{report.sustained_shift}, rising floor={report.floor_rise}",
            f"  est. leak rate  : "
            f"{report.estimated_leak_litres_per_day:,.0f} L/day"
            f" since ~{report.estimated_leak_start}"
            f" ({report.estimated_days_leaking} days)",
            f"  est. wasted     : {report.estimated_wasted_litres:,.0f} L"
            f"  (~{report.currency} {report.estimated_wasted_pkr:,.0f})",
        ]
    else:
        lines.append("Leak check        : no leak pattern detected")
    if report.anomaly_days:
        days = ", ".join(str(a["date"]) for a in report.anomaly_days[-5:])
        lines.append(
            f"Anomaly days      : {len(report.anomaly_days)} ({days})"
        )
    lines += [
        f"Forecast next 7d  : {report.forecast_7d_litres:,.0f} L",
        f"Forecast next 30d : {report.forecast_30d_litres:,.0f} L"
        f"  -> bill ~{report.currency} {report.bill_30d_pkr:,.0f}",
        f"If leak fixed     : {report.forecast_30d_if_fixed_litres:,.0f} L"
        f"  -> bill ~{report.currency} {report.bill_30d_if_fixed_pkr:,.0f}",
        "",
        "What to do, in order:",
    ]
    for rec in report.recommendations:
        lines.append(f"  {rec.priority}. {rec.title}")
        lines.append(f"     {rec.detail}")
    for warning in report.warnings:
        lines.append(f"Warning: {warning}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="flowguard",
        description="Household water leak detection from daily meter readings.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_analyze = sub.add_parser("analyze", help="analyse a CSV of daily readings")
    p_analyze.add_argument("csv_path")
    p_analyze.add_argument("--household-id", default=None)
    p_analyze.add_argument("--household-size", type=int, default=None)
    p_analyze.add_argument("--json", action="store_true")

    p_bill = sub.add_parser("bill", help="estimate a monthly bill")
    p_bill.add_argument("monthly_litres", type=float)
    p_bill.add_argument("--json", action="store_true")

    p_demo = sub.add_parser("demo", help="run a synthetic scenario")
    p_demo.add_argument(
        "--scenario", default="leak",
        choices=["normal", "leak", "spike", "guests"],
    )
    p_demo.add_argument("--household-size", type=int, default=5)
    p_demo.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    guard = FlowGuard()
    try:
        if args.command == "bill":
            estimate = guard.bill(args.monthly_litres)
            if args.json:
                print(json.dumps({
                    "monthly_litres": estimate.monthly_litres,
                    "fixed_charge_pkr": estimate.fixed_charge_pkr,
                    "slab_charges": estimate.slab_charges,
                    "total_pkr": estimate.total_pkr,
                    "effective_rate_pkr_per_1000l":
                        estimate.effective_rate_pkr_per_1000l,
                }, indent=2))
            else:
                print(
                    f"{estimate.monthly_litres:,.0f} L/month -> "
                    f"{guard.settings.currency} {estimate.total_pkr:,.2f}"
                    f"  (fixed {estimate.fixed_charge_pkr:,.0f} + usage;"
                    f" effective {estimate.effective_rate_pkr_per_1000l:,.2f}"
                    f" {guard.settings.currency}/1,000 L)"
                )
                for slab in estimate.slab_charges:
                    cap = slab["up_to_litres"]
                    label = f"up to {cap:,.0f} L" if cap else "above"
                    print(
                        f"  {label}: {slab['litres_in_slab']:,.0f} L x "
                        f"{slab['rate_pkr_per_litre']} = "
                        f"{slab['charge_pkr']:,.2f}"
                    )
            return 0
        if args.command == "demo":
            readings = generate_household(
                args.scenario, household_size=args.household_size
            )
            size = args.household_size
        else:
            readings = parse_csv_file(
                args.csv_path, household_id=args.household_id
            )
            size = args.household_size
        report = guard.analyze(readings, household_size=size)
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(format_report(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
