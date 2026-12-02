"""Pruebas del Motor 3 — reportes en la app (Ejecutivo / Detallado / Comparativo)."""

import uuid
from datetime import date
from decimal import Decimal as D

import pytest
from pydantic import BaseModel

from jomai.core.models import (
    ComparisonReport,
    DailyContext,
    DetailedReport,
    ExecutiveReport,
    ExpenseCategory,
    ExpenseNature,
    Money,
    RateSource,
    ReportGrouping,
    ReportRequest,
    ReportType,
    SignalType,
    Transaction,
)
from jomai.engines.finance import (
    build_comparison_report,
    build_detailed_report,
    build_executive_report,
    build_report,
)
from tests.mocks import factories as f


@pytest.fixture
def ctx(user):
    return DailyContext(user=user, today=date(2026, 12, 1), now=f.local(2026, 12, 1, 8))


def _run(builder, ctx, user, extra: list[Transaction] | None = None, history=None, **kw):
    kw.setdefault("period", "2026-11")
    request = ReportRequest(user_id=user.id, **kw)
    history = [*(history or f.make_finance_history(user)), *(extra or [])]
    return builder(ctx, request, history, f.make_budgets(user), f.make_exchange_rates())


def _all_money(model) -> list[Money]:
    """Todos los ``Money`` anidados en un reporte (sin entrar en las transacciones originales)."""
    found: list[Money] = []

    def walk(value):
        if isinstance(value, Money):
            found.append(value)
        elif isinstance(value, Transaction):
            return
        elif isinstance(value, dict):
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
        elif isinstance(value, BaseModel):
            for name in type(value).model_fields:
                walk(getattr(value, name))

    walk(model)
    return found


# --- Ejecutivo ---------------------------------------------------------------


def test_executive_november(ctx, user):
    r = _run(build_executive_report, ctx, user, report_type=ReportType.EXECUTIVE).data
    assert (r.total_income.amount, r.total_expenses.amount, r.savings.amount) == (
        D("1500.00"), D("917.29"), D("582.71"))
    assert r.savings_rate == 0.3885 and r.income_change == 0.0 and r.expense_change == 0.4947
    assert {n: m.amount for n, m in r.by_nature.items()} == {
        ExpenseNature.FIXED: D("410.00"), ExpenseNature.VARIABLE: D("145.30"),
        ExpenseNature.RECURRING: D("61.99"), ExpenseNature.EXTRAORDINARY: D("300.00")}
    assert [c.category for c in r.top_categories] == [
        ExpenseCategory.GROCERIES, ExpenseCategory.HOUSING, ExpenseCategory.DINING]
    budget, unusual = r.alerts
    assert (budget.kind, budget.category, budget.amount.amount, budget.limit.amount,
            budget.severity) == (SignalType.BUDGET_OVERRUN, ExpenseCategory.GROCERIES,
                                 D("430.30"), D("300.00"), 0.9343)
    assert (unusual.kind, unusual.amount.amount, unusual.transaction.description,
            unusual.severity) == (SignalType.UNUSUAL_EXPENSE, D("300.00"), "Supermercado Gama",
                                  0.5634)
    assert unusual.category == ExpenseCategory.GROCERIES and unusual.limit is None
    assert (r.currency, r.rate_source) == ("USD", RateSource.BCV)


def test_executive_emits_no_signals_and_is_deterministic(ctx, user):
    history = f.make_finance_history(user)  # mismas entradas (los ids se generan al crearlas)
    a = _run(build_executive_report, ctx, user, history=history, report_type=ReportType.EXECUTIVE)
    b = _run(build_executive_report, ctx, user, history=history, report_type=ReportType.EXECUTIVE)
    assert a.signals == [] and b.signals == []
    assert a.data.model_dump() == b.data.model_dump()


