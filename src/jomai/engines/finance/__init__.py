"""Motor 3 — Finanzas: tasas de cambio, clasificación, resumen mensual y reportes en la app. Paso 4."""

from .classifier import classify_transactions
from .rates import RateTable
from .reports import (
    build_comparison_report,
    build_detailed_report,
    build_executive_report,
    build_report,
)
from .summary import summarize_month

__all__ = [
    "RateTable",
    "build_comparison_report",
    "build_detailed_report",
    "build_executive_report",
    "build_report",
    "classify_transactions",
    "summarize_month",
]
