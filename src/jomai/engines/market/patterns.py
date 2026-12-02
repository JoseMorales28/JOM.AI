"""Detección de patrones de velas (Motor 4) — la «capa base inmutable».

Las reglas geométricas y la tendencia previa son fijas: el aprendizaje del coach (5b) nunca las
cambia, solo los umbrales de confirmación (``rules.SignalThresholds``).
Ver ``docs/superpowers/specs/2026-12-02-motor4-velas-design.md`` §6.2.
"""

from jomai.core.models import (
    Candle,
    CandlePattern,
    DailyContext,
    EngineName,
    EngineResult,
    PatternDetection,
    SignalDirection,
)

from .indicators import Series, sma

DOJI_BODY_RATIO = 0.10
HAMMER_SHADOW_RATIO = 2.0
HAMMER_UPPER_RATIO = 0.5
STAR_LONG_BODY = 0.6
STAR_SMALL_BODY = 0.3
TREND_SMA = 10
TREND_LOOKBACK = 5

_RANK = {p: i for i, p in enumerate(CandlePattern)}

Found = tuple[int, int, PatternDetection]
"""(índice de la primera vela, índice de la última vela, detección)."""


def _is_doji(c: Candle) -> bool:
    return c.range > 0 and c.body <= DOJI_BODY_RATIO * c.range


def _is_bearish(c: Candle) -> bool:
    return c.close < c.open


def _trend(closes: list[float], sma10: Series, first: int) -> str | None:
    """Tendencia en la vela anterior al patrón: 'down', 'up', 'flat' o None si faltan datos."""
    i = first - 1
    if i - TREND_LOOKBACK < 0 or sma10[i] is None or sma10[i - TREND_LOOKBACK] is None:
        return None
    if closes[i] < sma10[i] and sma10[i] < sma10[i - TREND_LOOKBACK]:
        return "down"
    if closes[i] > sma10[i] and sma10[i] > sma10[i - TREND_LOOKBACK]:
        return "up"
    return "flat"


def _strength(q: float) -> float:
    return round(0.5 + 0.5 * min(1.0, max(0.0, q)), 4)


def _hammer_q(c: Candle) -> float | None:
    if c.range <= 0 or c.body <= 0 or _is_doji(c):
        return None
    if (c.lower_shadow >= HAMMER_SHADOW_RATIO * c.body
            and c.upper_shadow <= HAMMER_UPPER_RATIO * c.body
            and min(c.open, c.close) >= c.low + 2 * c.range / 3):
        return (c.lower_shadow / c.body - 2) / 2
    return None


def _engulfing_q(v1: Candle, v2: Candle, bullish: bool) -> float | None:
    if _is_doji(v1) or v1.body <= 0 or v2.body <= v1.body:
        return None
    if bullish:
        ok = (_is_bearish(v1) and v2.is_bullish
              and v2.open <= v1.close and v2.close >= v1.open)
    else:
        ok = (v1.is_bullish and _is_bearish(v2)
              and v2.open >= v1.close and v2.close <= v1.open)
    return v2.body / v1.body - 1 if ok else None


def _star_q(v1: Candle, v2: Candle, v3: Candle, morning: bool) -> float | None:
    if v1.range <= 0 or v1.body < STAR_LONG_BODY * v1.range or v2.body > STAR_SMALL_BODY * v1.body:
        return None
    middle = (v1.open + v1.close) / 2
    half = v1.body / 2
    if morning and _is_bearish(v1) and v3.is_bullish and v3.close > middle:
        return (v3.close - middle) / half
    if not morning and v1.is_bullish and _is_bearish(v3) and v3.close < middle:
        return (middle - v3.close) / half
    return None


def find_patterns(candles: list[Candle]) -> tuple[list[Found], list[str]]:
    """Todos los patrones de la serie, por última vela (empate: orden del enum), y warnings."""
    closes = [c.close for c in candles]
    sma10 = sma(closes, TREND_SMA)
    found: list[Found] = []
    no_history = 0

    def add(pattern: CandlePattern, first: int, last: int, bias: SignalDirection, q: float):
        c = candles[last]
        found.append((first, last, PatternDetection(
            pattern=pattern, symbol=c.symbol, timeframe=c.timeframe,
            candle_times=[k.open_time for k in candles[first:last + 1]],
            bias=bias, strength=_strength(q))))

    def with_trend(pattern, first, last, bias, q, needed: str) -> None:
        nonlocal no_history
        trend = _trend(closes, sma10, first)
        if trend is None:
            no_history += 1
        elif trend == needed:
            add(pattern, first, last, bias, q)

    for i, c in enumerate(candles):
        if _is_doji(c):
            add(CandlePattern.DOJI, i, i, SignalDirection.NEUTRAL,
                1 - c.body / (DOJI_BODY_RATIO * c.range))
        elif (q := _hammer_q(c)) is not None:
            with_trend(CandlePattern.HAMMER, i, i, SignalDirection.BUY, q, "down")
        if i >= 1:
            v1 = candles[i - 1]
            if (q := _engulfing_q(v1, c, bullish=True)) is not None:
                with_trend(CandlePattern.BULLISH_ENGULFING, i - 1, i, SignalDirection.BUY, q, "down")
            if (q := _engulfing_q(v1, c, bullish=False)) is not None:
                with_trend(CandlePattern.BEARISH_ENGULFING, i - 1, i, SignalDirection.SELL, q, "up")
        if i >= 2:
            v1, v2 = candles[i - 2], candles[i - 1]
            if (q := _star_q(v1, v2, c, morning=True)) is not None:
                with_trend(CandlePattern.MORNING_STAR, i - 2, i, SignalDirection.BUY, q, "down")
            if (q := _star_q(v1, v2, c, morning=False)) is not None:
                with_trend(CandlePattern.EVENING_STAR, i - 2, i, SignalDirection.SELL, q, "up")

    found.sort(key=lambda x: (x[1], _RANK[x[2].pattern]))
    warnings = []
    if no_history:
        warnings.append(f"{no_history} posible(s) patrón(es) sin historial suficiente para medir "
                        "la tendencia previa: no se detectan.")
    return found, warnings


def detect_patterns(ctx: DailyContext, candles: list[Candle]) -> EngineResult[list[PatternDetection]]:
    """Patrones de velas de toda la serie, en orden cronológico."""
    found, warnings = find_patterns(candles)
    return EngineResult[list[PatternDetection]](
        engine=EngineName.MARKET, user_id=ctx.user.id, data=[d for _, _, d in found],
        warnings=warnings)
