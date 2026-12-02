"""Resultado de una entrada (Motor 4, coach 5b): objetivo y stop por volatilidad (ATR).

Éxito si el precio alcanza ``entrada + 1.5·ATR`` antes que ``entrada − 1·ATR`` en las 5 velas
siguientes (SELL en espejo). Si una vela toca ambos, cuenta el stop: no se conoce el orden intradía.
Ver ``docs/superpowers/specs/2026-12-02-motor4-coach-design.md`` §6.1.
"""

from jomai.core.models import Candle, SignalDirection, TradeOutcome

from .indicators import atr

WINDOW = 5
TARGET_ATR = 1.5
STOP_ATR = 1.0


def trade_outcome(candles: list[Candle], entry_index: int, direction: SignalDirection,
                  entry_price: float) -> TradeOutcome:
    """Resultado de entrar en ``entry_index`` a ``entry_price`` en la dirección dada."""
    if direction == SignalDirection.NEUTRAL:
        raise ValueError("Una entrada necesita dirección de compra o venta.")
    if not 0 <= entry_index < len(candles):
        return TradeOutcome.PENDING
    volatility = atr(candles)[entry_index]
    if volatility is None:
        return TradeOutcome.PENDING
    buy = direction == SignalDirection.BUY
    sign = 1 if buy else -1
    target = entry_price + sign * TARGET_ATR * volatility
    stop = entry_price - sign * STOP_ATR * volatility
    after = candles[entry_index + 1:entry_index + 1 + WINDOW]
    for c in after:
        hit_stop = c.low <= stop if buy else c.high >= stop
        hit_target = c.high >= target if buy else c.low <= target
        if hit_stop:
            return TradeOutcome.FAILURE
        if hit_target:
            return TradeOutcome.SUCCESS
    return TradeOutcome.NEUTRAL if len(after) == WINDOW else TradeOutcome.PENDING
