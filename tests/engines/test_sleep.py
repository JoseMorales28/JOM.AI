"""Pruebas del Motor 2 — evaluación del sueño a partir de la telemetría."""

from datetime import UTC, date, datetime, timedelta

import pytest

from jomai.core.models import (
    DailyContext,
    DailyDeviceActivity,
    EngineName,
    SignalType,
    SleepQuality,
)
from jomai.engines.wellbeing import assess_sleep
from tests.mocks import factories as f


@pytest.fixture
def ctx(user):
    return DailyContext(user=user, today=date(2026, 12, 1), now=f.local(2026, 12, 1, 8))


def _series(user, start: date, nights: list[tuple[datetime, datetime]], screen: float = 120):
    """Actividad diaria a partir de noches (acostarse, despertar)."""
    days = []
    first = f.local(start.year, start.month, start.day, 7)
    for i, (sleep_at, wake_at) in enumerate(nights):
        days.append(DailyDeviceActivity(user_id=user.id, activity_date=start + timedelta(days=i),
                                        first_interaction_at=first, last_interaction_at=sleep_at,
                                        screen_time_minutes=screen))
        first = wake_at
    last_day = start + timedelta(days=len(nights))
    days.append(DailyDeviceActivity(
        user_id=user.id, activity_date=last_day, first_interaction_at=first,
        last_interaction_at=f.local(last_day.year, last_day.month, last_day.day, 21),
        screen_time_minutes=screen))
    return days


def _night(day: date, hours: float) -> tuple[datetime, datetime]:
    """Noche que termina a las 07:00 del día siguiente y dura ``hours``."""
    nxt = day + timedelta(days=1)
    wake = f.local(nxt.year, nxt.month, nxt.day, 7)
    return wake - timedelta(hours=hours), wake


def _signal(result, kind: SignalType):
    found = [s for s in result.signals if s.type == kind]
    return found[0] if found else None


START = date(2026, 11, 24)


def test_factory_night(ctx, user):
    result = assess_sleep(ctx, f.make_device_activity(user))
    assert result.engine == EngineName.WELLBEING and result.warnings == []
    [a] = result.data
    assert a.night_of == date(2026, 11, 30)
    assert a.estimated_sleep_start == f.local(2026, 12, 1, 1, 30)
    assert a.estimated_wake_time == f.local(2026, 12, 1, 6, 45)
    assert a.estimated_sleep_hours == 5.25
    assert a.sleep_debt_hours == 2.75
    assert a.rolling_debt_7d_hours == 2.75
    assert a.circadian_alignment == pytest.approx(0.71875, abs=1e-4)
    assert a.late_screen_minutes == 150
    assert a.performance_score == 0.5734
    assert a.quality == SleepQuality.DEFICIT


def test_factory_signals(ctx, user):
    result = assess_sleep(ctx, f.make_device_activity(user))
    assert _signal(result, SignalType.SLEEP_DEFICIT).severity == 0.6875
    low = _signal(result, SignalType.LOW_ENERGY)
    assert low.severity == pytest.approx(0.4266)
    assert low.payload["suggested_energy_level"] == 2
    assert _signal(result, SignalType.HIGH_SCREEN_TIME).severity == pytest.approx(0.5694, abs=1e-4)


@pytest.mark.parametrize("hours, quality", [
    (7.5, SleepQuality.OPTIMAL), (6.5, SleepQuality.ADEQUATE),
    (5.0, SleepQuality.DEFICIT), (4.5, SleepQuality.SEVERE_DEFICIT),
])
def test_quality_thresholds(ctx, user, hours, quality):
    [a] = assess_sleep(ctx, _series(user, START, [_night(START, hours)])).data
    assert a.quality == quality


def test_rolling_debt_escalates_to_severe(ctx, user):
    nights = [_night(START + timedelta(days=i), 6) for i in range(5)]
    today = START + timedelta(days=5)
    ctx = ctx.model_copy(update={"today": today, "now": f.local(today.year, today.month, today.day, 8)})
    result = assess_sleep(ctx, _series(user, START, nights))
    last = result.data[-1]
    assert last.rolling_debt_7d_hours == 10
    assert last.quality == SleepQuality.SEVERE_DEFICIT
    assert _signal(result, SignalType.SLEEP_DEFICIT).severity == 1.0
    assert _signal(result, SignalType.LOW_ENERGY).payload["suggested_energy_level"] == 1


def test_surplus_offsets_debt_not_below_zero(ctx, user):
    nights = [_night(START + timedelta(days=i), 9) for i in range(3)]
    assert all(a.rolling_debt_7d_hours == 0 for a in assess_sleep(ctx, _series(user, START, nights)).data)


def test_missing_day_skipped_with_warning(ctx, user):
    days = _series(user, START, [_night(START + timedelta(days=i), 7) for i in range(4)])
    del days[2]  # falta el 26/11: la noche del 25/11 no se puede estimar
    ctx = ctx.model_copy(update={"today": date(2026, 11, 28), "now": f.local(2026, 11, 28, 8)})
    result = assess_sleep(ctx, days)
    assert [a.night_of for a in result.data] == [date(2026, 11, 24), date(2026, 11, 27)]
    assert len(result.warnings) == 1


