"""Pruebas del Motor 4 — coach de trading (evaluación, perfil, feedback)."""

import uuid
from datetime import date, timedelta

import pytest

from jomai.core.models import (
    Candle,
    DailyContext,
    ErrorAttribution,
    EvaluationCorrection,
    FeedbackLevel,
    TradeDecision,
    TradeErrorCode,
    TradeEvaluation,
    TradeOutcome,
    TraderProfile,
    UserTradeAction,
    WatchlistItem,
)
from jomai.engines._common import stable_id
from jomai.engines.market import (
    build_trader_profile,
    evaluate_trades,
    generate_trade_alerts,
    run_coach,
    thresholds_for,
)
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


# --- Perfil, recurrencia y umbrales -------------------------------------------


def _ev(user, decision: TradeDecision, magnitude: float, code: TradeErrorCode | None) -> TradeEvaluation:
    return TradeEvaluation(user_id=user.id, action_id=uuid.uuid4(), symbol="BTC",
                           timeframe=f.make_candles()[0].timeframe, decision=decision,
                           expected_decision=WAIT, error_code=code, error_magnitude=magnitude,
                           attribution=ErrorAttribution.USER if code else ErrorAttribution.NONE)


def test_precision_fold(ctx, user):
    evs = [_ev(user, BUY, 0.75, E.NO_CONFIRMATION), _ev(user, BUY, 0, None),
           _ev(user, SELL, 1.0, E.AGAINST_PATTERN)]
    profile = build_trader_profile(ctx, evs).data
    assert profile.precision_index == 0.448  # 0.5 → 0.4437 → 0.5271 → 0.448
    assert (profile.trades_evaluated, profile.learning_factor) == (3, 0.15)


def test_error_never_raises_precision(ctx, user):
    for n_good in range(0, 12, 3):
        prefix = [_ev(user, BUY, 0, None) for _ in range(n_good)]
        before = build_trader_profile(ctx, prefix).data.precision_index
        for code in E:
            after = build_trader_profile(ctx, [*prefix, _ev(user, BUY, 0.3, code)]).data
            assert after.precision_index <= before
        waited = build_trader_profile(ctx, [*prefix, _ev(user, WAIT, 0, None)]).data
        assert waited.precision_index == before


def test_empty_history(ctx, user):
    p = build_trader_profile(ctx, []).data
    assert (p.precision_index, p.errors, p.volume_ratio_min, p.min_confidence, p.trades_evaluated) == (
        0.5, [], 1.5, 0.6, 0)


def test_recurrent_no_confirmation(ctx, user):
    p = build_trader_profile(ctx, [_ev(user, BUY, 0.75, E.NO_CONFIRMATION)] * 3).data
    [err] = p.errors
    assert (err.code, err.frequency, err.is_recurrent) == (E.NO_CONFIRMATION, 3, True)
    assert p.volume_ratio_min == pytest.approx(1.725) and p.min_confidence == 0.6


def test_recurrent_no_pattern(ctx, user):
    p = build_trader_profile(ctx, [_ev(user, BUY, 0.8, E.NO_PATTERN)] * 3).data
    assert (p.min_confidence, p.volume_ratio_min) == (pytest.approx(0.65), 1.5)
    both = [_ev(user, BUY, 0.8, E.NO_PATTERN)] * 3 + [_ev(user, BUY, 0.5, E.WEAK_PATTERN)] * 3
    assert build_trader_profile(ctx, both).data.min_confidence == pytest.approx(0.65)
    two = build_trader_profile(ctx, [_ev(user, BUY, 0.8, E.NO_PATTERN)] * 2).data
    assert two.errors[0].is_recurrent is False and two.min_confidence == 0.6


def test_window_of_20(ctx, user):
    evs = [_ev(user, BUY, 0.75, E.NO_CONFIRMATION)] * 3 + [_ev(user, BUY, 0, None)] * 20
    p = build_trader_profile(ctx, evs).data
    assert p.errors == [] and p.volume_ratio_min == 1.5


def test_invalid_learning_factor(ctx, user):
    with pytest.raises(ValueError):
        build_trader_profile(ctx, [], learning_factor=0.05)


