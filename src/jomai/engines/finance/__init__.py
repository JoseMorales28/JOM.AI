"""Motor 3 — Finanzas: tasas de cambio, clasificación, resumen mensual y reportes en la app. Paso 4."""

from .classifier import classify_transactions
from .rates import RateTable
from .summary import summarize_month

__all__ = [
    "RateTable",
    "classify_transactions",
    "summarize_month",
]
