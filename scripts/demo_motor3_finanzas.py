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
    from jomai.core.models import DailyContext, RateSource, ReportRequest, ReportType
    from jomai.engines.finance import (
        build_comparison_report,
        build_detailed_report,
        build_executive_report,
        classify_transactions,
        summarize_month,
    )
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


    def request(report_type: ReportType) -> ReportRequest:
        return ReportRequest(user_id=user.id, report_type=report_type, period="2026-11")

    def pct(value: float | None) -> str:
        return "—" if value is None else f"{value * 100:+.1f} %".replace(".", ",")

    title("4) Reportes en la app — Ejecutivo (noviembre 2026)")
    ex = build_executive_report(ctx, request(ReportType.EXECUTIVE), history, budgets, rates).data
    rate = "—" if ex.savings_rate is None else f"{ex.savings_rate * 100:.1f} %".replace(".", ",")
    print(f"  Ahorro {fmt(ex.savings.amount)} {ex.currency} ({rate} de lo que entró)"
          f" · tasa {RATE_LABELS[ex.rate_source]}")
    print(f"  Ingresos {fmt(ex.total_income.amount)} ({pct(ex.income_change)} vs. mes anterior)  "
          f"Gastos {fmt(ex.total_expenses.amount)} ({pct(ex.expense_change)})")
    print("  Tipo de gasto: " + " · ".join(
        f"{NATURE_LABELS[n]} {fmt(m.amount)}" for n, m in ex.by_nature.items()))
    for row in ex.top_categories:
        limit = f" de {fmt(row.budget_limit.amount)}" if row.budget_limit else ""
        print(f"    - {CATEGORY_LABELS[row.category]:<14} {fmt(row.total.amount):>10}{limit}")
    for alert in ex.alerts:
        what = (f"{CATEGORY_LABELS[alert.category]}: {fmt(alert.amount.amount)} de "
                f"{fmt(alert.limit.amount)}" if alert.limit
                else f"{alert.transaction.description}: {fmt(alert.amount.amount)}")
        print(f"  ⚠ {alert.kind.value} (severidad {alert.severity}) {what}")

    title("5) Reportes en la app — Detallado por categoría")
    det = build_detailed_report(ctx, request(ReportType.DETAILED), history, budgets, rates).data
    for group in det.groups:
        limit = f" · presupuesto {fmt(group.budget_limit.amount)}" if group.budget_limit else ""
        print(f"  {CATEGORY_LABELS[group.key]:<14} {fmt(group.total.amount):>10} "
              f"({group.transaction_count} mov.){limit}")
        for line in group.lines:
            tx = line.transaction
            original = (f" ({fmt(tx.amount.amount)} {tx.amount.currency})"
                        if tx.amount.currency != det.currency else "")
            print(f"      {tx.occurred_at:%d/%m} {tx.description:<26} {fmt(line.amount.amount):>9}"
                  f"{original}  [{NATURE_LABELS[tx.nature]}]")

    title("6) Reportes en la app — Comparativo")
    cmp_ = build_comparison_report(ctx, request(ReportType.MONTHLY_COMPARISON), history, budgets,
                                   rates)
    c = cmp_.data
    average = fmt(c.average_previous_total.amount) if c.average_previous_total else "—"
    print(f"  {pct(c.total_change)}: {fmt(c.current_total.amount)} frente a un promedio de "
          f"{average} ({', '.join(c.compared_months)})")
    print("  Serie: " + " · ".join(f"{p.period} {fmt(p.total_expenses.amount)}" for p in c.series))
    for change in c.by_category:
        print(f"    - {CATEGORY_LABELS[change.category]:<14} {fmt(change.current.amount):>9} vs "
              f"{fmt(change.average_previous.amount):>9}  {fmt(change.change.amount):>9}")
    for warning in cmp_.warnings:
        print(f"  ℹ {warning}")


if __name__ == "__main__":
    main()
