"""FlowGuard service: one analyze() call -> full household report."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from flowguard.config import Settings
from flowguard.data import Reading, validate_readings
from flowguard.features import baseline_profile
from flowguard.model import (
    BillEstimate,
    detect_leak,
    estimate_bill,
    forecast,
    score_days,
)


@dataclass(frozen=True)
class Recommendation:
    priority: int          # 1 = do first
    title: str
    detail: str
    estimated_saving_litres_per_day: float


@dataclass(frozen=True)
class WaterReport:
    days_analysed: int
    period_start: str
    period_end: str
    household_size: int | None
    baseline_median_litres: float
    weekday_median_litres: float
    weekend_median_litres: float
    per_capita_litres_per_day: float | None
    recent_median_litres: float
    anomaly_days: list[dict[str, object]]
    leak_suspected: bool
    severity: str
    sustained_shift: bool
    floor_rise: bool
    estimated_leak_litres_per_day: float
    estimated_leak_start: str | None
    estimated_days_leaking: int
    estimated_wasted_litres: float
    estimated_wasted_pkr: float
    forecast_7d_litres: float
    forecast_30d_litres: float
    forecast_30d_if_fixed_litres: float
    bill_30d_pkr: float
    bill_30d_if_fixed_pkr: float
    bill_breakdown: list[dict[str, float | None]]
    recommendations: list[Recommendation]
    warnings: list[str]
    currency: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _recommendations(
    *,
    leak_suspected: bool,
    severity: str,
    leak_per_day: float,
    floor_rise: bool,
    recent_spikes: int,
    anomaly_count: int,
    per_capita: float | None,
    settings: Settings,
) -> list[Recommendation]:
    recs: list[Recommendation] = []
    if leak_suspected:
        recs.append(Recommendation(
            1, "Do the meter test tonight",
            "Close every tap, make sure the tank is full and no flush "
            "is running, note the meter, wait 1-2 hours and check "
            "again. If the meter moved, water is leaving the system "
            "somewhere it should not.",
            leak_per_day,
        ))
        recs.append(Recommendation(
            2, "Check the overhead tank float valve",
            "A worn float valve lets the tank overflow silently to "
            "the roof drain for weeks. Watch the overflow pipe and "
            "the tank level with all taps closed.",
            leak_per_day,
        ))
        recs.append(Recommendation(
            3, "Test each toilet flapper (dye test)",
            "Put food colour in the cistern, do not flush for 15 "
            "minutes. Colour in the bowl means the flapper is "
            "leaking — the single most common hidden household leak.",
            leak_per_day,
        ))
        if floor_rise:
            recs.append(Recommendation(
                4, "Check for a continuous-flow leak",
                "Even your quietest recent days are far above your "
                "normal floor, which points to something flowing "
                "all the time: a running flush, a dripping tap "
                "line, or an underground pipe leak. Look for damp "
                "patches, green algae lines and soft ground.",
                leak_per_day,
            ))
        if severity in ("high", "critical"):
            recs.append(Recommendation(
                5, "Call a plumber this week",
                "At the current rate the leak is wasting roughly "
                f"{leak_per_day:,.0f} litres a day. Daily readings "
                "can size the leak but cannot pinpoint it; a "
                "plumber with the meter test result can.",
                leak_per_day,
            ))
    elif recent_spikes:
        recs.append(Recommendation(
            1, "Explain the spike day(s) first",
            "One or two very high days with a normal baseline "
            "usually mean guests, tank cleaning, construction or a "
            "tanker fill — not a leak. If nobody can explain them, "
            "do the meter test (all taps closed, watch the meter).",
            0.0,
        ))
    elif anomaly_count:
        recs.append(Recommendation(
            1, "Keep watching for another week",
            "A few days ran above your normal pattern but there is "
            "no sustained shift or rising floor yet. Keep daily "
            "readings; if elevated days become the majority, treat "
            "it as a leak.",
            0.0,
        ))
    else:
        recs.append(Recommendation(
            1, "No leak pattern detected — keep the habit",
            "Usage matches your normal weekday/weekend pattern. A "
            "30-second daily meter photo is what makes a future "
            "leak visible in days instead of on the next bill.",
            0.0,
        ))
    if per_capita is not None and per_capita > settings.high_per_capita_litres:
        recs.append(Recommendation(
            9, "Per-person use is high",
            f"About {per_capita:,.0f} litres/person/day against a "
            f"common planning figure near 100-150. Dual-flush "
            "buttons, aerators and fixing dripping taps usually "
            "cut 15-25% without any lifestyle change.",
            round(per_capita * 0.15, 1),
        ))
    return sorted(recs, key=lambda r: r.priority)


class FlowGuard:
    """Stateless analyser; settings carry tariff and thresholds."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings.from_env()

    def bill(self, monthly_litres: float) -> BillEstimate:
        return estimate_bill(
            monthly_litres,
            self.settings.tariff,
            self.settings.fixed_charge_pkr,
        )

    def analyze(
        self,
        readings: list[Reading],
        *,
        household_size: int | None = None,
    ) -> WaterReport:
        if household_size is not None and household_size < 1:
            raise ValueError("household_size must be at least 1")
        report = validate_readings(
            readings,
            min_days=self.settings.min_days,
            max_daily_litres=self.settings.max_daily_litres,
        )
        ordered = report.readings
        profile = baseline_profile(ordered)
        scored = score_days(ordered, profile, self.settings)
        leak = detect_leak(ordered, profile, self.settings)
        f7 = forecast(ordered, profile, 7)
        f30 = forecast(ordered, profile, 30)
        f30_fixed = forecast(ordered, profile, 30, basis="baseline")
        bill = self.bill(f30.total_litres)
        bill_fixed = self.bill(f30_fixed.total_litres)
        # Wasted PKR: what the wasted volume adds at the margin,
        # i.e. bill with it minus bill without it over the same span.
        wasted_pkr = 0.0
        if leak.estimated_wasted_litres > 0:
            normal_month = f30_fixed.total_litres
            wasted_pkr = max(
                0.0,
                self.bill(normal_month + leak.estimated_wasted_litres).total_pkr
                - self.bill(normal_month).total_pkr,
            )
        per_capita = (
            round(profile.median_litres / household_size, 1)
            if household_size
            else None
        )
        anomalies = [
            {
                "date": a.day.isoformat(),
                "litres": a.litres,
                "expected_litres": a.expected_litres,
                "ratio": a.ratio,
                "robust_z": a.robust_z,
                "is_spike": a.is_spike,
            }
            for a in scored if a.is_anomaly
        ]
        return WaterReport(
            days_analysed=len(ordered),
            period_start=ordered[0].day.isoformat(),
            period_end=ordered[-1].day.isoformat(),
            household_size=household_size,
            baseline_median_litres=round(profile.median_litres, 1),
            weekday_median_litres=round(profile.weekday_median, 1),
            weekend_median_litres=round(profile.weekend_median, 1),
            per_capita_litres_per_day=per_capita,
            recent_median_litres=leak.recent_median_litres,
            anomaly_days=anomalies,
            leak_suspected=leak.suspected,
            severity=leak.severity,
            sustained_shift=leak.sustained_shift,
            floor_rise=leak.floor_rise,
            estimated_leak_litres_per_day=leak.estimated_leak_litres_per_day,
            estimated_leak_start=(
                leak.estimated_start.isoformat() if leak.estimated_start else None
            ),
            estimated_days_leaking=leak.estimated_days_leaking,
            estimated_wasted_litres=leak.estimated_wasted_litres,
            estimated_wasted_pkr=round(wasted_pkr, 2),
            forecast_7d_litres=f7.total_litres,
            forecast_30d_litres=f30.total_litres,
            forecast_30d_if_fixed_litres=f30_fixed.total_litres,
            bill_30d_pkr=bill.total_pkr,
            bill_30d_if_fixed_pkr=bill_fixed.total_pkr,
            bill_breakdown=bill.slab_charges,
            recommendations=_recommendations(
                leak_suspected=leak.suspected,
                severity=leak.severity,
                leak_per_day=leak.estimated_leak_litres_per_day,
                floor_rise=leak.floor_rise,
                recent_spikes=len(leak.recent_spikes),
                anomaly_count=len(anomalies),
                per_capita=per_capita,
                settings=self.settings,
            ),
            warnings=report.warnings,
            currency=self.settings.currency,
        )
