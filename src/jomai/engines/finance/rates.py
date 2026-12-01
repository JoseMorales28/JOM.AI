"""Conversión de monedas por fecha y fuente de tasa (Motor 3).

Todas las conversiones pasan por VES salvo misma moneda o USD↔USDT (1:1). El dólar usa la
fuente elegida (BCV/paralelo → USD, Binance P2P → USDT); el euro siempre BCV EUR, la única
fuente con euro. Se usa la tasa más reciente con fecha ≤ la de la transacción; si no hay,
no se inventa: se devuelve ``None``.
"""

from bisect import bisect_right
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from jomai.core.models import ExchangeRate, Money, RateSource

VES = "VES"
CENT = Decimal("0.01")
DOLLAR_LIKE = frozenset({"USD", "USDT"})
DOLLAR_BASE = {
    RateSource.BCV: "USD",
    RateSource.PARALLEL: "USD",
    RateSource.BINANCE_P2P: "USDT",
}


def quantize(amount: Decimal) -> Decimal:
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


class RateTable:
    """Índice de tasas por (fuente, moneda base), ordenado por fecha."""

    def __init__(self, rates: list[ExchangeRate]) -> None:
        series: dict[tuple[RateSource, str], dict[date, Decimal]] = {}
        for r in rates:
            if r.quote_currency == VES:
                series.setdefault((r.source, r.base_currency), {})[r.effective_date] = r.rate
        self._dates = {k: sorted(v) for k, v in series.items()}
        self._values = {k: [v[d] for d in self._dates[k]] for k, v in series.items()}

    def rate(self, source: RateSource, base: str, on: date) -> Decimal | None:
        """VES por 1 unidad de ``base`` vigente el día ``on`` (o ``None``)."""
        dates = self._dates.get((source, base))
        if not dates:
            return None
        i = bisect_right(dates, on)
        return self._values[(source, base)][i - 1] if i else None

    def _ves_per_unit(self, currency: str, on: date, source: RateSource) -> Decimal | None:
        if currency == VES:
            return Decimal(1)
        if currency in DOLLAR_LIKE:
            return self.rate(source, DOLLAR_BASE[source], on)
        if currency == "EUR":
            return self.rate(RateSource.BCV, "EUR", on)
        return self.rate(source, currency, on)

    def convert(self, money: Money, to: str, on: date, source: RateSource) -> Money | None:
        """Convierte ``money`` a la moneda ``to`` con la tasa vigente el día ``on``."""
        if money.currency == to or {money.currency, to} <= DOLLAR_LIKE:
            return Money(amount=quantize(money.amount), currency=to)
        from_rate = self._ves_per_unit(money.currency, on, source)
        to_rate = self._ves_per_unit(to, on, source)
        if from_rate is None or to_rate is None:
            return None
        return Money(amount=quantize(money.amount * from_rate / to_rate), currency=to)
