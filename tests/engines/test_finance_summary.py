"""Pruebas del Motor 3 — resumen mensual y presupuestos."""

from datetime import date
from decimal import Decimal

import pytest

from jomai.core.models import (
    Budget,
    DailyContext,
    ExpenseCategory,
    ExpenseNature,
    Money,
    RateSource,
    SignalType,
)
from jomai.engines.finance import classify_transactions, summarize_month
from tests.mocks import factories as f

C, N = ExpenseCategory, ExpenseNature


def usd(amount: str) -> Money:
    return Money(amount=Decimal(amount))


@pytest.fixture
def ctx(user):
    return DailyContext(user=user, today=date(2026, 12, 1), now=f.local(2026, 12, 1, 8))


@pytest.fixture
def rates():
    return f.make_exchange_rates()


@pytest.fixture
def classified(ctx, user, rates):
    return classify_transactions(ctx, f.make_finance_history(user), rates).data


def test_november_at_bcv(ctx, user, classified, rates):
    result = summarize_month(ctx, classified, f.make_budgets(user), rates, "2026-11")
    s = result.data
    assert (s.total_income, s.total_expenses) == (usd("1500.00"), usd("917.29"))
    assert s.by_nature == {N.FIXED: usd("410.00"), N.VARIABLE: usd("145.30"),
                           N.RECURRING: usd("61.99"), N.EXTRAORDINARY: usd("300.00")}
    assert [(c.category, c.total) for c in s.by_category] == [
        (C.GROCERIES, usd("430.30")), (C.HOUSING, usd("390.00")), (C.DINING, usd("52.00")),
        (C.UTILITIES, usd("20.00")), (C.TRANSPORT, usd("15.00")),
        (C.SUBSCRIPTIONS, usd("9.99"))]
    groceries = s.by_category[0]
    assert groceries.transaction_count == 3 and groceries.budget_limit == usd("300.00")
    assert s.rate_source == RateSource.BCV  # preferencia del usuario


def test_budget_overrun_only_groceries(ctx, user, classified, rates):
    result = summarize_month(ctx, classified, f.make_budgets(user), rates, "2026-11")
    [signal] = [s for s in result.signals if s.type == SignalType.BUDGET_OVERRUN]
    assert signal.payload["category"] == "groceries"
    assert signal.severity == pytest.approx(0.9343, abs=1e-4)


def test_parallel_rate(ctx, classified, rates):
    s = summarize_month(ctx, classified, [], rates, "2026-11", source=RateSource.PARALLEL).data
    assert s.total_expenses == usd("886.13")
    assert s.rate_source == RateSource.PARALLEL


def test_budget_in_ves_is_converted(ctx, user, classified, rates):
    dining = Budget(user_id=user.id, month="2026-11", category=C.DINING,
                    limit=Money(amount=Decimal(11000), currency="VES"))  # /230 = 47.83 USD
    result = summarize_month(ctx, classified, [dining], rates, "2026-11")
    row = next(c for c in result.data.by_category if c.category == C.DINING)
    assert row.budget_limit == usd("47.83")
    assert [s.payload["category"] for s in result.signals] == ["dining"]


def test_other_months_and_transfers_excluded(ctx, classified, rates):
    s = summarize_month(ctx, classified, [], rates, "2026-10").data
    assert s.total_income == usd("1500.00")
    assert s.total_expenses == usd("613.69")  # 350+40+95.10+9.99+20+48.60+12+38


def test_missing_rate_excluded_with_warning(ctx, classified):
    result = summarize_month(ctx, classified, [], [], "2026-11")
    # Sin tasas solo cuentan los montos en USD: 350+70.30+9.99+300+52
    assert result.data.total_expenses == usd("782.29")
    assert any("4 transacción(es)" in w for w in result.warnings)


def test_empty_month(ctx, classified, rates):
    result = summarize_month(ctx, classified, [], rates, "2026-08")
    s = result.data
    assert (s.total_income, s.total_expenses, s.by_category, s.by_nature) == (
        usd("0.00"), usd("0.00"), [], {})
    assert result.signals == []


def test_unclassified_goes_to_other(ctx, user, rates):
    raw = f.make_finance_history(user)
    result = summarize_month(ctx, raw, [], rates, "2026-11")
    assert [c.category for c in result.data.by_category] == [C.OTHER]
    assert any("sin clasificar" in w for w in result.warnings)


def test_budget_without_spending_is_listed(ctx, user, classified, rates):
    health = Budget(user_id=user.id, month="2026-11", category=C.HEALTH, limit=usd("50"))
    s = summarize_month(ctx, classified, [health], rates, "2026-11").data
    row = next(c for c in s.by_category if c.category == C.HEALTH)
    assert (row.total, row.transaction_count, row.budget_limit) == (usd("0.00"), 0, usd("50.00"))
    assert s.total_expenses == usd("917.29")


def test_signals_differ_by_rate_source(ctx, user, classified, rates):
    budgets = f.make_budgets(user)
    a = summarize_month(ctx, classified, budgets, rates, "2026-11").signals
    b = summarize_month(ctx, classified, budgets, rates, "2026-11",
                        source=RateSource.PARALLEL).signals
    assert a[0].id != b[0].id
