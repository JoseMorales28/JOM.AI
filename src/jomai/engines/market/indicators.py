"""Indicadores técnicos del Motor 4, en Python puro.

Cada función recibe una serie y devuelve una lista de la misma longitud, con ``None`` mientras no
hay datos suficientes. El módulo está aislado tras estas funciones simples para poder migrarlo a
numpy u otro lenguaje si una medición lo justifica (ver el diseño, §4).
"""

from itertools import pairwise

from jomai.core.models import Candle, IndicatorSnapshot

Series = list[float | None]


def sma(values: list[float], n: int) -> Series:
    """Media móvil simple de ``n`` periodos."""
    out: Series = [None] * len(values)
    if len(values) < n:
        return out
    total = sum(values[:n])
    out[n - 1] = total / n
    for i in range(n, len(values)):
        total += values[i] - values[i - n]
        out[i] = total / n
    return out


def ema(values: list[float], n: int) -> Series:
    """Media móvil exponencial: semilla = SMA de los primeros ``n``; α = 2/(n+1)."""
    out: Series = [None] * len(values)
    if len(values) < n:
        return out
    alpha = 2 / (n + 1)
    value = sum(values[:n]) / n
    out[n - 1] = value
    for i in range(n, len(values)):
        value = alpha * values[i] + (1 - alpha) * value
        out[i] = value
    return out


def _rsi_value(gain: float, loss: float) -> float:
    if loss == 0:
        return 50.0 if gain == 0 else 100.0
    if gain == 0:
        return 0.0
    return 100 - 100 / (1 + gain / loss)


def rsi(closes: list[float], n: int = 14) -> Series:
    """RSI con suavizado de Wilder; el primer valor está en el índice ``n``."""
    out: Series = [None] * len(closes)
    if len(closes) <= n:
        return out
    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gain = sum(max(d, 0) for d in deltas[:n]) / n
    loss = sum(max(-d, 0) for d in deltas[:n]) / n
    out[n] = _rsi_value(gain, loss)
    for i in range(n + 1, len(closes)):
        d = deltas[i - 1]
        gain = (gain * (n - 1) + max(d, 0)) / n
        loss = (loss * (n - 1) + max(-d, 0)) / n
        out[i] = _rsi_value(gain, loss)
    return out


def atr(candles: list[Candle], n: int = 14) -> Series:
    """Rango verdadero medio de Wilder; el primer valor está en el índice ``n − 1``."""
    out: Series = [None] * len(candles)
    if len(candles) < n:
        return out
    tr = [candles[0].high - candles[0].low] + [
        max(c.high - c.low, abs(c.high - prev.close), abs(c.low - prev.close))
        for prev, c in pairwise(candles)
    ]
    value = sum(tr[:n]) / n
    out[n - 1] = value
    for i in range(n, len(candles)):
        value = (value * (n - 1) + tr[i]) / n
        out[i] = value
    return out


def volume_ratio(volumes: list[float], n: int = 20) -> Series:
    """Volumen / media de los ``n`` volúmenes anteriores; ``None`` si esa media es 0."""
    out: Series = [None] * len(volumes)
    for i in range(n, len(volumes)):
        mean = sum(volumes[i - n:i]) / n
        out[i] = volumes[i] / mean if mean > 0 else None
    return out


def snapshot(candles: list[Candle], i: int) -> IndicatorSnapshot:
    """Indicadores de confirmación en la vela ``i``."""
    closes = [c.close for c in candles]
    value = rsi(closes)[i]
    return IndicatorSnapshot(
        rsi=round(value, 2) if value is not None else None,
        sma_fast=sma(closes, 10)[i], sma_slow=sma(closes, 20)[i],
        ema_fast=ema(closes, 9)[i], ema_slow=ema(closes, 21)[i],
        volume_ratio=volume_ratio([c.volume for c in candles])[i],
    )
