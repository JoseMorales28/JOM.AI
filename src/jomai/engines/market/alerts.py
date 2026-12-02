"""Alertas de compra/venta confirmadas (Motor 4).

Un patrón solo alerta tras su **vela de confirmación** y si la confianza (fuerza del patrón +
confirmaciones opcionales) alcanza el umbral: pocas alertas y fiables. Las alertas nacen
``PENDING``; JOM.AI nunca ejecuta órdenes.
Ver ``docs/superpowers/specs/2026-12-02-motor4-velas-design.md`` §6.3.
"""

import uuid
from dataclasses import dataclass
from itertools import pairwise

from jomai.core.models import (
    Candle,
    CandlePattern,
    DailyContext,
    EngineName,
    EngineResult,
    PatternDetection,
    Signal,
    SignalDirection,
    SignalType,
    TradeAlert,
    WatchlistItem,
)

from .._common import make_signal, stable_id
from .indicators import atr, ema, rsi, snapshot, volume_ratio
from .patterns import find_patterns
from .rules import SignalThresholds

PATTERN_WEIGHT = 0.4
CONFIRMATIONS_WEIGHT = 0.6
OPTIONAL_CONFIRMATIONS = 4
SUPPORT_LOOKBACK = 20
CODES = {
    SignalDirection.BUY: ("vela_confirmacion", "rsi_sobreventa", "volumen_alto",
                          "cierre_sobre_ema_rapida", "zona_soporte"),
    SignalDirection.SELL: ("vela_confirmacion", "rsi_sobrecompra", "volumen_alto",
                           "cierre_bajo_ema_rapida", "zona_resistencia"),
}
_RANK = {p: i for i, p in enumerate(CandlePattern)}


def _validate(item: WatchlistItem, candles: list[Candle]) -> None:
    if not candles:
        return
    first = candles[0]
    if any(c.symbol != first.symbol or c.timeframe != first.timeframe for c in candles):
        raise ValueError("Todas las velas deben ser del mismo símbolo y temporalidad.")
    if any(b.open_time <= a.open_time for a, b in pairwise(candles)):
        raise ValueError("Las velas deben estar en orden cronológico estricto, sin repetidas.")
    if first.symbol != item.asset.symbol:
        raise ValueError(f"Las velas son de {first.symbol} y el activo vigilado es "
                         f"{item.asset.symbol}.")


@dataclass(frozen=True)
class PatternAssessment:
    """Un patrón BUY/SELL con la evaluación de sus confirmaciones (si ya hay vela de confirmación)."""

    first: int
    last: int
    detection: PatternDetection
    confirmation_index: int | None
    met: list[str]
    unmet: list[str]
    confidence: float | None
    confirmed: bool
    alerted: bool


def assess_patterns(candles: list[Candle], thresholds: SignalThresholds | None = None
                    ) -> tuple[list[PatternAssessment], list[str]]:
    """Patrones BUY/SELL de la serie con sus confirmaciones, en orden cronológico; y warnings."""
    t = thresholds or SignalThresholds()
    found, warnings = find_patterns(candles)
    closes = [c.close for c in candles]
    rsi_s, ema9, atr_s = rsi(closes), ema(closes, 9), atr(candles)
    vol_s = volume_ratio([c.volume for c in candles])
    out: list[PatternAssessment] = []
    for first, last, det in found:
        if det.bias == SignalDirection.NEUTRAL:
            continue
        k = last + 1
        if k >= len(candles):
            out.append(PatternAssessment(first, last, det, None, [], [], None, False, False))
            continue
        checks = _checks(candles, det, first, last, k, rsi_s, ema9, atr_s, vol_s, t)
        codes = CODES[det.bias]
        met = [code for code, ok in zip(codes, checks, strict=True) if ok]
        unmet = [code for code, ok in zip(codes, checks, strict=True) if not ok]
        confidence = round(PATTERN_WEIGHT * det.strength
                           + CONFIRMATIONS_WEIGHT * sum(checks[1:]) / OPTIONAL_CONFIRMATIONS, 4)
        out.append(PatternAssessment(first, last, det, k, met, unmet, confidence, checks[0],
                                     checks[0] and confidence >= t.min_confidence))
    return out, warnings


def alert_id(user_id: uuid.UUID, assessment: PatternAssessment, candles: list[Candle]) -> uuid.UUID:
    """Id determinista de la alerta de un patrón (el mismo que usa ``generate_trade_alerts``)."""
    conf = candles[assessment.confirmation_index]
    return stable_id("trade_alert", user_id, conf.symbol, conf.timeframe.value,
                     assessment.detection.pattern.value, conf.open_time.isoformat())


