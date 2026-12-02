"""Pruebas del Motor 4 — indicadores técnicos."""

from datetime import UTC, datetime, timedelta

import pytest

from jomai.core.models import Candle, Timeframe
from jomai.engines.market.indicators import atr, ema, rsi, sma, snapshot, volume_ratio
from tests.mocks import factories as f


def _candles(rows: list[tuple[float, float, float, float]]) -> list[Candle]:
    start = datetime(2026, 11, 1, tzinfo=UTC)
    return [Candle(symbol="BTC", timeframe=Timeframe.D1, open_time=start + timedelta(days=i),
                   open=o, high=h, low=lo, close=c, volume=1)
            for i, (o, h, lo, c) in enumerate(rows)]


def test_sma_and_ema():
    assert sma([1, 2, 3, 4, 5], 3) == [None, None, 2.0, 3.0, 4.0]
    assert ema([1, 2, 3, 4, 5], 3) == [None, None, 2.0, 3.0, 4.0]
    assert ema([2, 4, 6, 10], 2) == [None, 3.0, 5.0, pytest.approx(25 / 3)]


def test_rsi_wilder():
    assert rsi([1, 2, 1, 2], 2) == [None, None, 50.0, 75.0]
    assert rsi([1, 2, 3, 4], 2)[-1] == 100.0 and rsi([4, 3, 2, 1], 2)[-1] == 0.0
    assert rsi([3, 3, 3], 2)[-1] == 50.0


def test_atr_wilder():
    candles = _candles([(10, 11, 9, 10), (10, 12, 10, 11), (11, 15, 11, 14)])
    assert atr(candles, 2) == [None, 2.0, 3.0]


def test_volume_ratio():
    assert volume_ratio([10, 10, 30], 2) == [None, None, 3.0]
    assert volume_ratio([0, 0, 5], 2) == [None, None, None]  # media 0 (forex): None


def test_short_inputs_are_all_none():
    assert sma([1, 2], 3) == [None, None] and ema([1, 2], 3) == [None, None]
    assert rsi([1, 2], 2) == [None, None] and volume_ratio([1], 2) == [None]


def test_snapshot_shapes():
    candles = f.make_candles()
    full = snapshot(candles, 29)
    assert None not in (full.rsi, full.sma_fast, full.sma_slow, full.ema_fast, full.ema_slow,
                        full.volume_ratio)
    assert full.volume_ratio > 1.5 and full.rsi < 35
    assert full.rsi == round(full.rsi, 2)
    assert snapshot(candles, 5).sma_fast is None
