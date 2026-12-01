"""Contrato entre motores y el Orquestador Central.

Flujo:
1. Cada motor recibe un ``DailyContext`` y devuelve un ``EngineResult[T]``.
2. Además de sus datos (``data``), el motor emite ``Signal``s: hechos
   relevantes para otros motores (p. ej. ``SLEEP_DEFICIT``).
3. El Orquestador lee las señales, aplica reglas transversales y produce
   ``OrchestratorAction``s que se ejecutan directamente o esperan aprobación.
"""

import uuid
from datetime import date
from enum import StrEnum
from typing import Any, Generic, TypeVar

from pydantic import AwareDatetime, Field

from .base import ApprovalStatus, EngineName, JomModel, Level, Score, UserOwned, utcnow
from .user import User
from .wellbeing import SleepAssessment

T = TypeVar("T")


class SignalType(StrEnum):
    # Motor 1
    SCHEDULE_CONFLICT = "schedule_conflict"
    DEADLINE_RISK = "deadline_risk"
    # Motor 2
    SLEEP_DEFICIT = "sleep_deficit"
    HIGH_SCREEN_TIME = "high_screen_time"
    LOW_ENERGY = "low_energy"
    # Motor 3
    BUDGET_OVERRUN = "budget_overrun"
    UNUSUAL_EXPENSE = "unusual_expense"
    # Motor 4
    TRADE_ALERT = "trade_alert"
    # Motor 5
    URGENT_MESSAGE = "urgent_message"


class Signal(JomModel):
    """Hecho emitido por un motor que otros motores pueden necesitar."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    user_id: uuid.UUID
    source: EngineName
    type: SignalType
    severity: Score
    emitted_at: AwareDatetime = Field(default_factory=utcnow)
    valid_until: AwareDatetime | None = None
    related_entity_ids: list[uuid.UUID] = Field(default_factory=list)
    payload: dict[str, Any] = Field(default_factory=dict)


class EngineResult(JomModel, Generic[T]):
    """Sobre estándar que devuelve cada motor."""

    engine: EngineName
    user_id: uuid.UUID
    generated_at: AwareDatetime = Field(default_factory=utcnow)
    data: T
    signals: list[Signal] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class DailyContext(JomModel):
    """Instantánea del estado del usuario que reciben todos los motores."""

    user: User
    today: date
    now: AwareDatetime = Field(default_factory=utcnow)
    energy_level: Level = 3
    last_sleep: SleepAssessment | None = None
    active_signals: list[Signal] = Field(default_factory=list)
    low_energy_mode: bool = Field(
        default=False, description="Activado por el Orquestador ante déficit de sueño."
    )


class ActionType(StrEnum):
    REPRIORITIZE_TASKS = "reprioritize_tasks"
    DEFER_TASK = "defer_task"
    RESCHEDULE_EVENT = "reschedule_event"
    ADJUST_APP_BLOCK = "adjust_app_block"
    NOTIFY_USER = "notify_user"
    SURFACE_DRAFT_REPLY = "surface_draft_reply"
    SURFACE_TRADE_ALERT = "surface_trade_alert"


class OrchestratorAction(UserOwned):
    """Decisión del Orquestador. Las que afectan a terceros o al dinero
    siempre requieren aprobación del usuario."""

    action_type: ActionType
    target_engine: EngineName
    triggered_by: list[uuid.UUID] = Field(
        default_factory=list, description="Ids de las señales que la originaron."
    )
    params: dict[str, Any] = Field(default_factory=dict)
    rationale: str = Field(min_length=1, description="Explicación para el usuario.")
    requires_approval: bool = True
    status: ApprovalStatus = ApprovalStatus.PENDING
