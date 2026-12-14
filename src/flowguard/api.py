"""FastAPI app: POST /analyze, POST /bill, GET /tariff, GET /health."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException

from flowguard import __version__
from flowguard.data import Reading
from flowguard.schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    BillRequest,
    BillResponse,
)
from flowguard.service import FlowGuard

app = FastAPI(
    title="FlowGuard Water Monitor",
    description=(
        "Daily meter readings in; leak detection, anomaly days, "
        "7/30-day forecast, tiered-tariff bill estimate and "
        "prioritised actions out."
    ),
    version=__version__,
)
_guard = FlowGuard()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.get("/tariff")
def tariff() -> dict[str, object]:
    settings = _guard.settings
    return {
        "currency": settings.currency,
        "fixed_charge_pkr": settings.fixed_charge_pkr,
        "slabs": [
            {
                "up_to_litres": s.up_to_litres,
                "rate_pkr_per_litre": s.rate_pkr_per_litre,
                "rate_pkr_per_1000l": round(s.rate_pkr_per_litre * 1000, 2),
            }
            for s in settings.tariff
        ],
        "note": "Illustrative tiered tariff; configure for your city.",
    }


@app.post("/analyze", response_model=AnalyzeResponse)
def analyze(request: AnalyzeRequest) -> AnalyzeResponse:
    readings = [Reading(r.date, r.litres) for r in request.readings]
    try:
        report = _guard.analyze(
            readings, household_size=request.household_size
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return AnalyzeResponse(**report.to_dict())


@app.post("/bill", response_model=BillResponse)
def bill(request: BillRequest) -> BillResponse:
    estimate = _guard.bill(request.monthly_litres)
    return BillResponse(
        monthly_litres=estimate.monthly_litres,
        fixed_charge_pkr=estimate.fixed_charge_pkr,
        slab_charges=estimate.slab_charges,
        total_pkr=estimate.total_pkr,
        effective_rate_pkr_per_1000l=estimate.effective_rate_pkr_per_1000l,
        currency=_guard.settings.currency,
    )
