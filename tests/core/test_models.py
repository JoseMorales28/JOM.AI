"""Pruebas del esquema de datos unificado (Paso 1)."""

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from jomai.core.models import (
    ActionType,
    AppBlockRule,
    AppCategory,
    ApprovalStatus,
    CalendarEvent,
    Candle,
    DailyContext,
    DailyDeviceActivity,
    EngineName,
    EngineResult,
    Money,
    OrchestratorAction,
    PriorityLevel,
    RegionalSettings,
    RuleOrigin,
    Signal,
    SignalType,
    Task,
    TimeOfDayWindow,
    TimeRange,
    Timeframe,
    WeeklyMenu,
)
from tests.mocks import factories as f


def test_mock_dataset_builds():
    user = f.make_user()
    assert user.regional.timezone == "America/Caracas"
    assert len(f.make_tasks(user)) == 4
    assert len(f.make_events(user)) == 2
    assert len(f.make_weekly_menu(user).meals) == 3
    assert len(f.make_device_activity(user)) == 2
    assert len(f.make_transactions(user)) == 3
    assert len(f.make_candles()) == 30
    assert len(f.make_messages(user)) == 2


def test_invalid_timezone_rejected():
    with pytest.raises(ValidationError):
        RegionalSettings(timezone="Marte/Olympus")


def test_task_levels_are_bounded():
    user = f.make_user()
    with pytest.raises(ValidationError):
        Task(user_id=user.id, title="x", urgency=6)


def test_naive_datetime_rejected():
    with pytest.raises(ValidationError):
        TimeRange(start=datetime(2026, 12, 1, 9), end=datetime(2026, 12, 1, 10))


def test_time_range_order_and_overlap():
    a = TimeRange(start=f.local(2026, 12, 2, 9), end=f.local(2026, 12, 2, 10))
    b = TimeRange(start=f.local(2026, 12, 2, 9, 30), end=f.local(2026, 12, 2, 11))
    c = TimeRange(start=f.local(2026, 12, 2, 10), end=f.local(2026, 12, 2, 11))
    assert a.overlaps(b)
    assert not a.overlaps(c)  # tocarse en el borde no es solapamiento
    with pytest.raises(ValidationError):
        TimeRange(start=f.local(2026, 12, 2, 10), end=f.local(2026, 12, 2, 9))


def test_critical_event_is_never_flexible():
    user = f.make_user()
    ev = CalendarEvent(user_id=user.id, title="Cirugía", is_critical=True, is_flexible=True,
                       time_range=TimeRange(start=f.local(2026, 12, 3, 8), end=f.local(2026, 12, 3, 9)))
    assert ev.is_flexible is False


def test_weekly_menu_must_start_monday():
    user = f.make_user()
    with pytest.raises(ValidationError):
        WeeklyMenu(user_id=user.id, week_start=date(2026, 12, 1))  # martes


def test_ingredient_name_normalized():
    menu = f.make_weekly_menu(f.make_user())
    assert menu.meals[0].recipe.ingredients[0].name == "harina de maíz"


def test_window_crossing_midnight():
    w = TimeOfDayWindow(start=time(22, 30), end=time(6, 30))
    assert w.crosses_midnight
    assert w.contains(time(23, 0)) and w.contains(time(5, 0))
    assert not w.contains(time(12, 0))


def test_money_is_exact_and_currency_safe():
    total = Money(amount=Decimal("0.10")) + Money(amount=Decimal("0.20"))
    assert total.amount == Decimal("0.30")
    with pytest.raises(ValueError):
        Money(amount=Decimal("1"), currency="USD") + Money(amount=Decimal("1"), currency="VES")


def test_incoherent_candle_rejected():
    with pytest.raises(ValidationError):
        Candle(symbol="BTC", timeframe=Timeframe.D1, open_time=f.local(2026, 12, 1),
               open=100, high=99, low=95, close=98, volume=1)


def test_hammer_geometry():
    hammer = f.make_candles()[-1]
    assert hammer.is_bullish
    assert hammer.lower_shadow > 2 * hammer.body


