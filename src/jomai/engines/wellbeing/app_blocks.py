"""Ajuste automático del bloqueo de apps ante déficit de sueño (Motor 2).

A) Siempre ante déficit: bloqueo nocturno de apps que distraen desde un rato antes de
   la hora objetivo de dormir hasta la de despertar (30 min déficit / 60 min severo).
B) Opcional (interruptor del usuario) ante déficit severo: pausa diurna de redes sociales.

Las reglas nacen con ``origin=AUTO_ADJUSTED`` y caducan solas (``valid_until``).
Ver ``docs/superpowers/specs/2026-12-01-motor2-sueno-desconexion-design.md`` §6.2.
"""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from jomai.core.models import (
    AppBlockRule,
    AppCategory,
    DailyContext,
    EngineName,
    EngineResult,
    RuleOrigin,
    SleepAssessment,
    SleepQuality,
    TimeOfDayWindow,
)

from .._common import stable_id
from .sleep import target_bedtime_at

NIGHT_RULE_NAME = "Desconexión nocturna automática"
DAY_RULE_NAME = "Pausa de redes sociales"

WIND_DOWN_MINUTES = {SleepQuality.DEFICIT: 30, SleepQuality.SEVERE_DEFICIT: 60}
NIGHT_BLOCKED = [AppCategory.SOCIAL, AppCategory.ENTERTAINMENT, AppCategory.GAMES, AppCategory.NEWS]
DAY_BLOCKED = [AppCategory.SOCIAL]


def _next_at(after: datetime, moment: time) -> datetime:
    """Primera ocurrencia de la hora local ``moment`` posterior a ``after``."""
    candidate = datetime.combine(after.date(), moment, tzinfo=after.tzinfo)
    return candidate if candidate > after else candidate + timedelta(days=1)


def _rule(ctx: DailyContext, name: str, start: datetime, end: datetime,
          blocked: list[AppCategory], valid_until: datetime, reason: str) -> AppBlockRule:
    return AppBlockRule(
        id=stable_id("app-block", ctx.user.id, name, ctx.today),
        created_at=ctx.now, updated_at=ctx.now, user_id=ctx.user.id, name=name,
        window=TimeOfDayWindow(start=start.time(), end=end.time()),
        # Día en que EMPIEZA la ventana (con hora de dormir pasada la medianoche es mañana).
        days_of_week=[start.weekday()], blocked_categories=blocked,
        origin=RuleOrigin.AUTO_ADJUSTED, reason=reason, valid_until=valid_until,
    )


def adjust_app_blocks(
    ctx: DailyContext, assessment: SleepAssessment, existing_rules: list[AppBlockRule]
) -> EngineResult[list[AppBlockRule]]:
    """Devuelve las reglas automáticas a aplicar hoy: las previas desactivadas y las nuevas.

    Las reglas creadas por el usuario nunca se modifican ni se devuelven.
    """
    minutes = WIND_DOWN_MINUTES.get(assessment.quality)
    if minutes is None:
        return EngineResult[list[AppBlockRule]](
            engine=EngineName.WELLBEING, user_id=ctx.user.id, data=[])

    tz = ZoneInfo(ctx.user.regional.timezone)
    prefs = ctx.user.sleep
    severe = assessment.quality == SleepQuality.SEVERE_DEFICIT
    if assessment.sleep_debt_hours > 0:
        debt = f"{assessment.sleep_debt_hours:g} h la noche del {assessment.night_of:%d/%m}"
    else:  # severo por deuda acumulada aunque anoche durmió bien
        debt = f"{assessment.rolling_debt_7d_hours:g} h acumulado en 7 días"

    night_start = target_bedtime_at(ctx.today, prefs.target_bedtime, tz) - timedelta(
        minutes=minutes)
    wake = _next_at(night_start, prefs.target_wake_time)
    new = [_rule(
        ctx, NIGHT_RULE_NAME, night_start, wake, NIGHT_BLOCKED, wake,
        f"Déficit de sueño de {debt}: se adelanta la desconexión {minutes} min para proteger "
        "tu descanso.",
    )]

    if severe and ctx.user.disconnect.daytime_social_block_on_severe_deficit:
        day_start = datetime.combine(ctx.today, prefs.target_wake_time, tzinfo=tz)
        if day_start < night_start:
            new.append(_rule(
                ctx, DAY_RULE_NAME, day_start, night_start, DAY_BLOCKED, night_start,
                f"Déficit severo de sueño ({debt}): pausa de redes sociales durante el día "
                "para cuidar tu energía (opción activada por ti).",
            ))

    # Las automáticas anteriores se desactivan, salvo las que esta ejecución vuelve a emitir
    # (mismo id determinista): así re-ejecutar el mismo día es idempotente.
    new_ids = {r.id for r in new}
    replaced = [
        r.model_copy(update={"active": False, "updated_at": ctx.now}, deep=True)
        for r in existing_rules
        if r.origin == RuleOrigin.AUTO_ADJUSTED and r.active and r.id not in new_ids
    ]
    return EngineResult[list[AppBlockRule]](
        engine=EngineName.WELLBEING, user_id=ctx.user.id, data=[*replaced, *new])
