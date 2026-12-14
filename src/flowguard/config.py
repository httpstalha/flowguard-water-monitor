"""Configuration: tariff slabs, detection thresholds, env overrides."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class TariffSlab:
    """One monthly tariff slab: litres up to ``up_to_litres`` at ``rate`` PKR/L.

    ``up_to_litres=None`` means "everything above the previous slab".
    """

    up_to_litres: float | None
    rate_pkr_per_litre: float


# Illustrative tiered domestic tariff (PKR). Real WASA / cantonment /
# housing-society tariffs differ by city and connection size, so every
# value here is configurable and the README says so plainly.
DEFAULT_TARIFF: tuple[TariffSlab, ...] = (
    TariffSlab(10_000, 0.04),   # first 10,000 L/month  -> PKR 40 per 1,000 L
    TariffSlab(20_000, 0.07),   # next 10,000 L         -> PKR 70 per 1,000 L
    TariffSlab(40_000, 0.11),   # next 20,000 L         -> PKR 110 per 1,000 L
    TariffSlab(None, 0.16),     # everything above      -> PKR 160 per 1,000 L
)
DEFAULT_FIXED_CHARGE_PKR = 200.0


@dataclass(frozen=True)
class Settings:
    currency: str = "PKR"
    min_days: int = 14                 # shortest history we will analyse
    max_daily_litres: float = 100_000  # sanity cap for one household-day
    anomaly_z: float = 3.0             # robust z-score flag threshold
    anomaly_ratio: float = 1.25        # ...and at least this x expected
    spike_ratio: float = 2.0           # single-day spike threshold
    sustained_ratio: float = 1.25      # last-7-day median vs baseline
    floor_ratio: float = 1.30          # minimum-flow floor rise threshold
    floor_min_litres: float = 50.0     # floor must also rise by this much
    high_per_capita_litres: float = 150.0
    fixed_charge_pkr: float = DEFAULT_FIXED_CHARGE_PKR
    tariff: tuple[TariffSlab, ...] = field(default=DEFAULT_TARIFF)

    @classmethod
    def from_env(cls) -> "Settings":
        def _float(name: str, default: float) -> float:
            raw = os.getenv(name)
            if raw is None or raw.strip() == "":
                return default
            try:
                return float(raw)
            except ValueError:
                return default

        base = cls()
        return cls(
            currency=os.getenv("FLOWGUARD_CURRENCY", base.currency),
            min_days=int(_float("FLOWGUARD_MIN_DAYS", base.min_days)),
            anomaly_z=_float("FLOWGUARD_ANOMALY_Z", base.anomaly_z),
            sustained_ratio=_float(
                "FLOWGUARD_SUSTAINED_RATIO", base.sustained_ratio
            ),
            fixed_charge_pkr=_float(
                "FLOWGUARD_FIXED_CHARGE_PKR", base.fixed_charge_pkr
            ),
        )
