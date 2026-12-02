"""Pruebas del Motor 4 — detección de patrones de velas."""

from datetime import date, timedelta

import pytest

from jomai.core.models import Candle, CandlePattern, DailyContext, SignalDirection
from jomai.engines.market.patterns import detect_patterns
from tests.mocks import factories as f


@pytest.fixture
def ctx(user):
    return DailyContext(user=user, today=date(2026, 12, 1), now=f.local(2026, 12, 1, 8))


def _found(ctx, candles) -> list[tuple[CandlePattern, SignalDirection]]:
    return [(d.pattern, d.bias) for d in detect_patterns(ctx, candles).data]


def test_hammer_in_make_candles(ctx):
    candles = f.make_candles()
    [d] = detect_patterns(ctx, candles).data
    assert (d.pattern, d.bias, d.strength) == (CandlePattern.HAMMER, SignalDirection.BUY, 1.0)
    assert d.candle_times == [candles[-1].open_time]
    assert (d.symbol, d.timeframe) == ("BTC", candles[-1].timeframe)


@pytest.mark.parametrize("key, pattern, bias", [
    ("hammer_confirmed", CandlePattern.HAMMER, SignalDirection.BUY),
    ("bearish_engulfing", CandlePattern.BEARISH_ENGULFING, SignalDirection.SELL),
    ("morning_star", CandlePattern.MORNING_STAR, SignalDirection.BUY),
    ("evening_star", CandlePattern.EVENING_STAR, SignalDirection.SELL),
    ("doji", CandlePattern.DOJI, SignalDirection.NEUTRAL),
])
def test_scenario_patterns(ctx, key, pattern, bias):
    assert (pattern, bias) in _found(ctx, f.make_candle_scenarios()[key])


def test_star_has_three_candles(ctx):
    found = detect_patterns(ctx, f.make_candle_scenarios()["morning_star"]).data
    star = next(d for d in found if d.pattern == CandlePattern.MORNING_STAR)
    assert len(star.candle_times) == 3


def test_hammer_in_uptrend_not_detected(ctx):
    found = _found(ctx, f.make_candle_scenarios()["hammer_in_uptrend"])
    assert CandlePattern.HAMMER not in [p for p, _ in found]


def test_doji_is_not_also_hammer(ctx):
    candles = f.make_candle_scenarios()["doji"]
    found = detect_patterns(ctx, candles).data
    doji_times = {t for d in found if d.pattern == CandlePattern.DOJI for t in d.candle_times}
    hammer_times = {t for d in found if d.pattern == CandlePattern.HAMMER for t in d.candle_times}
    assert doji_times and not doji_times & hammer_times


def test_hammer_engulfing_both_detected(ctx):
    found = detect_patterns(ctx, f.make_candle_scenarios()["hammer_engulfing"]).data
    hammer = next(d for d in found if d.pattern == CandlePattern.HAMMER)
    engulfing = next(d for d in found if d.pattern == CandlePattern.BULLISH_ENGULFING)
    assert hammer.candle_times[-1] == engulfing.candle_times[-1]


def test_short_series_warns(ctx):
    res = detect_patterns(ctx, f.make_candles()[-10:])
    assert CandlePattern.HAMMER not in [d.pattern for d in res.data]
    assert res.warnings


def test_flat_candle(ctx):
    candles = f.make_candles()
    last = candles[-1]
    flat = Candle(symbol="BTC", timeframe=last.timeframe,
                  open_time=last.open_time + timedelta(days=1),
                  open=last.close, high=last.close, low=last.close, close=last.close, volume=1)
    found = detect_patterns(ctx, [*candles, flat]).data
    assert all(flat.open_time not in d.candle_times for d in found)


def test_strength_bounds_and_order(ctx):
    for candles in f.make_candle_scenarios().values():
        found = detect_patterns(ctx, candles).data
        assert all(0.5 <= d.strength <= 1 for d in found)
        ends = [d.candle_times[-1] for d in found]
        assert ends == sorted(ends)