def test_executive_parallel_rate(ctx, user):
    r = _run(build_executive_report, ctx, user, report_type=ReportType.EXECUTIVE,
             rate_source=RateSource.PARALLEL).data
    assert r.total_expenses.amount == D("886.13") and r.rate_source == RateSource.PARALLEL


def test_executive_in_ves(ctx, user):
    r = _run(build_executive_report, ctx, user, report_type=ReportType.EXECUTIVE,
             currency="VES").data
    money = _all_money(r)
    assert money and {m.currency for m in money} == {"VES"}
    assert r.currency == "VES"


def test_executive_currency_without_rate(ctx, user):
    res = _run(build_executive_report, ctx, user, report_type=ReportType.EXECUTIVE,
               currency="COP")
    assert res.data.total_expenses.amount == D("0.00")
    assert res.warnings


def test_executive_empty_month(ctx, user):
    r = _run(build_executive_report, ctx, user, report_type=ReportType.EXECUTIVE,
             period="2026-08").data
    assert (r.total_income.amount, r.total_expenses.amount, r.savings.amount) == (
        D("0.00"), D("0.00"), D("0.00"))
    assert r.savings_rate is None and r.income_change is None and r.expense_change is None
    assert r.top_categories == [] and r.alerts == []
    assert {n: m.amount for n, m in r.by_nature.items()} == {n: D("0.00") for n in ExpenseNature}


def test_manual_extraordinary_alert_severity(ctx, user):
    gift = Transaction(user_id=user.id, occurred_at=f.local(2026, 11, 15, 12),
                       description="Regalo", amount=Money(amount=D(40)),
                       category=ExpenseCategory.SHOPPING, nature=ExpenseNature.EXTRAORDINARY,
                       is_manual_override=True)
    r = _run(build_executive_report, ctx, user, extra=[gift],
             report_type=ReportType.EXECUTIVE).data
    unusual = [a for a in r.alerts if a.kind == SignalType.UNUSUAL_EXPENSE]
    assert [(a.amount.amount, a.severity) for a in unusual] == [(D("300.00"), 0.5634),
                                                                (D("40.00"), 0.5)]
    assert unusual[1].transaction.id == gift.id


def test_wrong_user_raises(ctx, user):
    request = ReportRequest(user_id=uuid.uuid4(), report_type=ReportType.EXECUTIVE,
                            period="2026-11")
    with pytest.raises(ValueError):
        build_executive_report(ctx, request, f.make_finance_history(user), f.make_budgets(user),
                               f.make_exchange_rates())


# --- Detallado ---------------------------------------------------------------


def test_detailed_by_category(ctx, user):
    r = _run(build_detailed_report, ctx, user, report_type=ReportType.DETAILED).data
    assert (r.total.amount, r.transaction_count) == (D("917.29"), 9)
    assert [g.key for g in r.groups] == ["groceries", "housing", "dining", "utilities",
                                         "transport", "subscriptions"]
    groceries = r.groups[0]
    assert (groceries.total.amount, groceries.transaction_count, groceries.budget_limit.amount) == (
        D("430.30"), 3, D("300.00"))
    madeirense = next(line for line in groceries.lines
                      if line.transaction.description == "Compra Central Madeirense")
    assert (madeirense.transaction.amount.amount, madeirense.transaction.amount.currency,
            madeirense.amount.amount) == (D(12600), "VES", D("60.00"))
    assert [line.transaction.occurred_at.day for line in groceries.lines] == [3, 8, 20]
    assert r.groups[1].budget_limit is None  # vivienda no tiene presupuesto


def test_detailed_by_merchant(ctx, user):
    r = _run(build_detailed_report, ctx, user, report_type=ReportType.DETAILED,
             group_by=ReportGrouping.MERCHANT).data
    gama = r.groups[0]
    assert (gama.key, gama.total.amount, len(gama.lines)) == ("Gama", D("370.30"), 2)
    assert "Alquiler noviembre" in [g.key for g in r.groups]  # sin comercio: la descripción
    assert all(g.budget_limit is None for g in r.groups)


