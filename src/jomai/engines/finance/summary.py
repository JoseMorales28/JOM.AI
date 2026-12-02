"""Resumen mensual con presupuestos (Motor 3).

Convierte cada transacción del periodo a la moneda pedida con la tasa de su fecha y la
fuente elegida (o la preferida del usuario). Las transferencias no cuentan como gasto.
Ver ``docs/superpowers/specs/2026-12-01-motor3-finanzas-design.md`` §5.3.
"""

import calendar
from datetime import date
from decimal import Decimal
from zoneinfo import ZoneInfo

from jomai.core.models import (
    Budget,
    CategoryTotal,
    DailyContext,
    EngineName,
    EngineResult,
    ExchangeRate,
    ExpenseCategory,
    ExpenseNature,
    Money,
    MonthlySummary,
    RateSource,
    Signal,
    SignalType,
    Transaction,
    TransactionDirection,
)

from .._common import make_signal
from .rates import RateTable

ZERO = Decimal("0.00")


def period_of(moment_date: date) -> str:
    return f"{moment_date.year:04d}-{moment_date.month:02d}"


def last_day(period: str) -> date:
    year, month = (int(p) for p in period.split("-"))
    return date(year, month, calendar.monthrange(year, month)[1])


def summarize_month(
    ctx: DailyContext,
    transactions: list[Transaction],
    budgets: list[Budget],
    rates: list[ExchangeRate],
    period: str,
    currency: str = "USD",
    source: RateSource | None = None,
) -> EngineResult[MonthlySummary]:
    """Totales del mes, desglose por categoría y naturaleza, y alertas de presupuesto."""
    source = source or ctx.user.regional.preferred_rate_source
    tz = ZoneInfo(ctx.user.regional.timezone)
    table = RateTable(rates)
    warnings: list[str] = []

    income = ZERO
    by_category: dict[ExpenseCategory, list[Decimal]] = {}
    by_nature: dict[ExpenseNature, Decimal] = {}
    no_rate = unclassified = 0
    for tx in transactions:
        day = tx.occurred_at.astimezone(tz).date()
        if period_of(day) != period or tx.direction == TransactionDirection.TRANSFER:
            continue
        converted = table.convert(tx.amount, currency, day, source)
        if converted is None:
            no_rate += 1
            continue
        if tx.direction == TransactionDirection.INCOME:
            income += converted.amount
            continue
        if tx.category is None:
            unclassified += 1
        by_category.setdefault(tx.category or ExpenseCategory.OTHER, []).append(converted.amount)
        if tx.nature is not None:
            by_nature[tx.nature] = by_nature.get(tx.nature, ZERO) + converted.amount
    if no_rate:
        warnings.append(f"{no_rate} transacción(es) excluidas por no tener tasa de cambio "
                        f"{source.value} disponible.")
    if unclassified:
        warnings.append(f"{unclassified} gasto(s) sin clasificar se agrupan en «other».")

    limits: dict[ExpenseCategory, tuple[Budget, Money]] = {}
    for budget in budgets:
        if budget.month != period:
            continue
        limit = table.convert(budget.limit, currency, last_day(period), source)
        if limit is None:
            warnings.append(f"Presupuesto de {budget.category.value} sin tasa de cambio; "
                            "no se compara.")
            continue
        limits[budget.category] = (budget, limit)

    rows: list[CategoryTotal] = []
    signals: list[Signal] = []
    for category, amounts in by_category.items():
        total = Money(amount=sum(amounts, ZERO), currency=currency)
        budget, limit = limits.get(category, (None, None))
        rows.append(CategoryTotal(category=category, total=total,
                                  transaction_count=len(amounts), budget_limit=limit))
        if budget and limit and limit.amount > 0 and total.amount > limit.amount:
            overrun = total.amount / limit.amount - 1
            signals.append(make_signal(
                ctx, EngineName.FINANCE, SignalType.BUDGET_OVERRUN,
                float(min(Decimal(1), Decimal("0.5") + overrun).quantize(Decimal("0.0001"))),
                [budget.id],
                {"category": category.value, "period": period, "spent": str(total.amount),
                 "limit": str(limit.amount), "currency": currency, "rate_source": source.value},
                key=f"{source.value}:{currency}",
            ))
    # Presupuestos sin gasto también se muestran (0 % usado).
    for category, (_, limit) in limits.items():
        if category not in by_category:
            rows.append(CategoryTotal(category=category, total=Money(amount=ZERO, currency=currency),
                                      transaction_count=0, budget_limit=limit))
    rows.sort(key=lambda r: (-r.total.amount, r.category.value))
    signals.sort(key=lambda s: s.payload["category"])

    summary = MonthlySummary(
        user_id=ctx.user.id,
        period=period,
        total_income=Money(amount=income, currency=currency),
        total_expenses=Money(amount=sum((r.total.amount for r in rows), ZERO), currency=currency),
        by_category=rows,
        by_nature={n: Money(amount=v, currency=currency) for n, v in sorted(by_nature.items())},
        rate_source=source,
    )
    return EngineResult[MonthlySummary](
        engine=EngineName.FINANCE, user_id=ctx.user.id, data=summary, signals=signals,
        warnings=warnings,
    )
