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
    CategoryChange,
    ComparisonReport,
    DailyContext,
    DetailedReport,
    EngineName,
    EngineResult,
    ExchangeRate,
    ExecutiveReport,
    ExpenseCategory,
    ExpenseNature,
    Money,
    MonthlySummary,
    MonthPoint,
    RateSource,
    ReportAlert,
    ReportAlertKind,
    ReportGrouping,
    ReportLine,
    ReportRequest,
    ReportType,
    SignalType,
    Transaction,
    TransactionDirection,
    TransactionGroup,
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


# ---------------------------------------------------------------------------
# Detallado
# ---------------------------------------------------------------------------


def build_detailed_report(
    ctx: DailyContext, request: ReportRequest, transactions: list[Transaction],
    budgets: list[Budget], rates: list[ExchangeRate],
) -> EngineResult[DetailedReport]:
    """Gastos del mes agrupados por categoría, comercio o día, con monto original y convertido."""
    source, classified, warnings = _prepare(ctx, request, transactions, rates)
    cur, period, group_by = request.currency, request.period, request.group_by
    summary = _summarize(ctx, request, classified.data, budgets, rates, period, source,
                         warnings).data
    limits = {c.category: c.budget_limit for c in summary.by_category}
    table = RateTable(rates)

    groups: dict[str, list[ReportLine]] = {}
    for tx in _period_expenses(ctx, classified.data, period):
        if request.nature_filter is not None and tx.nature != request.nature_filter:
            continue
        day = _local_day(ctx, tx)
        converted = table.convert(tx.amount, cur, day, source)
        if converted is None:
            continue  # el aviso de tasa ya lo da summarize_month
        if group_by == ReportGrouping.CATEGORY:
            key = (tx.category or ExpenseCategory.OTHER).value
        elif group_by == ReportGrouping.MERCHANT:
            key = tx.merchant or tx.description
        else:
            key = day.isoformat()
        groups.setdefault(key, []).append(
            ReportLine(transaction=tx, amount=_money(converted.amount, cur)))

    built = [
        TransactionGroup(
            key=key, total=_money(sum((line.amount.amount for line in lines), Decimal(0)), cur),
            transaction_count=len(lines), lines=lines,
            budget_limit=limits.get(ExpenseCategory(key))
            if group_by == ReportGrouping.CATEGORY else None)
        for key, lines in groups.items()
    ]
    if group_by == ReportGrouping.DATE:
        built.sort(key=lambda g: g.key)
    elif group_by == ReportGrouping.CATEGORY:
        built.sort(key=lambda g: (-g.total.amount, _CATEGORY_RANK[ExpenseCategory(g.key)]))
    else:
        built.sort(key=lambda g: (-g.total.amount, g.key))

    report = DetailedReport(
        user_id=ctx.user.id, period=period, currency=cur, rate_source=source,
        group_by=group_by, nature_filter=request.nature_filter,
        total=_money(sum((g.total.amount for g in built), Decimal(0)), cur),
        transaction_count=sum(g.transaction_count for g in built), groups=built,
    )
    return _result(ctx, report, warnings)


# ---------------------------------------------------------------------------
# Comparativo
# ---------------------------------------------------------------------------


def _point(summary: MonthlySummary, currency: str) -> MonthPoint:
    return MonthPoint(
        period=summary.period, total_expenses=_money(summary.total_expenses.amount, currency),
        by_nature={n: _money(summary.by_nature[n].amount if n in summary.by_nature
                             else Decimal(0), currency) for n in ExpenseNature})


def _spent_by_category(summary: MonthlySummary) -> dict[ExpenseCategory, Decimal]:
    return {c.category: c.total.amount for c in summary.by_category if c.total.amount > 0}


def build_comparison_report(
    ctx: DailyContext, request: ReportRequest, transactions: list[Transaction],
    budgets: list[Budget], rates: list[ExchangeRate],
) -> EngineResult[ComparisonReport]:
    """El mes frente a la media de los ``compare_with_months`` meses anteriores con gasto."""
    source, classified, warnings = _prepare(ctx, request, transactions, rates)
    cur, period = request.currency, request.period
    current = _summarize(ctx, request, classified.data, budgets, rates, period, source,
                         warnings).data

    used: list[MonthlySummary] = []
    for k in range(request.compare_with_months, 0, -1):
        month = shift_period(period, -k)
        summary = _summarize(ctx, request, classified.data, budgets, rates, month, source,
                             warnings).data
        if summary.total_expenses.amount > 0:
            used.append(summary)
        else:
            warnings.append(f"Sin gastos en {month}: no entra en la comparación.")
    if not used:
        warnings.append("No hay meses anteriores con datos para comparar.")

    now_total = current.total_expenses.amount
    average = (sum((m.total_expenses.amount for m in used), Decimal(0)) / len(used)
               if used else None)
    now_by_cat = _spent_by_category(current)
    before = [_spent_by_category(m) for m in used]
    categories = set(now_by_cat).union(*before)
    changes: list[CategoryChange] = []
    for category in categories:
        avg = (sum((m.get(category, Decimal(0)) for m in before), Decimal(0)) / len(before)
               if before else Decimal(0))
        now = now_by_cat.get(category, Decimal(0))
        changes.append(CategoryChange(
            category=category, current=_money(now, cur), average_previous=_money(avg, cur),
            change=_money(now - _q(avg), cur)))
    changes.sort(key=lambda c: (-abs(c.change.amount), _CATEGORY_RANK[c.category]))

    report = ComparisonReport(
        user_id=ctx.user.id, period=period, currency=cur, rate_source=source,
        compared_months=[m.period for m in used], current_total=_money(now_total, cur),
        average_previous_total=_money(average, cur) if average is not None else None,
        total_change=_change(now_total, average) if average is not None else None,
        series=[_point(m, cur) for m in [*used, current]],
        by_category=changes, biggest_change=changes[0] if used and changes else None,
    )
    return _result(ctx, report, warnings)


# ---------------------------------------------------------------------------
# Despachador
# ---------------------------------------------------------------------------

_BUILDERS = {
    ReportType.EXECUTIVE: build_executive_report,
    ReportType.DETAILED: build_detailed_report,
    ReportType.MONTHLY_COMPARISON: build_comparison_report,
}


def build_report(
    ctx: DailyContext, request: ReportRequest, transactions: list[Transaction],
    budgets: list[Budget], rates: list[ExchangeRate],
) -> EngineResult[ExecutiveReport | DetailedReport | ComparisonReport]:
    """Construye el reporte que pide ``request.report_type``."""
    return _BUILDERS[request.report_type](ctx, request, transactions, budgets, rates)