def test_detailed_by_date(ctx, user):
    r = _run(build_detailed_report, ctx, user, report_type=ReportType.DETAILED,
             group_by=ReportGrouping.DATE).data
    keys = [g.key for g in r.groups]
    assert keys == sorted(keys) and keys[0] == "2026-11-01"
    first = r.groups[0]
    assert [(line.transaction.description, line.amount.amount) for line in first.lines] == [
        ("Alquiler noviembre", D("350.00"))]
    descriptions = {line.transaction.description for g in r.groups for line in g.lines}
    assert "Transferencia a ahorro" not in descriptions and "Salario noviembre" not in descriptions


def test_detailed_nature_filter(ctx, user):
    r = _run(build_detailed_report, ctx, user, report_type=ReportType.DETAILED,
             nature_filter=ExpenseNature.EXTRAORDINARY).data
    assert (r.total.amount, r.transaction_count, len(r.groups), len(r.groups[0].lines)) == (
        D("300.00"), 1, 1, 1)
    assert r.nature_filter == ExpenseNature.EXTRAORDINARY


def test_detailed_empty_month(ctx, user):
    r = _run(build_detailed_report, ctx, user, report_type=ReportType.DETAILED,
             period="2026-08").data
    assert (r.groups, r.total.amount, r.transaction_count) == ([], D("0.00"), 0)


# --- Comparativo y despachador -----------------------------------------------


def test_comparison_november(ctx, user):
    res = _run(build_comparison_report, ctx, user, report_type=ReportType.MONTHLY_COMPARISON)
    r = res.data
    assert r.compared_months == ["2026-09", "2026-10"]  # agosto sin gasto: omitido
    assert any("2026-08" in w for w in res.warnings)
    assert (r.current_total.amount, r.average_previous_total.amount, r.total_change) == (
        D("917.29"), D("563.04"), 0.6292)
    assert [p.period for p in r.series] == ["2026-09", "2026-10", "2026-11"]
    assert r.series[-1].by_nature[ExpenseNature.EXTRAORDINARY].amount == D("300.00")
    assert [(c.category, c.change.amount) for c in r.by_category[:4]] == [
        (ExpenseCategory.GROCERIES, D("341.55")), (ExpenseCategory.DINING, D("33.00")),
        (ExpenseCategory.SHOPPING, D("-24.30")), (ExpenseCategory.TRANSPORT, D("4.00"))]
    assert [c.category for c in r.by_category[4:]] == [
        ExpenseCategory.HOUSING, ExpenseCategory.UTILITIES, ExpenseCategory.SUBSCRIPTIONS]
    assert r.by_category[0].average_previous.amount == D("88.75")
    assert r.biggest_change == r.by_category[0]


def test_comparison_without_previous_months(ctx, user):
    res = _run(build_comparison_report, ctx, user, report_type=ReportType.MONTHLY_COMPARISON,
               period="2026-09")
    r = res.data
    assert r.compared_months == [] and [p.period for p in r.series] == ["2026-09"]
    assert (r.average_previous_total, r.total_change, r.biggest_change) == (None, None, None)
    assert {c.average_previous.amount for c in r.by_category} == {D("0.00")}
    assert any("anteriores" in w for w in res.warnings)


def test_comparison_crosses_year(ctx, user):
    r = _run(build_comparison_report, ctx, user, report_type=ReportType.MONTHLY_COMPARISON,
             period="2027-01").data
    assert r.compared_months == ["2026-10", "2026-11"]  # diciembre sin datos


def test_build_report_dispatches(ctx, user):
    expected = {ReportType.EXECUTIVE: ExecutiveReport, ReportType.DETAILED: DetailedReport,
                ReportType.MONTHLY_COMPARISON: ComparisonReport}
    for report_type, model in expected.items():
        assert isinstance(_run(build_report, ctx, user, report_type=report_type).data, model)