def test_priority_from_score():
    assert PriorityLevel.from_score(0.9) is PriorityLevel.CRITICAL
    assert PriorityLevel.from_score(0.05) is PriorityLevel.NOISE


def test_engine_result_and_orchestrator_contract():
    """Simula el flujo transversal: Motor 2 detecta déficit → Orquestador actúa."""
    user = f.make_user()
    signal = Signal(user_id=user.id, source=EngineName.WELLBEING, type=SignalType.SLEEP_DEFICIT,
                    severity=0.8, payload={"sleep_hours": 5.25, "debt_hours": 2.75})
    rule = AppBlockRule(user_id=user.id, name="Desconexión nocturna",
                        window=TimeOfDayWindow(start=time(22, 0), end=time(6, 30)),
                        blocked_categories=[AppCategory.SOCIAL, AppCategory.GAMES],
                        origin=RuleOrigin.AUTO_ADJUSTED)
    result = EngineResult[list[AppBlockRule]](engine=EngineName.WELLBEING, user_id=user.id,
                                               data=[rule], signals=[signal])
    assert result.signals[0].type is SignalType.SLEEP_DEFICIT

    ctx = DailyContext(user=user, today=date(2026, 12, 2), energy_level=2,
                       active_signals=result.signals, low_energy_mode=True)
    action = OrchestratorAction(user_id=user.id, action_type=ActionType.REPRIORITIZE_TASKS,
                                target_engine=EngineName.DAILY_LIFE, triggered_by=[signal.id],
                                rationale="Dormiste 5h15: solo tareas esenciales hoy.")
    assert ctx.low_energy_mode
    assert action.status is ApprovalStatus.PENDING


def test_models_round_trip_json():
    user = f.make_user()
    for obj in [user, *f.make_tasks(user), f.make_weekly_menu(user), *f.make_transactions(user)]:
        again = type(obj).model_validate_json(obj.model_dump_json())
        assert again == obj


def test_day_plan_models():
    from jomai.core.models import (
        BlockKind,
        DayPlan,
        RescheduleProposal,
        ScheduledBlock,
        UnscheduledTask,
    )

    user = f.make_user()
    task = f.make_tasks(user)[0]
    event = f.make_events(user)[1]
    block = ScheduledBlock(kind=BlockKind.TASK, ref_id=task.id, title=task.title,
                           time_range=TimeRange(start=f.local(2026, 12, 2, 12),
                                                end=f.local(2026, 12, 2, 14)))
    proposal = RescheduleProposal(
        event_id=event.id, original=event.time_range,
        proposed=TimeRange(start=f.local(2026, 12, 2, 19), end=f.local(2026, 12, 2, 20)),
        reason="Choca con otro evento",
    )
    pending = UnscheduledTask(task_id=task.id, title=task.title, reason="no hay hueco suficiente")
    plan = DayPlan(user_id=user.id, day=date(2026, 12, 2), blocks=[block],
                   unscheduled=[pending], proposals=[proposal])

    assert proposal.status == ApprovalStatus.PENDING
    assert block.is_proposed is False
    assert DayPlan.model_validate_json(plan.model_dump_json()) == plan


def test_disconnect_preferences_default_off():
    from jomai.core.models import User

    assert f.make_user().disconnect.daytime_social_block_on_severe_deficit is False
    user = User(name="Ana", email="ana@example.com",
                disconnect={"daytime_social_block_on_severe_deficit": True})
    assert User.model_validate_json(user.model_dump_json()) == user
    assert user.disconnect.daytime_social_block_on_severe_deficit is True


