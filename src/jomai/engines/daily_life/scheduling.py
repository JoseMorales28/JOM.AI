"""Plan del día sin solapamientos (Motor 1).

1. Ventana del día: de la hora de despertar a la de dormir (hora local del usuario).
2. Eventos del día con su margen (``buffer_minutes``) como ocupación.
3. Conflictos: se propone mover el evento flexible (nunca un crítico); las propuestas
   nacen en ``PENDING`` y emiten ``SCHEDULE_CONFLICT``.
4. Tareas priorizadas colocadas en los huecos libres.

Ver ``docs/superpowers/specs/2026-12-01-motor1-vida-diaria-design.md`` §6.2.
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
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

from .prioritization import prioritize_tasks

Interval = tuple[datetime, datetime]
"""Intervalo semiabierto ``[inicio, fin)``."""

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

ID_NAMESPACE = uuid.UUID("6b1f3c2e-7d4a-4e0b-9a51-2f6c8d0e1a37")
"""Espacio para ids deterministas (uuid5): mismas entradas → mismos ids."""


# ---------------------------------------------------------------------------
# Utilidades de tiempo e intervalos
# ---------------------------------------------------------------------------


def _tz(ctx: DailyContext) -> ZoneInfo:
    return ZoneInfo(ctx.user.regional.timezone)


def _at(day: date, moment: time, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, moment, tzinfo=tz)


def _ceil_minutes(moment: datetime, step: int = ROUND_MINUTES) -> datetime:
    floored = moment.replace(second=0, microsecond=0)
    floored -= timedelta(minutes=floored.minute % step)
    return floored if floored == moment else floored + timedelta(minutes=step)


def _local_span(day: date, start: time, end: time, tz: ZoneInfo) -> Interval:
    """Ventana diaria en hora local; si ``end <= start`` termina al día siguiente."""
    begin = _at(day, start, tz)
    finish = _at(day, end, tz)
    if finish <= begin:
        finish += timedelta(days=1)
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


def day_window(ctx: DailyContext) -> TimeRange | None:
    """Tramo del día aún disponible para planificar, o ``None`` si el día ya terminó.

    Va de la hora de despertar a la de dormir; si ``ctx.now`` cae dentro, empieza en
    ``now`` redondeado hacia arriba a múltiplos de 5 minutos.
    """
    start, end = _full_window(ctx)
    if ctx.now >= end:
        return None
    if ctx.now > start:
        start = _ceil_minutes(ctx.now.astimezone(_tz(ctx)))
    if start >= end:
        return None
    return TimeRange(start=start, end=end)


# ---------------------------------------------------------------------------
# Eventos y conflictos
# ---------------------------------------------------------------------------


@dataclass
class _Slot:
    """Posición (actual o propuesta) de un evento dentro del plan."""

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


def _stable_id(*parts: object) -> uuid.UUID:
    return uuid.uuid5(ID_NAMESPACE, "|".join(str(p) for p in parts))


def _signal(
    ctx: DailyContext,
    kind: SignalType,
    severity: float,
    ids: list[uuid.UUID],
    payload: dict[str, Any],
) -> Signal:
    return Signal(id=_stable_id(kind, *ids, ctx.now.isoformat()), user_id=ctx.user.id,
                  source=EngineName.DAILY_LIFE, type=kind, severity=severity,
                  emitted_at=ctx.now, related_entity_ids=ids, payload=payload)


def _find_event_slot(slot: _Slot, others: list[_Slot], window: TimeRange | None) -> Interval | None:
    """Primer hueco (duración + márgenes) en o después del inicio original; si no hay,
    el primero del día."""
    if window is None:
        return None
    duration = slot.end - slot.start
    gaps = _subtract([(window.start, window.end)], [o.occupancy for o in others])
    original_start = slot.event.time_range.start
    for not_before in (original_start, window.start):
        for gap_start, gap_end in gaps:
            start = max(gap_start + slot.buffer, not_before)
            if start + duration + slot.buffer <= gap_end:
                return start, start + duration
    return None


def _resolve_events(
    ctx: DailyContext, events: list[CalendarEvent], window: TimeRange | None
) -> tuple[list[_Slot], list[Signal]]:
    full = _full_window(ctx)
    todays = [e for e in events if _overlaps((e.time_range.start, e.time_range.end), full)]
    todays.sort(key=lambda e: (e.time_range.start, e.title, str(e.id)))
    slots = [_Slot(e, e.time_range.start, e.time_range.end) for e in todays]
    signals: list[Signal] = []

    for i, current in enumerate(slots):
        for earlier in slots[:i]:
            if not _overlaps(current.occupancy, earlier.occupancy):
                continue
            if current.end <= ctx.now and earlier.end <= ctx.now:
                continue  # conflicto ya pasado: nada que proponer ni avisar
            # Se mueve el movible; si ambos lo son, el que empieza más tarde (current).
            mover = (
                current if current.movable(ctx.now)
                else earlier if earlier.movable(ctx.now)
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
            mover.proposal = RescheduleProposal(
                id=_stable_id(mover.event.id, new[0].isoformat()),
                event_id=mover.event.id,
                original=mover.event.time_range,
                proposed=TimeRange(start=new[0], end=new[1]),
                reason=f"Se solapa con «{other.event.title}».",
            )
            signals.append(_signal(
                ctx, SignalType.SCHEDULE_CONFLICT, SEVERITY_PROPOSAL, ids,
                {"proposal_id": str(mover.proposal.id), "event": mover.event.title,
                 "conflicts_with": other.event.title,
                 "proposed_start": new[0].isoformat()},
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
    ctx: DailyContext, task: Task, free: list[Interval], window: TimeRange
) -> Interval | str:
    """Devuelve el intervalo elegido o el motivo por el que no cabe."""
    duration = timedelta(minutes=task.estimated_minutes)
    deadline = task.due_at if task.due_at and window.start < task.due_at < window.end else None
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
    hours_left = (task.due_at - ctx.now).total_seconds() / 3600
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
    window = day_window(ctx)
    slots, signals = _resolve_events(ctx, events, window)

    blocks = [
        ScheduledBlock(kind=BlockKind.EVENT, ref_id=s.event.id, title=s.event.title,
                       time_range=TimeRange(start=s.start, end=s.end),
                       is_proposed=s.proposal is not None)
        for s in slots
    ]

    prioritized = prioritize_tasks(ctx, tasks)
    free = (
        _subtract([(window.start, window.end)], [s.occupancy for s in slots]) if window else []
    )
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
                                     time_range=TimeRange(start=placed[0], end=placed[1])))

    # Tareas que el usuario ya había diferido: no se colocan, pero sí avisan si vencen pronto.
    for task in tasks:
        if task.status == TaskStatus.DEFERRED:
            reason = task.deferred_reason or "tarea diferida por el usuario"
            unscheduled.append(UnscheduledTask(task_id=task.id, title=task.title, reason=reason))
            risk = _deadline_risk(ctx, task, reason)
            if risk:
                signals.append(risk)

    blocks.sort(key=lambda b: (b.time_range.start, b.title, str(b.ref_id)))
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
