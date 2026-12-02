"""Pruebas del Motor 4 — coach de trading (evaluación, perfil, feedback)."""

import uuid
from datetime import date, timedelta

import pytest

from jomai.core.models import (
    Candle,
    DailyContext,
    ErrorAttribution,
    EvaluationCorrection,
    TradeDecision,
    TradeErrorCode,
    TradeOutcome,
    UserTradeAction,
    WatchlistItem,
)
from jomai.engines._common import stable_id
from jomai.engines.market import evaluate_trades
from tests.mocks import factories as f

BUY, SELL, WAIT = TradeDecision.BUY, TradeDecision.SELL, TradeDecision.WAIT
E = TradeErrorCode


@pytest.fixture
def ctx(user):
    return DailyContext(user=user, today=date(2026, 12, 1), now=f.local(2026, 12, 1, 8))


@pytest.fixture
def item(user):
    return WatchlistItem(user_id=user.id, asset=f.make_btc())


def _extend(candles: list[Candle], *moves: float | tuple[float, float]) -> list[Candle]:
    """Añade velas: cada ``move`` es el % de cierre, o (% de cierre, sombra) con sombra 0,3 % por defecto."""
    out = list(candles)
    for move in moves:
        pct, wick = move if isinstance(move, tuple) else (move, 0.003)
        o = out[-1].close
        c = o * (1 + pct)
        out.append(Candle(symbol=out[-1].symbol, timeframe=out[-1].timeframe,
                          open_time=out[-1].open_time + timedelta(days=1), open=o,
                          high=max(o, c) * (1 + wick), low=min(o, c) * (1 - wick), close=c,
                          volume=1_000))
    return out


def _act(user, decision: TradeDecision, candles: list[Candle], i: int,
         price: float | None = None, symbol: str = "BTC") -> UserTradeAction:
    if price is None and decision != WAIT:
        price = candles[i].close
    return UserTradeAction(user_id=user.id, symbol=symbol, timeframe=candles[i].timeframe,
                           decision=decision, executed_at=candles[i].open_time + timedelta(hours=12),
                           price=price)


def _one(ctx, item, candles, action, corrections=()):
    [ev] = evaluate_trades(ctx, item, candles, [action], corrections).data
    return ev


def _scenario(key: str) -> list[Candle]:
    return f.make_candle_scenarios()[key]


# --- Evaluación --------------------------------------------------------------


def test_error_catalog(ctx, user, item):
    c = _extend(_scenario("hammer_confirmed"), *[0.01] * 7)  # martillo = 28, confirmación = 29
    cases = {28: E.NO_CONFIRMATION, 29: E.NO_CONFIRMATION, 30: None, 31: None, 32: E.LATE_ENTRY}
    for i, code in cases.items():
        assert _one(ctx, item, c, _act(user, BUY, c, i)).error_code == code, i
    ev = _one(ctx, item, c, _act(user, SELL, c, 30))
    assert (ev.error_code, ev.error_magnitude, ev.attribution) == (
        E.AGAINST_PATTERN, 1.0, ErrorAttribution.USER)
    ev = _one(ctx, item, c, _act(user, BUY, c, 30))
    assert (ev.candles_after_confirmation, ev.expected_decision, ev.alert_id is not None) == (
        1, BUY, True)
    assert ev.rules_met[0] == "vela_confirmacion" and ev.error_magnitude == 0
    late = _one(ctx, item, c, _act(user, BUY, c, 32))
    assert (late.error_magnitude, late.candles_after_confirmation) == (0.3, 3)


def test_no_pattern(ctx, user, item):
    c = _extend(_scenario("hammer_in_uptrend"), 0.01, 0.01, 0.01)
    ev = _one(ctx, item, c, _act(user, BUY, c, 31))
    assert (ev.error_code, ev.error_magnitude, ev.pattern, ev.expected_decision) == (
        E.NO_PATTERN, 0.8, None, WAIT)


def test_weak_pattern(ctx, user, item):
    c = _extend(_scenario("hammer_weak"), 0.005, 0.005)
    ev = _one(ctx, item, c, _act(user, BUY, c, 30))
    assert (ev.error_code, ev.error_magnitude, ev.alert_id) == (E.WEAK_PATTERN, 0.5, None)
    assert ev.rules_unmet


