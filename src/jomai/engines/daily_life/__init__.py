"""Motor 1 — Vida diaria (priorización, agenda, comidas). Paso 2."""

from .prioritization import LOW_ENERGY_REASON, PriorityWeights, prioritize_tasks
from .scheduling import plan_day
from .shopping import build_shopping_list

__all__ = [
    "LOW_ENERGY_REASON",
    "PriorityWeights",
    "build_shopping_list",
    "plan_day",
    "prioritize_tasks",
]
