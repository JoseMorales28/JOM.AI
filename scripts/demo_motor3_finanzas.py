"""Demo del Motor 3 — Finanzas y reportes en la app, con los datos simulados de ``tests/mocks``.

Ejecuta:  python scripts/demo_motor3_finanzas.py
"""

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]


MONTH_NAMES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
               "septiembre", "octubre", "noviembre", "diciembre")
CATEGORY_LABELS = {
    "housing": "Vivienda", "utilities": "Servicios", "groceries": "Mercado", "dining": "Restaurantes",
    "transport": "Transporte", "health": "Salud", "education": "Educación",
    "entertainment": "Entretenimiento", "subscriptions": "Suscripciones", "shopping": "Compras",
    "debt": "Deudas", "savings_investment": "Ahorro e inversión", "income": "Ingresos",
    "other": "Otros",
}
NATURE_LABELS = {"fixed": "Fijo", "variable": "Variable", "recurring": "Recurrente",
                 "extraordinary": "Extraordinario"}
RATE_LABELS = {"bcv": "BCV", "binance_p2p": "Binance P2P", "parallel": "Paralelo"}


def fmt(amount) -> str:
    """Formato es-VE: 1.500,00."""
    return f"{amount:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def title(text: str) -> None:
    print(f"\n{'=' * 72}\n{text}\n{'=' * 72}")


def main() -> None:
    # Importes tras ajustar sys.path para poder ejecutar el script sin instalar el paquete.
    from jomai.core.models import DailyContext, RateSource
    from jomai.engines.finance import classify_transactions, summarize_month
    from tests.mocks import factories as f

    user = f.make_user()
    ctx = DailyContext(user=user, today=date(2026, 12, 1), now=f.local(2026, 12, 1, 8))
    history, rates, budgets = f.make_finance_history(user), f.make_exchange_rates(), f.make_budgets(user)

    title("1) Clasificación de noviembre 2026")
    classified = classify_transactions(ctx, history, rates)
    for tx in classified.data:
        if tx.occurred_at.month != 11:
            continue
        category = CATEGORY_LABELS[tx.category] if tx.category else "—"
        nature = NATURE_LABELS[tx.nature] if tx.nature else "—"
        print(f"  {tx.occurred_at:%d/%m}  {tx.description:<28} {fmt(tx.amount.amount):>10} "
              f"{tx.amount.currency:<4} → {category:<14} {nature:<15} "
              f"({tx.classification_confidence:.2f})")

    for source in (RateSource.BCV, RateSource.PARALLEL):
        title(f"2) Resumen de noviembre a tasa {RATE_LABELS[source]}")
        result = summarize_month(ctx, classified.data, budgets, rates, "2026-11", source=source)
        s = result.data
        print(f"  Ingresos {fmt(s.total_income.amount)} USD · Gastos "
              f"{fmt(s.total_expenses.amount)} USD")
        for row in s.by_category:
            limit = f" / presupuesto {fmt(row.budget_limit.amount)}" if row.budget_limit else ""
            print(f"    - {CATEGORY_LABELS[row.category]:<14} {fmt(row.total.amount):>10}{limit}")
        for sig in result.signals:
            print(f"  ⚠ {sig.type.value} (severidad {sig.severity}): {sig.payload}")

    title("3) Señales del clasificador")
    for sig in classified.signals:
        print(f"  ⚠ {sig.type.value} (severidad {sig.severity}): {sig.payload}")


if __name__ == "__main__":
    main()