def test_personalized_thresholds_block_alert(ctx, user, item):
    candles = list(_scenario("morning_star"))
    candles[29] = candles[29].model_copy(update={"volume": 1_600})  # ratio de volumen 1,6
    assert len(generate_trade_alerts(ctx, item, candles).data) == 1
    strict = TraderProfile(user_id=user.id, precision_index=0.5, learning_factor=0.15,
                           trades_evaluated=6, errors=[], volume_ratio_min=1.725,
                           min_confidence=0.65)
    assert generate_trade_alerts(ctx, item, candles, thresholds=thresholds_for(strict)).data == []


# --- Feedback, run_coach e historial simulado ----------------------------------


@pytest.fixture
def report(ctx, user, item):
    candles = f.make_coach_candles()
    actions, corrections, notes = f.make_trading_history(user, candles)
    return run_coach(ctx, item, candles, actions, corrections, notes), notes


def test_history_covers_catalog(report):
    res, _ = report
    r = res.data
    codes = [e.error_code for e in r.evaluations]
    assert set(TradeErrorCode) <= set(codes) and codes.count(E.NO_CONFIRMATION) >= 3
    assert any(e.attribution == ErrorAttribution.MARKET for e in r.evaluations)
    assert any(e.missed_opportunity for e in r.evaluations)
    assert any(e.corrected for e in r.evaluations)
    assert any(e.outcome == TradeOutcome.SUCCESS and e.error_code is None
               and e.decision != WAIT for e in r.evaluations)
    assert len(r.feedback) == len(r.evaluations) and len(r.evaluations) >= 10
    assert [fb.action_id for fb in r.feedback] == [e.action_id for e in r.evaluations]


def test_feedback_levels(report):
    r = report[0].data
    pairs = list(zip(r.evaluations, r.feedback, strict=True))
    good = next(fb for ev, fb in pairs if ev.error_code is None and ev.decision != WAIT
                and ev.outcome == TradeOutcome.SUCCESS)
    assert good.level == FeedbackLevel.POSITIVE and "objetivo" in good.message
    market = next(fb for ev, fb in pairs if ev.attribution == ErrorAttribution.MARKET)
    assert market.level == FeedbackLevel.INFO and "No cuenta en tu contra" in market.message
    first_error = next(fb for ev, fb in pairs if ev.error_code is not None)
    assert first_error.level == FeedbackLevel.WARNING
    missed = next(fb for ev, fb in pairs if ev.missed_opportunity)
    assert missed.level == FeedbackLevel.INFO and "habría alcanzado el objetivo" in missed.message


def test_historical_warning_quotes_note(report):
    res, notes = report
    r = res.data
    pairs = [(ev, fb) for ev, fb in zip(r.evaluations, r.feedback, strict=True)
             if ev.error_code == E.NO_CONFIRMATION]
    _, third = pairs[2]
    assert third.level == FeedbackLevel.HISTORICAL_WARNING
    assert "Has repetido este error 3 veces" in third.message
    note = max((n for n in notes if n.error_code == E.NO_CONFIRMATION), key=lambda n: n.created_at)
    assert third.user_note == note
    assert "Tu nota del" in third.message and note.text in third.message
    assert third.next_signal_adjustment == "Exigir volumen +15 % antes de notificarte una alerta."
    assert pairs[0][1].next_signal_adjustment is None


def test_run_coach_no_signals_and_profile(ctx, report):
    res, _ = report
    assert res.signals == []
    assert res.data.profile == build_trader_profile(ctx, res.data.evaluations).data
    assert res.data.profile.volume_ratio_min == pytest.approx(1.725)


def test_corrected_trade_without_pattern_feedback(report):
    r = report[0].data
    ev, fb = next((e, fb) for e, fb in zip(r.evaluations, r.feedback, strict=True) if e.corrected)
    assert ev.pattern is None and ev.attribution == ErrorAttribution.MARKET
    assert "patrón" not in fb.message and "tu corrección" in fb.message
    assert "No cuenta en tu contra" in fb.message
