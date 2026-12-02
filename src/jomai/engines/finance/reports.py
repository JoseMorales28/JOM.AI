"""Reportes en la app: Ejecutivo, Detallado y Comparativo (Motor 3).

Cada reporte clasifica con ``classify_transactions``, resume con ``summarize_month`` y entrega su
modelo ya calculado, para que la pantalla de Finanzas solo lo muestre. No genera archivos ni
emite señales (las emiten el clasificador y el resumen).
Ver ``docs/superpowers/specs/2026-12-02-motor3-reportes-app-design.md``.
"""

from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from jomai.core.models import (
    Budget,
    DailyContext,
    EngineName,
    EngineResult,
    ExchangeRate,
    ExecutiveReport,
    ExpenseCategory,
    ExpenseNature,
    Money,
    MonthlySummary,
    RateSource,
    ReportAlert,
    ReportAlertKind,
    ReportRequest,
    SignalType,
    Transaction,
    TransactionDirection,
)

from .classifier import classify_transactions
from .rates import RateTable
from .summary import period_of, summarize_month

CENT = Decimal("0.01")
NO_SIGNAL_SEVERITY = 0.5
"""Severidad de un gasto extraordinario sin señal del clasificador (p. ej. marcado a mano)."""
_CATEGORY_RANK = {c: i for i, c in enumerate(ExpenseCategory)}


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


def _money(amount: Decimal, currency: str) -> Money:
    return Money(amount=_q(Decimal(amount)), currency=currency)


def _change(now: Decimal, before: Decimal) -> float | None:
    return _frac((now - before) / before) if before else None


def _check_user(ctx: DailyContext, request: ReportRequest) -> None:
    if request.user_id != ctx.user.id:
        raise ValueError("La petición de reporte pertenece a otro usuario.")


def _prepare(
    ctx: DailyContext, request: ReportRequest, transactions: list[Transaction],
    rates: list[ExchangeRate],
) -> tuple[RateSource, EngineResult[list[Transaction]], list[str]]:
    """Valida la petición, elige la tasa y clasifica. Devuelve (fuente, clasificación, warnings)."""
    _check_user(ctx, request)
    source = request.rate_source or ctx.user.regional.preferred_rate_source
    classified = classify_transactions(ctx, transactions, rates)
    return source, classified, list(classified.warnings)


def _summarize(
    ctx: DailyContext, request: ReportRequest, classified: list[Transaction],
    budgets: list[Budget], rates: list[ExchangeRate], period: str, source: RateSource,
    warnings: list[str],
) -> EngineResult[MonthlySummary]:
    result = summarize_month(ctx, classified, budgets, rates, period, request.currency, source)
    warnings.extend(result.warnings)
    return result


def _period_expenses(ctx: DailyContext, transactions: list[Transaction], period: str
                     ) -> list[Transaction]:
    """Gastos del periodo (hora local del usuario), en orden (fecha, descripción, id)."""
    tz = ZoneInfo(ctx.user.regional.timezone)
    out = [t for t in transactions if t.direction == TransactionDirection.EXPENSE
           and period_of(t.occurred_at.astimezone(tz).date()) == period]
    return sorted(out, key=lambda t: (t.occurred_at, t.description, str(t.id)))


def _local_day(ctx: DailyContext, tx: Transaction):
    return tx.occurred_at.astimezone(ZoneInfo(ctx.user.regional.timezone)).date()


def _result(ctx: DailyContext, data, warnings: list[str]) -> EngineResult:
    return EngineResult[type(data)](engine=EngineName.FINANCE, user_id=ctx.user.id, data=data,
                                    warnings=list(dict.fromkeys(warnings)))


# ---------------------------------------------------------------------------
# Ejecutivo
# ---------------------------------------------------------------------------


def build_executive_report(
    ctx: DailyContext, request: ReportRequest, transactions: list[Transaction],
    budgets: list[Budget], rates: list[ExchangeRate],
) -> EngineResult[ExecutiveReport]:
    """KPIs del mes, gasto por naturaleza, 3 categorías principales y alertas."""
    source, classified, warnings = _prepare(ctx, request, transactions, rates)
    cur, period = request.currency, request.period
    current = _summarize(ctx, request, classified.data, budgets, rates, period, source, warnings)
    previous = _summarize(ctx, request, classified.data, budgets, rates,
                          shift_period(period, -1), source, warnings).data
    s = current.data
    income, expenses = s.total_income.amount, s.total_expenses.amount
    savings = income - expenses

    budget_alerts: list[tuple[Decimal, ReportAlert]] = []
    for sig in current.signals:
        if sig.type != SignalType.BUDGET_OVERRUN:
            continue
        spent, limit = Decimal(sig.payload["spent"]), Decimal(sig.payload["limit"])
        category = ExpenseCategory(sig.payload["category"])
        budget_alerts.append((spent / limit, ReportAlert(
            kind=ReportAlertKind.BUDGET_OVERRUN, category=category, amount=_money(spent, cur),
            limit=_money(limit, cur), severity=sig.severity)))
    budget_alerts.sort(key=lambda x: (-x[0], _CATEGORY_RANK[x[1].category]))

    severities = {eid: sig.severity for sig in classified.signals
                  if sig.type == SignalType.UNUSUAL_EXPENSE for eid in sig.related_entity_ids}
    table = RateTable(rates)
    unusual: list[ReportAlert] = []
    for tx in _period_expenses(ctx, classified.data, period):
        if tx.nature != ExpenseNature.EXTRAORDINARY:
            continue
        converted = table.convert(tx.amount, cur, _local_day(ctx, tx), source)
        if converted is None:
            continue  # el aviso de tasa ya lo da summarize_month
        unusual.append(ReportAlert(
            kind=ReportAlertKind.UNUSUAL_EXPENSE, category=tx.category or ExpenseCategory.OTHER,
            amount=_money(converted.amount, cur), transaction=tx,
            severity=severities.get(tx.id, NO_SIGNAL_SEVERITY)))
    unusual.sort(key=lambda a: -a.amount.amount)  # estable: conserva el orden cronológico

    report = ExecutiveReport(
        user_id=ctx.user.id, period=period, currency=cur, rate_source=source,
        total_income=_money(income, cur), total_expenses=_money(expenses, cur),
        savings=_money(savings, cur),
        savings_rate=_frac(savings / income) if income else None,
        income_change=_change(income, previous.total_income.amount),
        expense_change=_change(expenses, previous.total_expenses.amount),
        by_nature={n: _money(s.by_nature[n].amount if n in s.by_nature else Decimal(0), cur)
                   for n in ExpenseNature},
        top_categories=[c for c in s.by_category if c.total.amount > 0][:3],
        alerts=[a for _, a in budget_alerts] + unusual,
    )
    return _result(ctx, report, warnings)
