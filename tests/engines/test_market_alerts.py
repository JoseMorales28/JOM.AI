"""Pruebas del Motor 4 — alertas confirmadas (TradeAlert) y señal TRADE_ALERT."""

from datetime import date, timedelta

import pytest

from jomai.core.models import (
    ApprovalStatus,
    Asset,
    AssetClass,
    Candle,
    CandlePattern,
    DailyContext,
    SignalDirection,
    SignalType,
    WatchlistItem,
)
from jomai.engines.market import SignalThresholds, generate_trade_alerts
from tests.mocks import factories as f


@pytest.fixture
def ctx(user):
    return DailyContext(user=user, today=date(2026, 12, 1), now=f.local(2026, 12, 1, 8))


@pytest.fixture
def item(user):
    return WatchlistItem(user_id=user.id, asset=f.make_btc())


def _scenario(key: str) -> list[Candle]:
    return f.make_candle_scenarios()[key]


def _next_candle(candles: list[Candle]) -> Candle:
    last = candles[-1]
    return Candle(symbol=last.symbol, timeframe=last.timeframe,
                  open_time=last.open_time + timedelta(days=1), open=last.close,
                  high=last.close * 1.01, low=last.close * 0.99, close=last.close * 1.005,
                  volume=1_000)


def test_confirmed_hammer_alert(ctx, item):
    candles = _scenario("hammer_confirmed")
    res = generate_trade_alerts(ctx, item, candles)
    [alert] = res.data
    assert (alert.direction, alert.pattern.pattern, alert.status) == (
        SignalDirection.BUY, CandlePattern.HAMMER, ApprovalStatus.PENDING)
    assert alert.confirmations[0] == "vela_confirmacion" and "volumen_alto" in alert.confirmations
    assert alert.confidence >= 0.6 and alert.price_at_signal == candles[-1].close
    assert set(alert.confirmations).isdisjoint(alert.unmet_confirmations)
    assert len(alert.confirmations) + len(alert.unmet_confirmations) == 5
    assert (alert.user_id, alert.asset, alert.created_at) == (ctx.user.id, item.asset, ctx.now)
    assert alert.indicators.rsi is not None
    [sig] = res.signals
    assert (sig.type, sig.severity, sig.related_entity_ids) == (
        SignalType.TRADE_ALERT, alert.confidence, [alert.id])
    assert sig.payload["direction"] == "buy" and sig.payload["pattern"] == "hammer"


@pytest.mark.parametrize("key", ["hammer_unconfirmed", "hammer_weak", "doji", "hammer_in_uptrend"])
def test_no_alert(ctx, item, key):
    res = generate_trade_alerts(ctx, item, _scenario(key))
    assert res.data == [] and res.signals == []


@pytest.mark.parametrize("key, direction", [
    ("bearish_engulfing", SignalDirection.SELL),
    ("morning_star", SignalDirection.BUY),
    ("evening_star", SignalDirection.SELL),
])
def test_alert_direction(ctx, item, key, direction):
    [alert] = generate_trade_alerts(ctx, item, _scenario(key)).data
    assert alert.direction == direction


def test_single_alert_per_direction(ctx, item):
    res = generate_trade_alerts(ctx, item, _scenario("hammer_engulfing"))
    [alert] = res.data
    assert alert.pattern.pattern == CandlePattern.BULLISH_ENGULFING  # mayor confianza que el martillo
    assert len(res.signals) == 1


def test_history_mode(ctx, item):
    candles = [*_scenario("hammer_confirmed")]
    candles.append(_next_candle(candles))
    assert generate_trade_alerts(ctx, item, candles).data == []
    history = generate_trade_alerts(ctx, item, candles, latest_only=False)
    assert [a.pattern.pattern for a in history.data] == [CandlePattern.HAMMER]
    assert history.signals == []


def test_deterministic(ctx, item):
    candles = _scenario("hammer_confirmed")
    a = generate_trade_alerts(ctx, item, candles)
    b = generate_trade_alerts(ctx, item, candles)
    assert [x.id for x in a.data] == [x.id for x in b.data]
    assert [x.confidence for x in a.data] == [x.confidence for x in b.data]
    assert a.signals == b.signals


def test_alerts_disabled(ctx, item):
    off = item.model_copy(update={"alerts_enabled": False})
    res = generate_trade_alerts(ctx, off, _scenario("hammer_confirmed"))
    assert res.data == [] and res.signals == [] and res.warnings


def test_invalid_input(ctx, item):
    candles = _scenario("hammer_confirmed")
    other = candles[-1].model_copy(update={"symbol": "ETH"})
    with pytest.raises(ValueError):
        generate_trade_alerts(ctx, item, [*candles[:-1], other])
    with pytest.raises(ValueError):
        generate_trade_alerts(ctx, item, [*candles, candles[-1]])  # fecha repetida
    eth = item.model_copy(update={"asset": Asset(symbol="ETH", asset_class=AssetClass.CRYPTO)})
    with pytest.raises(ValueError):
        generate_trade_alerts(ctx, eth, candles)


def test_zero_volume(ctx, item):
    candles = [c.model_copy(update={"volume": 0}) for c in _scenario("hammer_confirmed")]
    [alert] = generate_trade_alerts(ctx, item, candles,
                                    thresholds=SignalThresholds(min_confidence=0)).data
    assert "volumen_alto" in alert.unmet_confirmations
    assert alert.indicators.volume_ratio is None


def test_custom_threshold(ctx, item):
    [alert] = generate_trade_alerts(
        ctx, item, _scenario("hammer_confirmed"),
        thresholds=SignalThresholds(volume_ratio_min=100, min_confidence=0)).data
    assert "volumen_alto" in alert.unmet_confirmations


def test_timeframe_not_watched_warns(ctx, item):
    weekly_only = item.model_copy(update={"timeframes": []})
    res = generate_trade_alerts(ctx, weekly_only, _scenario("hammer_confirmed"))
    assert len(res.data) == 1 and res.warnings


def test_trade_alert_default_unmet(ctx, item):
    [alert] = generate_trade_alerts(ctx, item, _scenario("hammer_confirmed")).data
    bare = alert.model_copy(update={}).model_dump(exclude={"unmet_confirmations"})
    assert type(alert).model_validate(bare).unmet_confirmations == []
