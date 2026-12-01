"""Plan del día sin solapamientos (Motor 1).

1. Ventana del día: de la hora de despertar a la de dormir (hora local del usuario).
2. Eventos del día con su margen (``buffer_minutes``) como ocupación.
3. Conflictos: se propone mover el evento flexible (nunca un crítico); las propuestas
   nacen en ``PENDING`` y emiten ``SCHEDULE_CONFLICT``.
4. Tareas priorizadas colocadas en los huecos libres.

Toda la aritmética de intervalos se hace en UTC (tiempo real): sumar o comparar dos
``datetime`` con el mismo ``ZoneInfo`` opera en hora de pared, lo que en zonas con
cambio de horario alarga o acorta los bloques y rompe las comparaciones de huecos.
Las horas locales (despertar, dormir, horario laboral, horas pico) se convierten a UTC
al entrar y los resultados se devuelven en hora local del usuario.

Ver ``docs/superpowers/specs/2026-12-01-motor1-vida-diaria-design.md`` §6.2.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from jomai.core.models import (
    BlockKind,
    CalendarEvent,
    DailyContext,
    DayPlan,
    EngineName,
    EngineResult,
    RescheduleProposal,
    ScheduledBlock,
    Signal,
    SignalType,
    Task,
    TaskCategory,
    TaskStatus,
    TimeRange,
    UnscheduledTask,
)

from .._common import make_signal, stable_id
from .prioritization import prioritize_tasks

Interval = tuple[datetime, datetime]
"""Intervalo semiabierto ``[inicio, fin)``, siempre en UTC."""

ROUND_MINUTES = 5

SEVERITY_PROPOSAL = 0.4
SEVERITY_UNRESOLVED = 0.8
SEVERITY_BOTH_CRITICAL = 1.0

HIGH_ENERGY_LEVEL = 4
"""Desde este ``energy_required`` la tarea se intenta colocar en horas pico."""
RISK_HORIZON_HOURS = 48
RISK_CRITICAL_HOURS = 24
SEVERITY_RISK_CRITICAL = 1.0
SEVERITY_RISK_HIGH = 0.7

REASON_NO_GAP = "no hay hueco suficiente"
REASON_AFTER_DEADLINE = "no cabe antes de la fecha límite"
REASON_DAY_OVER = "el día ya terminó"


# ---------------------------------------------------------------------------
# Utilidades de tiempo e intervalos
# ---------------------------------------------------------------------------


def _tz(ctx: DailyContext) -> ZoneInfo:
    return ZoneInfo(ctx.user.regional.timezone)


def _utc(moment: datetime) -> datetime:
    return moment.astimezone(UTC)


def _local(moment: datetime, tz: ZoneInfo) -> datetime:
    """Instante en hora local del usuario, con su desfase fijo.

    Se usa un desfase fijo y no el ``ZoneInfo``: Python compara en hora de pared dos
    ``datetime`` con el mismo ``ZoneInfo``, y en la hora repetida del cambio de horario
    un bloque 01:30 EDT → 01:15 EST parecería terminar antes de empezar.
    """
    local = moment.astimezone(tz)
    return local.replace(tzinfo=timezone(local.utcoffset()))


def _local_range(interval: Interval, tz: ZoneInfo) -> TimeRange:
    return TimeRange(start=_local(interval[0], tz), end=_local(interval[1], tz))


def _at(day: date, moment: time, tz: ZoneInfo) -> datetime:
    """Hora de pared ``moment`` del día local ``day``, como instante UTC.

    Si la hora se repite (fin del DST) se toma la primera aparición; si no existe
    (inicio del DST) se interpreta con el desfase anterior al salto.
    """
    return _utc(datetime.combine(day, moment, tzinfo=tz))


def _ceil_minutes(moment: datetime, step: int = ROUND_MINUTES) -> datetime:
    """Redondea hacia arriba un instante UTC (los desfases reales son múltiplos de 5 min)."""
    floored = moment.replace(second=0, microsecond=0)
    floored -= timedelta(minutes=floored.minute % step)
    return floored if floored == moment else floored + timedelta(minutes=step)


def _local_span(day: date, start: time, end: time, tz: ZoneInfo) -> Interval:
    """Ventana diaria definida en hora local (en UTC); si ``end <= start`` termina al día
    siguiente, a esa misma hora de reloj."""
    begin = _at(day, start, tz)
    finish = _at(day, end, tz)
    if finish <= begin:
        finish = _at(day + timedelta(days=1), end, tz)
    return begin, finish


def _overlaps(a: Interval, b: Interval) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def _subtract(base: list[Interval], busy: list[Interval]) -> list[Interval]:
    """Resta los intervalos ``busy`` de ``base`` (resultado ordenado)."""
    free = sorted(base)
    for b_start, b_end in sorted(busy):
        next_free: list[Interval] = []
        for f_start, f_end in free:
            if b_end <= f_start or b_start >= f_end:
                next_free.append((f_start, f_end))
                continue
            if f_start < b_start:
                next_free.append((f_start, b_start))
            if b_end < f_end:
                next_free.append((b_end, f_end))
        free = next_free
    return free


def _intersect(base: list[Interval], limit: Interval) -> list[Interval]:
    out = []
    for start, end in base:
        s, e = max(start, limit[0]), min(end, limit[1])
        if s < e:
            out.append((s, e))
    return out


# ---------------------------------------------------------------------------
# Ventana del día
# ---------------------------------------------------------------------------


def _full_window(ctx: DailyContext) -> Interval:
    sleep = ctx.user.sleep
    return _local_span(ctx.today, sleep.target_wake_time, sleep.target_bedtime, _tz(ctx))


def _open_window(ctx: DailyContext) -> Interval | None:
    start, end = _full_window(ctx)
    now = _utc(ctx.now)
    if now >= end:
        return None
    if now > start:
        start = _ceil_minutes(now)
    if start >= end:
        return None
    return start, end


def day_window(ctx: DailyContext) -> TimeRange | None:
    """Tramo del día aún disponible para planificar, o ``None`` si el día ya terminó.

    Va de la hora de despertar a la de dormir; si ``ctx.now`` cae dentro, empieza en
    ``now`` redondeado hacia arriba a múltiplos de 5 minutos. Se devuelve en hora local.
    """
    window = _open_window(ctx)
    return _local_range(window, _tz(ctx)) if window else None


# ---------------------------------------------------------------------------
# Eventos y conflictos
# ---------------------------------------------------------------------------


@dataclass
class _Slot:
    """Posición (actual o propuesta) de un evento dentro del plan (instantes en UTC)."""

    event: CalendarEvent
    start: datetime
    end: datetime
    proposal: RescheduleProposal | None = None

    @property
    def buffer(self) -> timedelta:
        return timedelta(minutes=self.event.buffer_minutes)

    @property
    def occupancy(self) -> Interval:
        return self.start - self.buffer, self.end + self.buffer

    def movable(self, now: datetime) -> bool:
        """Flexible, no crítico y todavía no empezado (lo pasado o en curso no se mueve)."""
        return self.event.is_flexible and not self.event.is_critical and self.start >= now


def _signal(
    ctx: DailyContext,
    kind: SignalType,
    severity: float,
    ids: list[uuid.UUID],
    payload: dict[str, Any],
) -> Signal:
    return make_signal(ctx, EngineName.DAILY_LIFE, kind, severity, ids, payload)


def _find_event_slot(slot: _Slot, others: list[_Slot], window: Interval | None) -> Interval | None:
    """Primer hueco (duración + márgenes) en o después del inicio original; si no hay,
    el primero del día."""
    if window is None:
        return None
    duration = slot.end - slot.start
    gaps = _subtract([window], [o.occupancy for o in others])
    original_start = _utc(slot.event.time_range.start)
    for not_before in (original_start, window[0]):
        for gap_start, gap_end in gaps:
            start = max(gap_start + slot.buffer, not_before)
            if start + duration + slot.buffer <= gap_end:
                return start, start + duration
    return None


def _resolve_events(
    ctx: DailyContext, events: list[CalendarEvent], window: Interval | None
) -> tuple[list[_Slot], list[Signal]]:
    full = _full_window(ctx)
    now = _utc(ctx.now)
    tz = _tz(ctx)
    slots = [_Slot(e, _utc(e.time_range.start), _utc(e.time_range.end)) for e in events]
    slots = [s for s in slots if _overlaps((s.start, s.end), full)]
    slots.sort(key=lambda s: (s.start, s.event.title, str(s.event.id)))
    signals: list[Signal] = []

    for i, current in enumerate(slots):
        for earlier in slots[:i]:
            if not _overlaps(current.occupancy, earlier.occupancy):
                continue
            if current.end <= now and earlier.end <= now:
                continue  # conflicto ya pasado: nada que proponer ni avisar
            # Se mueve el movible; si ambos lo son, el que empieza más tarde (current).
            mover = (
                current if current.movable(now)
                else earlier if earlier.movable(now)
                else None
            )
            other = earlier if mover is current else current
            ids = [current.event.id, earlier.event.id]
            if mover is None:
                both_critical = current.event.is_critical and earlier.event.is_critical
                signals.append(_signal(
                    ctx, SignalType.SCHEDULE_CONFLICT,
                    SEVERITY_BOTH_CRITICAL if both_critical else SEVERITY_UNRESOLVED, ids,
                    {"reason": "Dos eventos no movibles se solapan.",
                     "events": [earlier.event.title, current.event.title]},
                ))
                continue
            new = _find_event_slot(mover, [s for s in slots if s is not mover], window)
            if new is None:
                signals.append(_signal(
                    ctx, SignalType.SCHEDULE_CONFLICT, SEVERITY_UNRESOLVED, ids,
                    {"reason": f"No hay hueco libre para mover «{mover.event.title}».",
                     "events": [earlier.event.title, current.event.title]},
                ))
                continue
            mover.start, mover.end = new
            proposed = _local_range(new, tz)
            mover.proposal = RescheduleProposal(
                id=stable_id(mover.event.id, proposed.start.isoformat()),
                event_id=mover.event.id,
                original=mover.event.time_range,
                proposed=proposed,
                reason=f"Se solapa con «{other.event.title}».",
            )
            signals.append(_signal(
                ctx, SignalType.SCHEDULE_CONFLICT, SEVERITY_PROPOSAL, ids,
                {"proposal_id": str(mover.proposal.id), "event": mover.event.title,
                 "conflicts_with": other.event.title,
                 "proposed_start": proposed.start.isoformat()},
            ))
    return slots, signals


# ---------------------------------------------------------------------------
# Colocación de tareas
# ---------------------------------------------------------------------------


def _allowed_gaps(ctx: DailyContext, task: Task, free: list[Interval]) -> list[Interval]:
    """Huecos donde puede ir la tarea según el horario laboral."""
    work = ctx.user.work
    if ctx.today.weekday() not in work.workdays:
        return free
    span = _local_span(ctx.today, work.window.start, work.window.end, _tz(ctx))
    if task.category == TaskCategory.WORK:
        return _intersect(free, span)
    return _subtract(free, [span])


def _candidates(ctx: DailyContext, task: Task, gap: Interval) -> list[datetime]:
    """Inicios posibles dentro de un hueco: su comienzo y, para tareas exigentes,
    cada hora pico que caiga dentro."""
    starts = [gap[0]]
    if task.energy_required >= HIGH_ENERGY_LEVEL:
        tz = _tz(ctx)
        for offset in (0, 1):  # la ventana puede cruzar la medianoche
            day = ctx.today + timedelta(days=offset)
            for hour in ctx.user.peak_energy_hours:
                moment = _at(day, time(hour), tz)
                if gap[0] < moment < gap[1]:
                    starts.append(moment)
    return starts


def _place_task(
    ctx: DailyContext, task: Task, free: list[Interval], window: Interval
) -> Interval | str:
    """Devuelve el intervalo elegido (UTC) o el motivo por el que no cabe."""
    duration = timedelta(minutes=task.estimated_minutes)
    due = _utc(task.due_at) if task.due_at else None
    deadline = due if due and window[0] < due < window[1] else None
    peak_hours = set(ctx.user.peak_energy_hours)
    tz = _tz(ctx)

    fits_ignoring_deadline = False
    options: list[datetime] = []
    for gap in _allowed_gaps(ctx, task, free):
        for start in _candidates(ctx, task, gap):
            end = start + duration
            if end > gap[1]:
                continue
            fits_ignoring_deadline = True
            if deadline is None or end <= deadline:
                options.append(start)
    if not options:
        return REASON_AFTER_DEADLINE if fits_ignoring_deadline else REASON_NO_GAP

    options.sort()
    if task.energy_required >= HIGH_ENERGY_LEVEL:
        in_peak = [s for s in options if s.astimezone(tz).hour in peak_hours]
        if in_peak:
            return in_peak[0], in_peak[0] + duration
    return options[0], options[0] + duration


def _deadline_risk(ctx: DailyContext, task: Task, reason: str) -> Signal | None:
    if task.due_at is None:
        return None
    hours_left = (_utc(task.due_at) - _utc(ctx.now)).total_seconds() / 3600
    if hours_left > RISK_HORIZON_HOURS:
        return None
    severity = SEVERITY_RISK_CRITICAL if hours_left <= RISK_CRITICAL_HOURS else SEVERITY_RISK_HIGH
    return _signal(ctx, SignalType.DEADLINE_RISK, severity, [task.id],
                   {"task": task.title, "due_at": task.due_at.isoformat(),
                    "hours_left": round(hours_left, 1), "reason": reason})


# ---------------------------------------------------------------------------
# API pública
# ---------------------------------------------------------------------------


def plan_day(
    ctx: DailyContext, tasks: list[Task], events: list[CalendarEvent]
) -> EngineResult[DayPlan]:
    """Construye el plan del día de ``ctx.today`` sin solapamientos."""
    tz = _tz(ctx)
    window = _open_window(ctx)
    slots, signals = _resolve_events(ctx, events, window)

    blocks = [
        ScheduledBlock(kind=BlockKind.EVENT, ref_id=s.event.id, title=s.event.title,
                       time_range=_local_range((s.start, s.end), tz),
                       is_proposed=s.proposal is not None)
        for s in slots
    ]

    prioritized = prioritize_tasks(ctx, tasks)
    free = _subtract([window], [s.occupancy for s in slots]) if window else []
    unscheduled: list[UnscheduledTask] = []
    for task in prioritized.data:
        if task.status == TaskStatus.DEFERRED:
            placed: Interval | str = task.deferred_reason or "tarea diferida"
        elif window is None:
            placed = REASON_DAY_OVER
        else:
            placed = _place_task(ctx, task, free, window)

        if isinstance(placed, str):
            unscheduled.append(UnscheduledTask(task_id=task.id, title=task.title, reason=placed))
            risk = _deadline_risk(ctx, task, placed)
            if risk:
                signals.append(risk)
            continue
        free = _subtract(free, [placed])
        blocks.append(ScheduledBlock(kind=BlockKind.TASK, ref_id=task.id, title=task.title,
                                     time_range=_local_range(placed, tz)))

    # Tareas que el usuario ya había diferido: no se colocan, pero sí avisan si vencen pronto.
    for task in tasks:
        if task.status == TaskStatus.DEFERRED:
            reason = task.deferred_reason or "tarea diferida por el usuario"
            unscheduled.append(UnscheduledTask(task_id=task.id, title=task.title, reason=reason))
            risk = _deadline_risk(ctx, task, reason)
            if risk:
                signals.append(risk)

    blocks.sort(key=lambda b: (_utc(b.time_range.start), b.title, str(b.ref_id)))
    plan = DayPlan(
        user_id=ctx.user.id,
        day=ctx.today,
        blocks=blocks,
        unscheduled=unscheduled,
        proposals=[s.proposal for s in slots if s.proposal is not None],
    )
    return EngineResult[DayPlan](
        engine=EngineName.DAILY_LIFE, user_id=ctx.user.id, data=plan, signals=signals,
        warnings=prioritized.warnings,
    )