def test_early_bedtime_no_late_screen(ctx, user):
    sleep_at = f.local(2026, 11, 24, 22)
    [a] = assess_sleep(ctx, _series(user, START, [(sleep_at, f.local(2026, 11, 25, 6))])).data
    assert a.late_screen_minutes == 0


def test_utc_timestamps_equivalent(ctx, user):
    local = f.make_device_activity(user)
    utc = [d.model_copy(update={"first_interaction_at": d.first_interaction_at.astimezone(UTC),
                                "last_interaction_at": d.last_interaction_at.astimezone(UTC)})
           for d in local]
    assert assess_sleep(ctx, local).data == assess_sleep(ctx, utc).data


def test_no_signals_when_rested(ctx, user):
    nights = [(f.local(2026, 11, 24, 23), f.local(2026, 11, 25, 7))]
    result = assess_sleep(ctx, _series(user, START, nights))
    assert result.data[0].quality == SleepQuality.OPTIMAL
    assert result.signals == []


def test_deterministic(ctx, user):
    activity = f.make_device_activity(user)
    a, b = assess_sleep(ctx, activity), assess_sleep(ctx, activity)
    assert a.data == b.data and a.signals == b.signals


# --- Correcciones de la revisión final ---------------------------------------


def _day(user, d: date, first: datetime, last: datetime, screen: float = 120, **kw):
    return DailyDeviceActivity(user_id=user.id, activity_date=d, first_interaction_at=first,
                               last_interaction_at=last, screen_time_minutes=screen, **kw)


def test_implausible_long_night_skipped(ctx, user):
    L = f.local
    days = [
        _day(user, date(2026, 11, 28), L(2026, 11, 28, 7), L(2026, 11, 28, 22)),
        _day(user, date(2026, 11, 29), L(2026, 11, 29, 7), L(2026, 11, 29, 8)),   # +25 h
        _day(user, date(2026, 11, 30), L(2026, 11, 30, 9), L(2026, 11, 30, 23)),
        _day(user, date(2026, 12, 1), L(2026, 12, 1, 7), L(2026, 12, 1, 22)),
    ]
    days[0] = days[0].model_copy(update={"last_interaction_at": L(2026, 11, 28, 15)})  # +16 h
    result = assess_sleep(ctx, days)
    assert [a.night_of for a in result.data] == [date(2026, 11, 30)]
    assert len(result.warnings) == 2


def test_duplicate_dates_merged_order_independent(ctx, user):
    from jomai.core.models import DevicePlatform

    phone = f.make_device_activity(user)
    tablet = [_day(user, date(2026, 11, 30), f.local(2026, 11, 30, 9), f.local(2026, 11, 30, 19),
                   screen=60, platform=DevicePlatform.IOS),
              _day(user, date(2026, 12, 1), f.local(2026, 12, 1, 10), f.local(2026, 12, 1, 20),
                   screen=30, platform=DevicePlatform.IOS)]
    a = assess_sleep(ctx, phone + tablet)
    b = assess_sleep(ctx, tablet + phone)
    assert a.data == b.data and a.signals == b.signals
    assert a.data[0].estimated_sleep_hours == 5.25  # mínimo inicio / máximo fin entre dispositivos


def test_signals_only_for_last_night(user):
    stale = DailyContext(user=user, today=date(2026, 12, 5), now=f.local(2026, 12, 5, 8))
    result = assess_sleep(stale, f.make_device_activity(user))
    assert len(result.data) == 1
    assert result.signals == []
    assert any("desactualizada" in w for w in result.warnings)


def test_future_activity_ignored(ctx, user):
    future = _day(user, date(2026, 12, 2), f.local(2026, 12, 2, 6), f.local(2026, 12, 2, 23))
    result = assess_sleep(ctx, [*f.make_device_activity(user), future])
    assert [a.night_of for a in result.data] == [date(2026, 11, 30)]
    assert {s.type for s in result.signals} >= {SignalType.SLEEP_DEFICIT}
    assert len(result.warnings) == 1


def test_dst_night_uses_real_elapsed_time(user):
    from zoneinfo import ZoneInfo

    ny = ZoneInfo("America/New_York")
    nyc = user.model_copy(update={"regional": user.regional.model_copy(
        update={"timezone": "America/New_York"})})
    c = DailyContext(user=nyc, today=date(2026, 11, 1), now=datetime(2026, 11, 1, 9, tzinfo=ny))
    days = [
        _day(nyc, date(2026, 10, 31), datetime(2026, 10, 31, 7, tzinfo=ny),
             datetime(2026, 10, 31, 23, tzinfo=ny)),
        _day(nyc, date(2026, 11, 1), datetime(2026, 11, 1, 7, tzinfo=ny),
             datetime(2026, 11, 1, 22, tzinfo=ny)),
    ]
    [a] = assess_sleep(c, days).data
    assert a.estimated_sleep_hours == 9.0  # se atrasa el reloj: 23:00 → 07:00 son 9 h reales
