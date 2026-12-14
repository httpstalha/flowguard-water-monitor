from datetime import date, timedelta

import pytest

from flowguard.data import Reading, generate_household
from flowguard.service import FlowGuard


@pytest.fixture(scope="session")
def guard() -> FlowGuard:
    return FlowGuard()


@pytest.fixture()
def normal_readings() -> list[Reading]:
    return generate_household("normal", seed=101, household_size=4)


@pytest.fixture()
def leak_readings() -> list[Reading]:
    return generate_household("leak", seed=202, household_size=5)


def flat_readings(
    litres: float = 500.0, days: int = 60, start: date = date(2026, 9, 1)
) -> list[Reading]:
    """Perfectly flat series (2026-09-01 is a Tuesday)."""
    return [
        Reading(start + timedelta(days=i), litres) for i in range(days)
    ]
