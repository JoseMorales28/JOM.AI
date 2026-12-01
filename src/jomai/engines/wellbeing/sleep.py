"""Evaluación del sueño a partir de la telemetría del dispositivo (Motor 2).

La noche del día D va de la última interacción de D a la primera de D+1, en la zona
horaria registrada del usuario. Ver
``docs/superpowers/specs/2026-12-01-motor2-sueno-desconexion-design.md`` §6.1.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from jomai.core.models import (
    DailyContext,
    DailyDeviceActivity,
    EngineName,
    EngineResult,
    Signal,
    SignalType,
    SleepAssessment,
    SleepQuality,
)

from .._common import make_signal, stable_id

# Puntuación de rendimiento
W_DURATION, W_ALIGNMENT, W_LATE_SCREEN = 0.60, 0.25, 0.15
ALIGNMENT_ZERO_HOURS = 4.0
"""Con este desfase (o más) respecto al horario objetivo la alineación vale 0."""
LATE_SCREEN_CAP_MINUTES = 120.0

# Calidad según la deuda de la noche (horas)
OPTIMAL_MAX_DEBT, ADEQUATE_MAX_DEBT, DEFICIT_MAX_DEBT = 0.5, 1.5, 3.0
SEVERE_ROLLING_DEBT = 10.0
ROLLING_DAYS = 7

# Señales
DEFICIT_SEVERITY_HOURS = 4.0
HIGH_SCREEN_MINUTES = 360.0
HIGH_DISTRACTING_MINUTES = 180.0
SCREEN_SEVERITY_MINUTES = 720.0
SUGGESTED_ENERGY = {SleepQuality.DEFICIT: 2, SleepQuality.SEVERE_DEFICIT: 1}

MAX_PLAUSIBLE_NIGHT_HOURS = 14.0
"""Una «noche» más larga suele ser un día sin teléfono: se omite en vez de contarla como sueño."""

MINUTES_PER_DAY = 24 * 60


def _minute_of_day(moment: datetime) -> float:
    return moment.hour * 60 + moment.minute + moment.second / 60


def _circular_gap_hours(a: float, b: float) -> float:
    gap = abs(a - b) % MINUTES_PER_DAY
    return min(gap, MINUTES_PER_DAY - gap) / 60


def target_bedtime_at(night_of: date, bedtime: time, tz: ZoneInfo) -> datetime:
    """Hora objetivo de acostarse para la noche D (antes de mediodía ⇒ ya es D+1)."""
    day = night_of if bedtime >= time(12) else night_of + timedelta(days=1)
    return datetime.combine(day, bedtime, tzinfo=tz)


def _target_midpoint(ctx: DailyContext) -> float:
    sleep = ctx.user.sleep
    start = sleep.target_bedtime.hour * 60 + sleep.target_bedtime.minute
    end = sleep.target_wake_time.hour * 60 + sleep.target_wake_time.minute
    length = (end - start) % MINUTES_PER_DAY
    return (start + length / 2) % MINUTES_PER_DAY


def _quality(debt: float, rolling: float) -> SleepQuality:
    if rolling >= SEVERE_ROLLING_DEBT or debt > DEFICIT_MAX_DEBT:
        return SleepQuality.SEVERE_DEFICIT
    if debt > ADEQUATE_MAX_DEBT:
        return SleepQuality.DEFICIT
    if debt > OPTIMAL_MAX_DEBT:
        return SleepQuality.ADEQUATE
    return SleepQuality.OPTIMAL


def _assess_night(
    ctx: DailyContext, day: DailyDeviceActivity, start: datetime, wake: datetime,
    previous: list[SleepAssessment],
) -> SleepAssessment:
    tz = ZoneInfo(ctx.user.regional.timezone)
    prefs = ctx.user.sleep
    elapsed = wake.astimezone(UTC) - start.astimezone(UTC)  # tiempo real, también con DST
    hours = round(elapsed.total_seconds() / 3600, 2)
    debt = round(prefs.target_sleep_hours - hours, 2)

    window_start = day.activity_date - timedelta(days=ROLLING_DAYS - 1)
    recent = [a.sleep_debt_hours for a in previous if a.night_of >= window_start]
    rolling = round(max(0.0, sum(recent) + debt), 2)

    midpoint = _minute_of_day((start.astimezone(UTC) + elapsed / 2).astimezone(tz))
    gap = _circular_gap_hours(midpoint, _target_midpoint(ctx))
    alignment = max(0.0, 1 - gap / ALIGNMENT_ZERO_HOURS)

    target_bed = target_bedtime_at(day.activity_date, prefs.target_bedtime, tz)
    late = max(0.0, (start.astimezone(UTC) - target_bed.astimezone(UTC)).total_seconds() / 60)

    score = (
        W_DURATION * min(hours / prefs.target_sleep_hours, 1.0)
        + W_ALIGNMENT * alignment
        + W_LATE_SCREEN * (1 - min(late / LATE_SCREEN_CAP_MINUTES, 1.0))
    )
    return SleepAssessment(
        id=stable_id("sleep", ctx.user.id, day.activity_date),
        created_at=ctx.now, updated_at=ctx.now,
        user_id=ctx.user.id, night_of=day.activity_date,
        estimated_sleep_start=start, estimated_wake_time=wake,
        estimated_sleep_hours=hours, target_sleep_hours=prefs.target_sleep_hours,
        sleep_debt_hours=debt, rolling_debt_7d_hours=rolling,
        circadian_alignment=round(alignment, 4), late_screen_minutes=round(late, 1),
        performance_score=round(min(max(score, 0.0), 1.0), 4),
        quality=_quality(debt, rolling),
    )


def _signals(
    ctx: DailyContext, latest: SleepAssessment, day: DailyDeviceActivity
) -> list[Signal]:
    signals: list[Signal] = []
    if latest.quality in SUGGESTED_ENERGY:
        severity = (
            1.0 if latest.rolling_debt_7d_hours >= SEVERE_ROLLING_DEBT
            else min(latest.sleep_debt_hours / DEFICIT_SEVERITY_HOURS, 1.0)
        )
        signals.append(make_signal(
            ctx, EngineName.WELLBEING, SignalType.SLEEP_DEFICIT, round(severity, 4), [latest.id],
            {"night_of": latest.night_of.isoformat(), "sleep_hours": latest.estimated_sleep_hours,
             "debt_hours": latest.sleep_debt_hours,
             "rolling_debt_7d_hours": latest.rolling_debt_7d_hours,
             "quality": latest.quality.value},
        ))
        signals.append(make_signal(
            ctx, EngineName.WELLBEING, SignalType.LOW_ENERGY,
            round(1 - latest.performance_score, 4), [latest.id],
            {"suggested_energy_level": SUGGESTED_ENERGY[latest.quality],
             "performance_score": latest.performance_score},
        ))

    distracting = sum(u.minutes for u in day.app_usage if u.category.is_distracting)
    if day.screen_time_minutes > HIGH_SCREEN_MINUTES or distracting > HIGH_DISTRACTING_MINUTES:
        signals.append(make_signal(
            ctx, EngineName.WELLBEING, SignalType.HIGH_SCREEN_TIME,
            round(min(day.screen_time_minutes / SCREEN_SEVERITY_MINUTES, 1.0), 4), [latest.id],
            {"activity_date": day.activity_date.isoformat(),
             "screen_time_minutes": day.screen_time_minutes,
             "distracting_minutes": distracting},
        ))
    return signals


def _merge_devices(records: list[DailyDeviceActivity]) -> DailyDeviceActivity:
    """Une la telemetría de varios dispositivos del mismo día (independiente del orden)."""
    records = sorted(records, key=lambda d: (d.platform, str(d.id)))
    if len(records) == 1:
        return records[0]
    pickups = [d.pickups for d in records if d.pickups is not None]
    return records[0].model_copy(update={
        "first_interaction_at": min(d.first_interaction_at for d in records),
        "last_interaction_at": max(d.last_interaction_at for d in records),
        "screen_time_minutes": min(sum(d.screen_time_minutes for d in records), MINUTES_PER_DAY),
        "pickups": sum(pickups) if pickups else None,
        "app_usage": [u for d in records for u in d.app_usage],
    }, deep=True)


def assess_sleep(
    ctx: DailyContext, activity: list[DailyDeviceActivity]
) -> EngineResult[list[SleepAssessment]]:
    """Evalúa cada noche que la telemetría permite estimar.

    Las señales solo se emiten si la noche más reciente es la de ayer (``ctx.today − 1``);
    la telemetría posterior a ``ctx.today`` se ignora.
    """
    tz = ZoneInfo(ctx.user.regional.timezone)
    warnings: list[str] = []
    grouped: dict[date, list[DailyDeviceActivity]] = {}
    future = 0
    for record in activity:
        if record.activity_date > ctx.today:
            future += 1
            continue
        grouped.setdefault(record.activity_date, []).append(record)
    if future:
        warnings.append(f"Se ignoraron {future} registro(s) de telemetría posteriores a "
                        f"{ctx.today}.")
    by_date = {d: _merge_devices(records) for d, records in grouped.items()}
    days = sorted(by_date.values(), key=lambda d: d.activity_date)
    last_date = days[-1].activity_date if days else None

    assessments: list[SleepAssessment] = []
    source_day: dict[date, DailyDeviceActivity] = {}
    for day in days:
        following = by_date.get(day.activity_date + timedelta(days=1))
        if following is None:
            if day.activity_date != last_date:
                warnings.append(f"Falta la telemetría del día siguiente a {day.activity_date}: "
                                "no se puede estimar esa noche.")
            continue
        start = day.last_interaction_at.astimezone(tz)
        wake = following.first_interaction_at.astimezone(tz)
        if wake <= start:
            warnings.append(f"Noche del {day.activity_date} incoherente (despertar antes de "
                            "acostarse); se omite.")
            continue
        hours = (wake.astimezone(UTC) - start.astimezone(UTC)).total_seconds() / 3600
        if hours > MAX_PLAUSIBLE_NIGHT_HOURS:
            warnings.append(f"Noche del {day.activity_date} de {hours:.1f} h: probablemente un "
                            "periodo sin usar el teléfono, no sueño; se omite.")
            continue
        assessments.append(_assess_night(ctx, day, start, wake, assessments))
        source_day[day.activity_date] = day

    signals: list[Signal] = []
    if assessments:
        latest = assessments[-1]
        if latest.night_of == ctx.today - timedelta(days=1):
            signals = _signals(ctx, latest, source_day[latest.night_of])
        else:
            warnings.append(f"Telemetría desactualizada: la última noche evaluable es la del "
                            f"{latest.night_of}; no se emiten señales para hoy.")
    return EngineResult[list[SleepAssessment]](
        engine=EngineName.WELLBEING, user_id=ctx.user.id, data=assessments,
        signals=signals, warnings=warnings,
    )
