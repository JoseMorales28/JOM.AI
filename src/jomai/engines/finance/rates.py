"""Conversión de monedas por fecha y fuente de tasa (Motor 3).

Todo se expresa en «dólares»: USD y USDT valen 1; el bolívar vale 1 / tasa del dólar de la
fuente elegida (BCV/paralelo → USD, Binance P2P → USDT); el euro usa el cruce oficial
EUR/USD del BCV (tasa EUR / tasa USD), así su valor no depende de la fuente del dólar.
Se usa la tasa más reciente con fecha ≤ la de la transacción; si no hay, no se inventa:
se devuelve ``None``.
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

    def _dollars_per_unit(self, currency: str, on: date, source: RateSource) -> Decimal | None:
        if currency in DOLLAR_LIKE:
            return Decimal(1)
        if currency == VES:
            dollar = self.rate(source, DOLLAR_BASE[source], on)
            return Decimal(1) / dollar if dollar else None
        if currency == "EUR":
            eur = self.rate(RateSource.BCV, "EUR", on)
            usd = self.rate(RateSource.BCV, "USD", on)
            return eur / usd if eur and usd else None
        return None

    def convert(self, money: Money, to: str, on: date, source: RateSource) -> Money | None:
        """Convierte ``money`` a la moneda ``to`` con la tasa vigente el día ``on``."""
        if money.currency == to:
            return Money(amount=quantize(money.amount), currency=to)
        from_value = self._dollars_per_unit(money.currency, on, source)
        to_value = self._dollars_per_unit(to, on, source)
        if from_value is None or to_value is None:
            return None
        return Money(amount=quantize(money.amount * from_value / to_value), currency=to)
