"""Pydantic request/response schemas for the API."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field


class ReadingIn(BaseModel):
    date: date
    litres: float = Field(ge=0)


class AnalyzeRequest(BaseModel):
    readings: list[ReadingIn] = Field(min_length=1)
    household_size: int | None = Field(default=None, ge=1, le=50)


class BillRequest(BaseModel):
    monthly_litres: float = Field(ge=0)


class RecommendationOut(BaseModel):
    priority: int
    title: str
    detail: str
    estimated_saving_litres_per_day: float


class AnalyzeResponse(BaseModel):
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
    recommendations: list[RecommendationOut]
    warnings: list[str]
    currency: str


class BillResponse(BaseModel):
    monthly_litres: float
    fixed_charge_pkr: float
    slab_charges: list[dict[str, float | None]]
    total_pkr: float
    effective_rate_pkr_per_1000l: float
    currency: str = "PKR"
