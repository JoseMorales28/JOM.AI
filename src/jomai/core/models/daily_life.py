"""Motor 1 — Vida diaria: tareas, recordatorios, agenda y comidas."""

import uuid
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Literal, Self

from pydantic import AwareDatetime, Field, field_validator, model_validator

from .base import (
    ApprovalStatus,
    Entity,
    JomModel,
    Level,
    Score,
    TimeRange,
    UserOwned,
    Weekday,
)

# ---------------------------------------------------------------------------
# Tareas y recordatorios
# ---------------------------------------------------------------------------


class TaskStatus(StrEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    DEFERRED = "deferred"
    CANCELLED = "cancelled"


class TaskCategory(StrEnum):
    WORK = "work"
    PERSONAL = "personal"
    HEALTH = "health"
    HOME = "home"
    FINANCE = "finance"
    LEARNING = "learning"
    OTHER = "other"


class RecurrenceRule(JomModel):
    """Regla de repetición simplificada (subconjunto de RFC 5545)."""

    frequency: Literal["daily", "weekly", "monthly", "yearly"]
    interval: int = Field(default=1, ge=1)
    by_weekday: list[Weekday] | None = None
    until: AwareDatetime | None = None


class Task(UserOwned):
    """Tarea a priorizar. Las entradas 1..5 alimentan el algoritmo de
    ponderación; ``priority_score`` lo rellena el Motor 1."""

    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    category: TaskCategory = TaskCategory.OTHER
    urgency: Level = 3
    impact: Level = 3
    energy_required: Level = Field(
        default=3, description="Esfuerzo físico/mental que exige la tarea."
    )
    estimated_minutes: int = Field(default=30, ge=1, le=24 * 60)
    due_at: AwareDatetime | None = None
    status: TaskStatus = TaskStatus.PENDING
    is_essential: bool = Field(
        default=False,
        description="Se mantiene aunque el Orquestador active el modo de baja energía.",
    )
    tags: list[str] = Field(default_factory=list)

    # Salida del Motor 1
    priority_score: Score | None = None
    deferred_reason: str | None = None


class Reminder(UserOwned):
    title: str = Field(min_length=1, max_length=200)
    remind_at: AwareDatetime
    urgency: Level = 3
    related_task_id: uuid.UUID | None = None
    recurrence: RecurrenceRule | None = None
    acknowledged: bool = False


# ---------------------------------------------------------------------------
# Agenda
# ---------------------------------------------------------------------------


class EventType(StrEnum):
    PERSONAL = "personal"
    HEALTH = "health"  # citas médicas, terapia, ejercicio prescrito
    WORK = "work"
    SOCIAL = "social"
    OTHER = "other"


class CalendarEvent(UserOwned):
    """Evento de agenda. El agendador garantiza que no haya solapamientos
    (considerando ``buffer_minutes`` antes y después)."""

    title: str = Field(min_length=1, max_length=200)
    event_type: EventType = EventType.PERSONAL
    time_range: TimeRange
    location: str | None = None
    buffer_minutes: int = Field(default=0, ge=0, le=240)
    is_flexible: bool = Field(
        default=True, description="El Orquestador puede moverlo si hace falta."
    )
    is_critical: bool = Field(
        default=False, description="Nunca se reprograma automáticamente."
    )
    recurrence: RecurrenceRule | None = None
    linked_task_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _critical_is_not_flexible(self) -> Self:
        if self.is_critical and self.is_flexible:
            # Un evento crítico nunca se mueve solo.
            # (se escribe en __dict__ para no re-disparar validate_assignment)
            self.__dict__["is_flexible"] = False
        return self


# ---------------------------------------------------------------------------
# Comidas y compras
# ---------------------------------------------------------------------------


class Unit(StrEnum):
    """Unidades soportadas. El Motor 1 normaliza a la unidad base de cada
    dimensión (g, ml, unidad) antes de consolidar."""

    GRAM = "g"
    KILOGRAM = "kg"
    MILLILITER = "ml"
    LITER = "l"
    TEASPOON = "tsp"
    TABLESPOON = "tbsp"
    CUP = "cup"
    UNIT = "unit"  # 3 huevos, 2 cebollas...
    PINCH = "pinch"


class GroceryCategory(StrEnum):
    PRODUCE = "produce"  # frutas y verduras
    MEAT_FISH = "meat_fish"
    DAIRY_EGGS = "dairy_eggs"
    GRAINS_BAKERY = "grains_bakery"
    PANTRY = "pantry"
    SPICES = "spices"
    FROZEN = "frozen"
    BEVERAGES = "beverages"
    OTHER = "other"


class Ingredient(JomModel):
    name: str = Field(min_length=1, max_length=120)
    quantity: Decimal = Field(gt=0)
    unit: Unit
    category: GroceryCategory = GroceryCategory.OTHER

    @field_validator("name")
    @classmethod
    def _normalize_name(cls, v: str) -> str:
        return " ".join(v.lower().split())


class Recipe(Entity):
    name: str = Field(min_length=1, max_length=160)
    servings: int = Field(default=1, ge=1)
    ingredients: list[Ingredient] = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)


