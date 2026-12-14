"""FlowGuard — household water leak detection from daily meter readings."""

from flowguard.data import Reading, generate_household, parse_csv_file
from flowguard.service import FlowGuard, WaterReport

__version__ = "0.1.0"
__all__ = [
    "FlowGuard",
    "Reading",
    "WaterReport",
    "generate_household",
    "parse_csv_file",
    "__version__",
]
