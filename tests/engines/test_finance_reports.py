"""Pruebas del Motor 3 — reportes en la app (Ejecutivo / Detallado / Comparativo)."""

import uuid
from datetime import date
from decimal import Decimal as D

import pytest
from pydantic import BaseModel

from jomai.core.models import (
    DailyContext,
    ExpenseCategory,
    ExpenseNature,
    Money,
    RateSource,
    ReportRequest,
    ReportType,
    SignalType,
    Transaction,
)
from jomai.engines.finance.reports import build_executive_report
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