def test_exchange_rate_models():
    from jomai.core.models import ExchangeRate, RateSource, ReportRequest, ReportType

    user = f.make_user()
    assert user.regional.preferred_rate_source == RateSource.BCV
    rate = ExchangeRate(source=RateSource.PARALLEL, base_currency="USD", rate=Decimal("273"),
                        effective_date=date(2026, 11, 1))
    assert rate.quote_currency == "VES"
    assert ExchangeRate.model_validate_json(rate.model_dump_json()) == rate
    with pytest.raises(ValidationError):
        ExchangeRate(source=RateSource.BCV, base_currency="USD", rate=Decimal("0"),
                     effective_date=date(2026, 11, 1))
    request = ReportRequest(user_id=user.id, report_type=ReportType.EXECUTIVE, period="2026-11")
    assert request.rate_source is None

    assert len(f.make_exchange_rates()) == 24
    assert len(f.make_finance_history(user)) == 27
    assert len(f.make_budgets(user)) == 4


# --- Cambios de horario (DST): TimeRange y DailyDeviceActivity comparan en tiempo real ---

NY = ZoneInfo("America/New_York")


def _ny(y: int, m: int, d: int, hh: int, mm: int = 0, fold: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=NY, fold=fold)


def test_time_range_inside_repeated_hour_is_valid():
    # 1/11/2026: 01:30 EDT (05:30Z) → 01:15 EST (06:15Z) son 45 min reales.
    tr = TimeRange(start=_ny(2026, 11, 1, 1, 30), end=_ny(2026, 11, 1, 1, 15, fold=1))
    assert tr.duration == timedelta(minutes=45)


def test_time_range_reversed_in_repeated_hour_rejected():
    # 01:15 EST (06:15Z) → 01:30 EDT (05:30Z): en hora de pared «avanza», en tiempo real no.
    with pytest.raises(ValidationError):
        TimeRange(start=_ny(2026, 11, 1, 1, 15, fold=1), end=_ny(2026, 11, 1, 1, 30))


def test_time_range_duration_is_real_time():
    # 14/3/2027: de 01:00 EST a 04:00 EDT hay 2 h reales (3 h de reloj).
    tr = TimeRange(start=_ny(2027, 3, 14, 1), end=_ny(2027, 3, 14, 4))
    assert tr.duration == timedelta(hours=2)
    # 1/11/2026: de 00:00 EDT a 03:00 EST hay 4 h reales.
    assert TimeRange(start=_ny(2026, 11, 1, 0), end=_ny(2026, 11, 1, 3)).duration == timedelta(hours=4)


def test_time_range_overlaps_in_real_time():
    first = TimeRange(start=_ny(2026, 11, 1, 1, 0), end=_ny(2026, 11, 1, 1, 45))      # 05:00–05:45Z
    second = TimeRange(start=_ny(2026, 11, 1, 1, 0, fold=1),                          # 06:00–06:30Z
                       end=_ny(2026, 11, 1, 1, 30, fold=1))
    assert not first.overlaps(second) and not second.overlaps(first)
    across = TimeRange(start=_ny(2026, 11, 1, 1, 30), end=_ny(2026, 11, 1, 1, 15, fold=1))
    assert across.overlaps(second) and second.overlaps(across)                        # 05:30–06:15Z
    in_utc = TimeRange(start=datetime(2026, 11, 1, 5, 40, tzinfo=UTC),
                       end=datetime(2026, 11, 1, 5, 50, tzinfo=UTC))
    assert first.overlaps(in_utc) and not second.overlaps(in_utc)


def _activity(first: datetime, last: datetime) -> DailyDeviceActivity:
    return DailyDeviceActivity(user_id=f.make_user().id, activity_date=date(2026, 11, 1),
                               first_interaction_at=first, last_interaction_at=last,
                               screen_time_minutes=30)


def test_device_activity_inside_repeated_hour_is_valid():
    # 1/11/2026: 01:30 EDT (05:30Z) → 01:15 EST (06:15Z) son 45 min reales.
    activity = _activity(_ny(2026, 11, 1, 1, 30), _ny(2026, 11, 1, 1, 15, fold=1))
    assert activity.last_interaction_at.fold == 1


def test_device_activity_reversed_in_repeated_hour_rejected():
    # 01:15 EST (06:15Z) → 01:30 EDT (05:30Z): en hora de pared «avanza», en tiempo real no.
    with pytest.raises(ValidationError):
        _activity(_ny(2026, 11, 1, 1, 15, fold=1), _ny(2026, 11, 1, 1, 30))


