"""Pruebas del Motor 4 — resultado de una entrada (objetivo/stop por ATR) y assess_patterns."""

from datetime import UTC, date, datetime, timedelta

import pytest

from jomai.core.models import (
    Candle,
    DailyContext,
    SignalDirection,
    Timeframe,
    TradeOutcome,
    WatchlistItem,
)
from jomai.engines.market import generate_trade_alerts, trade_outcome
from jomai.engines.market.alerts import alert_id, assess_patterns
from tests.mocks import factories as f

START = datetime(2026, 11, 1, tzinfo=UTC)


def _flat(n: int) -> list[Candle]:
    """``n`` velas planas en 100 con rango 2 (ATR = 2)."""
    return [Candle(symbol="BTC", timeframe=Timeframe.D1, open_time=START + timedelta(days=i),
                   open=100, high=101, low=99, close=100, volume=1) for i in range(n)]


def _with(candles: list[Candle], *rows: tuple[float, float, float]) -> list[Candle]:
    """Añade velas (high, low, close) que abren en el cierre anterior."""
    out = list(candles)
    for h, lo, c in rows:
        o = out[-1].close
        out.append(Candle(symbol="BTC", timeframe=Timeframe.D1,
                          open_time=out[-1].open_time + timedelta(days=1),
                          open=o, high=max(h, o, c), low=min(lo, o, c), close=c, volume=1))
    return out


BUY, SELL = SignalDirection.BUY, SignalDirection.SELL


def test_success_and_failure():
    base = _flat(20)  # entrada en el índice 19 a 100 → objetivo 103, stop 98
    assert trade_outcome(_with(base, (103.5, 99.5, 101)), 19, BUY, 100) == TradeOutcome.SUCCESS
    assert trade_outcome(_with(base, (100.5, 97.5, 98)), 19, BUY, 100) == TradeOutcome.FAILURE
    # objetivo y stop en la misma vela → cuenta el stop
    assert trade_outcome(_with(base, (103.5, 97.5, 100)), 19, BUY, 100) == TradeOutcome.FAILURE


def test_sell_is_mirrored():  # SELL a 100: objetivo 97, stop 102
    assert trade_outcome(_with(_flat(20), (100.5, 96.5, 97)), 19, SELL, 100) == TradeOutcome.SUCCESS
    assert trade_outcome(_with(_flat(20), (102.5, 99.5, 101)), 19, SELL, 100) == TradeOutcome.FAILURE


def test_neutral_and_pending():
    quiet = [(101, 99, 100)] * 5
    assert trade_outcome(_with(_flat(20), *quiet), 19, BUY, 100) == TradeOutcome.NEUTRAL
    assert trade_outcome(_with(_flat(20), *quiet[:3]), 19, BUY, 100) == TradeOutcome.PENDING
    assert trade_outcome(_flat(20), 19, BUY, 100) == TradeOutcome.PENDING  # entrada en la última vela
    assert trade_outcome(_with(_flat(5), *quiet), 4, BUY, 100) == TradeOutcome.PENDING  # sin ATR


def test_target_reached_on_fifth_candle():
    rows = [(101, 99, 100)] * 4 + [(103.5, 99.5, 103)]
    assert trade_outcome(_with(_flat(20), *rows), 19, BUY, 100) == TradeOutcome.SUCCESS


@pytest.fixture
def ctx(user):
    return DailyContext(user=user, today=date(2026, 12, 1), now=f.local(2026, 12, 1, 8))


@pytest.mark.parametrize("key", list(f.make_candle_scenarios()))
def test_assess_patterns_matches_alerts(ctx, user, key):
    candles = f.make_candle_scenarios()[key]
    item = WatchlistItem(user_id=user.id, asset=f.make_btc())
    alerts = generate_trade_alerts(ctx, item, candles, latest_only=False).data
    assessments, _ = assess_patterns(candles)
    alerted = {alert_id(user.id, a, candles) for a in assessments if a.alerted}
    assert {a.id for a in alerts} <= alerted
    if key != "hammer_engulfing":  # ahí dos patrones alertan en la misma vela y se emite uno
        assert {a.id for a in alerts} == alerted
    for a in assessments:
        assert a.detection.bias != SignalDirection.NEUTRAL
        if a.confirmation_index is None:
            assert (a.met, a.unmet, a.confidence, a.confirmed, a.alerted) == ([], [], None, False, False)
        else:
            assert a.confirmation_index == a.last + 1
            assert len(a.met) + len(a.unmet) == 5
            assert a.confirmed == ("vela_confirmacion" in a.met)