def generate_trade_alerts(
    ctx: DailyContext, item: WatchlistItem, candles: list[Candle], *, latest_only: bool = True,
    thresholds: SignalThresholds | None = None,
) -> EngineResult[list[TradeAlert]]:
    """Alertas confirmadas. ``latest_only``: solo las confirmadas en la última vela (con señal)."""
    _validate(item, candles)
    warnings: list[str] = []
    if not item.alerts_enabled:
        return _result(ctx, [], [], [f"Alertas desactivadas para {item.asset.pair}."])
    if candles and candles[0].timeframe not in item.timeframes:
        warnings.append(f"La temporalidad {candles[0].timeframe.value} no está en la lista "
                        f"vigilada de {item.asset.pair}; se analiza igualmente.")

    assessments, pattern_warnings = assess_patterns(candles, thresholds)
    warnings.extend(pattern_warnings)
    best: dict[tuple[int, SignalDirection], tuple[float, int, TradeAlert]] = {}
    for a in assessments:
        if not a.alerted or (latest_only and a.confirmation_index != len(candles) - 1):
            continue
        alert = _alert(ctx, item, candles, a)
        key = (a.confirmation_index, a.detection.bias)
        rank = -_RANK[a.detection.pattern]
        if key not in best or (a.confidence, rank) > best[key][:2]:
            best[key] = (a.confidence, rank, alert)

    alerts = [a for _, (_, _, a) in sorted(best.items(), key=lambda x: (x[0][0], x[0][1]))]
    signals = [_signal(ctx, a) for a in alerts] if latest_only else []
    return _result(ctx, alerts, signals, warnings)


def _checks(candles, det: PatternDetection, first: int, last: int, k: int, rsi_s, ema9, atr_s,
            vol_s, t: SignalThresholds) -> list[bool]:
    """[vela_confirmacion, rsi, volumen, ema rápida, soporte/resistencia] en el orden del spec."""
    buy = det.bias == SignalDirection.BUY
    conf, end = candles[k], candles[last]
    pattern = candles[first:last + 1]
    if buy:
        confirmation = conf.close > conf.open and conf.close > end.close
    else:
        confirmation = conf.close < conf.open and conf.close < end.close

    rsis = rsi_s[first:last + 1]
    if None in rsis:
        rsi_ok = False
    else:
        rsi_ok = min(rsis) <= t.rsi_oversold if buy else max(rsis) >= t.rsi_overbought

    ratios = [v for v in vol_s[first:k + 1] if v is not None]
    volume_ok = bool(ratios) and max(ratios) >= t.volume_ratio_min

    ema_ok = ema9[k] is not None and (conf.close > ema9[k] if buy else conf.close < ema9[k])

    previous = candles[first - SUPPORT_LOOKBACK:first] if first >= SUPPORT_LOOKBACK else []
    if not previous or atr_s[last] is None:
        zone_ok = False
    elif buy:
        zone_ok = (min(c.low for c in pattern)
                   <= min(c.low for c in previous) + t.support_atr_factor * atr_s[last])
    else:
        zone_ok = (max(c.high for c in pattern)
                   >= max(c.high for c in previous) - t.support_atr_factor * atr_s[last])
    return [confirmation, rsi_ok, volume_ok, ema_ok, zone_ok]


def _alert(ctx: DailyContext, item: WatchlistItem, candles: list[Candle],
           a: PatternAssessment) -> TradeAlert:
    conf = candles[a.confirmation_index]
    return TradeAlert(
        id=alert_id(ctx.user.id, a, candles), created_at=ctx.now, updated_at=ctx.now,
        user_id=ctx.user.id, asset=item.asset, timeframe=conf.timeframe,
        direction=a.detection.bias, pattern=a.detection,
        indicators=snapshot(candles, a.confirmation_index), confirmations=a.met,
        unmet_confirmations=a.unmet, confidence=a.confidence, price_at_signal=conf.close,
    )


def _signal(ctx: DailyContext, alert: TradeAlert) -> Signal:
    return make_signal(ctx, EngineName.MARKET, SignalType.TRADE_ALERT, alert.confidence,
                       [alert.id], {
                           "symbol": alert.asset.symbol, "timeframe": alert.timeframe.value,
                           "direction": alert.direction.value,
                           "pattern": alert.pattern.pattern.value,
                           "price": alert.price_at_signal, "confidence": alert.confidence,
                       })


def _result(ctx: DailyContext, alerts: list[TradeAlert], signals: list[Signal],
            warnings: list[str]) -> EngineResult[list[TradeAlert]]:
    return EngineResult[list[TradeAlert]](engine=EngineName.MARKET, user_id=ctx.user.id,
                                          data=alerts, signals=signals, warnings=warnings)
