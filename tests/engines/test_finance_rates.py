"""Pruebas del Motor 3 — conversión de monedas por fecha y fuente."""

from datetime import date
from decimal import Decimal

import pytest

from jomai.core.models import Money, RateSource
from jomai.engines.finance import RateTable
from tests.mocks import factories as f


@pytest.fixture
def table():
    return RateTable(f.make_exchange_rates())


def usd(amount: str) -> Money:
    return Money(amount=Decimal(amount))


def ves(amount: str) -> Money:
    return Money(amount=Decimal(amount), currency="VES")


@pytest.mark.parametrize("source, expected", [
    (RateSource.BCV, "40.00"),          # 6000 / 150
    (RateSource.PARALLEL, "30.77"),     # 6000 / 195
    (RateSource.BINANCE_P2P, "33.33"),  # 6000 / 180 (USDT ≈ USD)
])
def test_ves_to_usd_by_source(table, source, expected):
    assert table.convert(ves("6000"), "USD", date(2026, 9, 5), source) == usd(expected)


def test_uses_latest_rate_on_or_before_date(table):
    assert table.rate(RateSource.BCV, "USD", date(2026, 11, 14)) == Decimal("210.00")
    assert table.rate(RateSource.BCV, "USD", date(2026, 11, 15)) == Decimal("230.00")
    assert table.convert(ves("3450"), "USD", date(2026, 11, 22), RateSource.BCV) == usd("15.00")


def test_eur_goes_through_bcv_euro(table):
    eur = Money(amount=Decimal(45), currency="EUR")
    # 45 × 205.20 = 9234 VES → / 190 = 48.60 USD
    assert table.convert(eur, "USD", date(2026, 10, 18), RateSource.BCV) == usd("48.60")


def test_same_currency_and_usdt_are_one_to_one():
    empty = RateTable([])
    assert empty.convert(usd("9.99"), "USD", date(2020, 1, 1), RateSource.BCV) == usd("9.99")
    usdt = Money(amount=Decimal(10), currency="USDT")
    assert empty.convert(usdt, "USD", date(2020, 1, 1), RateSource.BCV) == usd("10.00")


def test_missing_rate_returns_none(table):
    assert table.convert(ves("100"), "USD", date(2026, 8, 31), RateSource.BCV) is None


def test_usd_to_ves(table):
    assert table.convert(usd("10"), "VES", date(2026, 11, 20), RateSource.BCV) == ves("2300.00")


def test_eur_value_does_not_depend_on_dollar_source(table):
    eur = Money(amount=Decimal(45), currency="EUR")
    on = date(2026, 10, 18)
    # Cruce oficial EUR/USD = 205.20 / 190 = 1.08 ⇒ 48.60 USD con cualquier fuente
    for source in RateSource:
        assert table.convert(eur, "USD", on, source) == usd("48.60"), source
    # A VES: EUR → USD (cruce BCV) → VES con la fuente elegida: 48.60 × 247 = 12004.20
    assert table.convert(eur, "VES", on, RateSource.PARALLEL) == ves("12004.20")