def test_report_models():
    import jomai.core.models as m

    assert not hasattr(m, "GeneratedReport")
    assert m.ReportType.DETAILED.value == "detailed"
    req = m.ReportRequest(user_id=f.make_user().id, report_type=m.ReportType.DETAILED, period="2026-11")
    assert req.group_by == m.ReportGrouping.CATEGORY and req.nature_filter is None
    assert "include_charts" not in m.ReportRequest.model_fields
    usd = m.Money(amount=Decimal(1))
    rep = m.ComparisonReport(user_id=req.user_id, period="2026-11", currency="USD",
                             rate_source=m.RateSource.BCV, compared_months=[], current_total=usd,
                             average_previous_total=None, total_change=None, series=[],
                             by_category=[], biggest_change=None)
    assert m.ComparisonReport.model_validate_json(rep.model_dump_json()) == rep


def test_coach_models():
    import jomai.core.models as m

    uid, t = f.make_user().id, f.make_candles()[-1].open_time
    buy = m.UserTradeAction(user_id=uid, symbol="BTC", timeframe=m.Timeframe.D1,
                            decision=m.TradeDecision.BUY, executed_at=t, price=100.0)
    assert buy.alert_id is None
    m.UserTradeAction(user_id=uid, symbol="BTC", timeframe=m.Timeframe.D1,
                      decision=m.TradeDecision.WAIT, executed_at=t)  # espera sin precio: válida
    with pytest.raises(ValidationError):  # venta sin precio
        m.UserTradeAction(user_id=uid, symbol="BTC", timeframe=m.Timeframe.D1,
                          decision=m.TradeDecision.SELL, executed_at=t)
    with pytest.raises(ValidationError):  # quitar y reasignar a la vez
        m.EvaluationCorrection(user_id=uid, action_id=buy.id, remove_error=True,
                               error_code=m.TradeErrorCode.NO_PATTERN)
    with pytest.raises(ValidationError):  # corrección vacía
        m.EvaluationCorrection(user_id=uid, action_id=buy.id)
    assert m.TradeErrorCode.NO_CONFIRMATION.value == "ERR_SIN_CONFIRMACION"
    with pytest.raises(ValidationError):
        m.TraderProfile(user_id=uid, precision_index=0.5, learning_factor=0.5, trades_evaluated=0,
                        errors=[], volume_ratio_min=1.5, min_confidence=0.6)


def test_messaging_models():
    from jomai.core.models import (
        ConversationContext,
        MessageAnalysis,
        MessageCategory,
        MessageClassification,
        MessageIntent,
        ProcessingRecord,
        StyleProfile,
    )

    user = f.make_user()
    profile = StyleProfile(user_id=user.id, context=ConversationContext.WORK, avg_words=18,
                           formality=0.6, emoji_rate=0, greetings={"hola {nombre},": 3},
                           lexicon={"dale": 4}, banned_phrases=["en conclusion"])
    assert StyleProfile.model_validate_json(profile.model_dump_json()) == profile
    msg = f.make_inbox(user)[0]
    analysis = MessageAnalysis(message_id=msg.id, context=ConversationContext.WORK,
                               intent=MessageIntent.DELIVERY_CONFIRMATION, importance=8.5,
                               requires_immediate_action=True)
    classification = MessageClassification(message_id=msg.id, priority=PriorityLevel.HIGH,
                                           category=MessageCategory.URGENT, urgency_score=0.85,
                                           requires_reply=True)
    record = ProcessingRecord(user_id=user.id, message_id=msg.id, analysis=analysis,
                              classification=classification)
    assert record.draft is None and record.discarded == []
    assert ProcessingRecord.model_validate_json(record.model_dump_json()) == record
    with pytest.raises(ValidationError):
        analysis.model_copy(update={}).model_validate({**analysis.model_dump(), "importance": 11})
    assert len(f.make_sent_history(user)) >= 20
    assert len(f.make_inbox(user)) >= 8
    assert f.make_comm_tasks(user)
