"""Priorización ponderada de tareas (Motor 1).

score = w_u·urgencia + w_i·impacto + w_d·cercanía_fecha + w_e·encaje_energía

Todos los términos se normalizan a 0..1. Ver
``docs/superpowers/specs/2026-12-01-motor1-vida-diaria-design.md`` §6.1.
"""

from dataclasses import dataclass
from datetime import datetime

from jomai.core.models import (
    DailyContext,
    EngineName,
    EngineResult,
    Task,
    TaskStatus,
)

ACTIONABLE = frozenset({TaskStatus.PENDING, TaskStatus.IN_PROGRESS})
LOW_ENERGY_REASON = "Modo baja energía: se pospone una tarea no esencial."

DEADLINE_FULL_HOURS = 24.0
"""A esta distancia (o menos) de la fecha límite el término de cercanía vale 1."""
DEADLINE_ZERO_HOURS = 168.0
"""A esta distancia (7 días) o más el término de cercanía vale 0."""


@dataclass(frozen=True)
class PriorityWeights:
    """Pesos de la fórmula de prioridad (configuración del motor, suman 1)."""

    urgency: float = 0.35
    impact: float = 0.30
    deadline: float = 0.25
    energy: float = 0.10


DEFAULT_WEIGHTS = PriorityWeights()


def _level(value: int) -> float:
    """Escala 1..5 → 0..1."""
    return (value - 1) / 4


def deadline_term(due_at: datetime | None, now: datetime) -> float:
    """Cercanía de la fecha límite: 1 si vence en ≤24 h (o ya venció), 0 a ≥7 días."""
    if due_at is None:
        return 0.0
    hours_left = (due_at - now).total_seconds() / 3600
    if hours_left <= DEADLINE_FULL_HOURS:
        return 1.0
    if hours_left >= DEADLINE_ZERO_HOURS:
        return 0.0
    return 1 - (hours_left - DEADLINE_FULL_HOURS) / (DEADLINE_ZERO_HOURS - DEADLINE_FULL_HOURS)


def score_task(task: Task, ctx: DailyContext, weights: PriorityWeights) -> float:
    energy_fit = 1 - abs(task.energy_required - ctx.energy_level) / 4
    score = (
        weights.urgency * _level(task.urgency)
        + weights.impact * _level(task.impact)
        + weights.deadline * deadline_term(task.due_at, ctx.now)
        + weights.energy * energy_fit
    )
    return round(min(max(score, 0.0), 1.0), 4)


def _sort_key(task: Task) -> tuple:
    due = task.due_at.timestamp() if task.due_at else float("inf")
    return (-(task.priority_score or 0.0), due, task.title, str(task.id))


def prioritize_tasks(
    ctx: DailyContext,
    tasks: list[Task],
    weights: PriorityWeights | None = None,
) -> EngineResult[list[Task]]:
    """Calcula ``priority_score`` y devuelve copias ordenadas de mayor a menor prioridad.

    Solo se consideran tareas pendientes o en curso. En ``low_energy_mode`` las tareas
    no esenciales se marcan como diferidas (conservan su puntuación).
    """
    weights = weights or DEFAULT_WEIGHTS
    warnings: list[str] = []
    actionable = [t for t in tasks if t.status in ACTIONABLE]
    skipped = len(tasks) - len(actionable)
    if skipped:
        warnings.append(f"Se omitieron {skipped} tarea(s) completadas, canceladas o diferidas.")

    scored: list[Task] = []
    for task in actionable:
        update: dict = {"priority_score": score_task(task, ctx, weights)}
        if ctx.low_energy_mode and not task.is_essential:
            update |= {"status": TaskStatus.DEFERRED, "deferred_reason": LOW_ENERGY_REASON}
        scored.append(task.model_copy(update=update, deep=True))

    scored.sort(key=_sort_key)
    return EngineResult[list[Task]](
        engine=EngineName.DAILY_LIFE, user_id=ctx.user.id, data=scored, warnings=warnings
    )
