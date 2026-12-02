"""Reportes en la app: Ejecutivo, Detallado y Comparativo (Motor 3).

Cada reporte clasifica con ``classify_transactions``, resume con ``summarize_month`` y entrega su
modelo ya calculado, para que la pantalla de Finanzas solo lo muestre. No genera archivos ni
emite señales (las emiten el clasificador y el resumen).
Ver ``docs/superpowers/specs/2026-12-02-motor3-reportes-app-design.md``.
"""

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def shift_period(period: str, months: int) -> str:
    """Desplaza un periodo ``YYYY-MM`` ``months`` meses (negativo = hacia atrás)."""
    year, month = (int(p) for p in period.split("-"))
    index = year * 12 + month - 1 + months
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def _q(value: Decimal) -> Decimal:
    """Dinero a 2 decimales (ROUND_HALF_UP)."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _frac(value: Decimal | float) -> float:
    """Fracción (cambios, tasa de ahorro) a 4 decimales."""
    return float(Decimal(str(value)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