class MealSlot(StrEnum):
    BREAKFAST = "breakfast"
    LUNCH = "lunch"
    DINNER = "dinner"
    SNACK = "snack"


class PlannedMeal(JomModel):
    day: date
    slot: MealSlot
    recipe: Recipe
    servings: int = Field(
        default=1, ge=1, description="Porciones a cocinar; escala la receta."
    )


class WeeklyMenu(UserOwned):
    week_start: date = Field(description="Lunes de la semana planificada.")
    meals: list[PlannedMeal] = Field(default_factory=list)

    @field_validator("week_start")
    @classmethod
    def _must_be_monday(cls, v: date) -> date:
        if v.weekday() != 0:
            raise ValueError("week_start debe ser un lunes")
        return v


class ShoppingItem(JomModel):
    name: str
    quantity: Decimal = Field(gt=0)
    unit: Unit
    category: GroceryCategory = GroceryCategory.OTHER
    source_recipes: list[str] = Field(default_factory=list)
    checked: bool = False


class ShoppingList(UserOwned):
    week_start: date
    items: list[ShoppingItem] = Field(default_factory=list)
    generated_from_menu_id: uuid.UUID | None = None


# ---------------------------------------------------------------------------
# Plan del día (salida del agendador del Motor 1)
# ---------------------------------------------------------------------------


class BlockKind(StrEnum):
    TASK = "task"
    EVENT = "event"


class ScheduledBlock(JomModel):
    """Bloque ocupado del día: una tarea colocada o un evento de agenda."""

    kind: BlockKind
    ref_id: uuid.UUID = Field(description="Id de la Task o del CalendarEvent.")
    title: str
    time_range: TimeRange
    is_proposed: bool = Field(
        default=False,
        description="True si el evento aparece en una hora propuesta pendiente de aprobación.",
    )


class RescheduleProposal(JomModel):
    """Propuesta de mover un evento flexible; nunca se aplica sin aprobación."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    event_id: uuid.UUID
    original: TimeRange
    proposed: TimeRange
    reason: str = Field(min_length=1)
    status: ApprovalStatus = ApprovalStatus.PENDING


class UnscheduledTask(JomModel):
    """Tarea que no pudo colocarse en el día, con el motivo."""

    task_id: uuid.UUID
    title: str
    reason: str = Field(min_length=1)


class DayPlan(UserOwned):
    """Plan del día sin solapamientos: eventos + tareas en huecos libres."""

    day: date
    blocks: list[ScheduledBlock] = Field(default_factory=list)
    unscheduled: list[UnscheduledTask] = Field(default_factory=list)
    proposals: list[RescheduleProposal] = Field(default_factory=list)