def test_failed_confirmation(ctx, user, item):
    c = _extend(_scenario("hammer_unconfirmed"), -0.01, 0.01)  # la vela 30 no confirma
    assert _one(ctx, item, c, _act(user, BUY, c, 31)).error_code == E.NO_CONFIRMATION


def test_market_error(ctx, user, item):
    c = _extend(_scenario("hammer_confirmed"), 0.01, -0.05, 0, 0, 0, 0)
    ev = _one(ctx, item, c, _act(user, BUY, c, 30))
    assert (ev.error_code, ev.outcome, ev.attribution, ev.anomalous_volatility) == (
        None, TradeOutcome.FAILURE, ErrorAttribution.MARKET, False)


def test_anomalous_volatility(ctx, user, item):
    # rango 10× (con 5× el ATR de Wilder solo sube ~1,29×)
    c = _extend(_scenario("hammer_confirmed"), (0.01, 0.08), -0.08, 0, 0, 0, 0)
    ev = _one(ctx, item, c, _act(user, BUY, c, 30))
    assert (ev.attribution, ev.anomalous_volatility) == (ErrorAttribution.MARKET, True)


def test_missed_opportunity(ctx, user, item):
    c = _extend(_scenario("hammer_confirmed"), *[0.02] * 5)
    ev = _one(ctx, item, c, _act(user, WAIT, c, 30))
    assert (ev.error_code, ev.error_magnitude, ev.outcome, ev.missed_opportunity) == (
        None, 0, TradeOutcome.SUCCESS, True)
    assert ev.attribution == ErrorAttribution.NONE


def test_wait_without_alert(ctx, user, item):
    c = _extend(_scenario("hammer_in_uptrend"), 0.01, 0.01, 0.01)
    ev = _one(ctx, item, c, _act(user, WAIT, c, 31))
    assert (ev.outcome, ev.attribution, ev.missed_opportunity) == (None, ErrorAttribution.NONE, False)


def test_corrections(ctx, user, item):
    c = _extend(_scenario("hammer_confirmed"), *[0.01] * 7)
    action = _act(user, BUY, c, 28)
    remove = EvaluationCorrection(user_id=user.id, action_id=action.id, remove_error=True,
                                  created_at=ctx.now - timedelta(days=2))
    ev = _one(ctx, item, c, action, [remove])
    assert (ev.error_code, ev.error_magnitude, ev.corrected) == (None, 0, True)
    assert ev.attribution != ErrorAttribution.USER
    late = EvaluationCorrection(user_id=user.id, action_id=action.id, error_code=E.LATE_ENTRY,
                                created_at=ctx.now - timedelta(days=1))
    ev = _one(ctx, item, c, action, [late, remove])  # gana la más reciente
    assert (ev.error_code, ev.error_magnitude, ev.attribution) == (
        E.LATE_ENTRY, 0.3, ErrorAttribution.USER)
    outcome = EvaluationCorrection(user_id=user.id, action_id=action.id,
                                   outcome=TradeOutcome.SUCCESS)
    assert _one(ctx, item, c, action, [outcome]).outcome == TradeOutcome.SUCCESS


def test_unknown_correction_and_foreign_action_warn(ctx, user, item):
    c = _extend(_scenario("hammer_confirmed"), *[0.01] * 3)
    ok = _act(user, BUY, c, 30)
    eth = _act(user, BUY, c, 30, symbol="ETH")
    early = UserTradeAction(user_id=user.id, symbol="BTC", timeframe=c[0].timeframe,
                            decision=BUY, executed_at=c[0].open_time - timedelta(days=3), price=1.0)
    ghost = EvaluationCorrection(user_id=user.id, action_id=uuid.uuid4(), remove_error=True)
    res = evaluate_trades(ctx, item, c, [ok, eth, early], [ghost])
    assert [e.action_id for e in res.data] == [ok.id]
    assert len(res.warnings) >= 3


def test_deterministic_ids(ctx, user, item):
    c = _extend(_scenario("hammer_confirmed"), *[0.01] * 3)
    actions = [_act(user, BUY, c, 30), _act(user, WAIT, c, 31)]
    a = evaluate_trades(ctx, item, c, actions)
    b = evaluate_trades(ctx, item, c, actions)
    assert [e.id for e in a.data] == [stable_id("trade_eval", x.id) for x in actions]
    assert [e.model_dump() for e in a.data] == [e.model_dump() for e in b.data]
    assert a.signals == []
