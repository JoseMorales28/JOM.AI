"""Pruebas del Motor 3 — clasificación de transacciones."""

from datetime import date

import pytest

from jomai.core.models import (
    DailyContext,
    EngineName,
    ExpenseCategory,
    ExpenseNature,
    SignalType,
)
from jomai.engines.finance import classify_transactions
from tests.mocks import factories as f

C, N = ExpenseCategory, ExpenseNature


@pytest.fixture
def ctx(user):
    return DailyContext(user=user, today=date(2026, 12, 1), now=f.local(2026, 12, 1, 8))


@pytest.fixture
def history(user):
    return f.make_finance_history(user)


@pytest.fixture
def result(ctx, history):
    return classify_transactions(ctx, history, f.make_exchange_rates())


def _find(result, description: str, month: int):
    return next(t for t in result.data
                if t.description == description and t.occurred_at.month == month)


@pytest.mark.parametrize("description, month, category, nature, confidence", [
    ("Alquiler septiembre", 9, C.HOUSING, N.FIXED, 0.64),         # sin historial: ×0.85
    ("Alquiler noviembre", 11, C.HOUSING, N.FIXED, 0.75),
    ("Supermercado Gama", 11, C.GROCERIES, N.VARIABLE, 0.9),      # 70.30 vs mediana 88.75
    ("Pago condominio", 11, C.HOUSING, N.FIXED, 0.75),           # 40 USD cada mes
    ("Netflix", 11, C.SUBSCRIPTIONS, N.RECURRING, 0.9),
    ("Internet", 11, C.UTILITIES, N.FIXED, 0.9),                 # Cantv, 20 USD cada mes
    ("Gasolina", 11, C.TRANSPORT, N.VARIABLE, 0.75),
    ("Compra Central Madeirense", 11, C.GROCERIES, N.VARIABLE, 0.64),
    ("Pedido Amazon.es", 10, C.SHOPPING, N.EXTRAORDINARY, 0.77),
    ("Cena con amigos", 10, C.DINING, N.EXTRAORDINARY, 0.77),
    ("Cena de cumpleaños", 11, C.DINING, N.RECURRING, 0.9),
])
def test_classification(result, description, month, category, nature, confidence):
    t = _find(result, description, month)
    assert (t.category, t.nature, t.classification_confidence) == (category, nature, confidence)


def test_outlier_is_extraordinary_and_signalled(result):
    big = next(t for t in result.data if t.description == "Supermercado Gama"
               and t.occurred_at.day == 20)
    assert big.nature == N.EXTRAORDINARY
    [signal] = [s for s in result.signals if s.type == SignalType.UNUSUAL_EXPENSE]
    assert signal.related_entity_ids == [big.id]
    assert signal.severity == pytest.approx(0.5634, abs=1e-4)
    assert signal.source == EngineName.FINANCE


def test_income_and_transfer_have_no_nature(result):
    salary = _find(result, "Salario noviembre", 11)
    assert (salary.category, salary.nature) == (C.INCOME, None)
    transfer = _find(result, "Transferencia a ahorro", 11)
    assert (transfer.category, transfer.nature) == (C.SAVINGS_INVESTMENT, None)


def test_unknown_goes_to_other(ctx, user):
    from decimal import Decimal

    from jomai.core.models import Money, Transaction

    odd = Transaction(user_id=user.id, occurred_at=f.local(2026, 11, 30, 10),
                      description="Pago misterioso", amount=Money(amount=Decimal(15)))
    [t] = classify_transactions(ctx, [odd], f.make_exchange_rates()).data
    assert (t.category, t.nature, t.classification_confidence) == (C.OTHER, N.EXTRAORDINARY, 0.26)


def test_manual_override_untouched(ctx, history):
    i = next(i for i, t in enumerate(history) if t.description == "Netflix")
    history[i] = history[i].model_copy(update={
        "category": C.ENTERTAINMENT, "nature": N.FIXED, "is_manual_override": True})
    out = classify_transactions(ctx, history, f.make_exchange_rates()).data
    assert out[i] == history[i]


def test_inputs_not_mutated_and_deterministic(ctx, history):
    rates = f.make_exchange_rates()
    a = classify_transactions(ctx, history, rates)
    b = classify_transactions(ctx, history, rates)
    assert all(t.category is None for t in history)
    assert a.data == b.data and a.signals == b.signals


@pytest.mark.parametrize("merchant, category", [
    ("Mercado Libre", C.SHOPPING), ("Uber Eats", C.DINING), ("Cuota gimnasio", C.HEALTH),
    ("Agua Minalba", C.GROCERIES), ("Amazon Prime Video", C.SUBSCRIPTIONS),
])
def test_specific_phrases_win(merchant, category):
    from decimal import Decimal

    from jomai.core.models import Money, Transaction
    from jomai.engines.finance.classifier import categorize

    tx = Transaction(user_id=f.make_user().id, occurred_at=f.local(2026, 11, 1, 12),
                     description="Compra", merchant=merchant, amount=Money(amount=Decimal(10)))
    assert categorize(tx)[0] == category
