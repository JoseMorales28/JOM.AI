"""Menú semanal → lista de compras consolidada (Motor 1).

Escala cada receta por las porciones planificadas, normaliza unidades a la base de su
dimensión (g, ml, unidad, pizca) y suma ingredientes repetidos. Masa y volumen nunca
se mezclan: sin densidades no hay conversión fiable entre ellas.

Ver ``docs/superpowers/specs/2026-12-01-motor1-vida-diaria-design.md`` §6.3.
"""

from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from jomai.core.models import (
    DailyContext,
    EngineName,
    EngineResult,
    GroceryCategory,
    ShoppingItem,
    ShoppingList,
    Unit,
    WeeklyMenu,
)


class Dimension(StrEnum):
    MASS = "mass"
    VOLUME = "volume"
    COUNT = "count"
    PINCH = "pinch"


TO_BASE: dict[Unit, tuple[Dimension, Decimal]] = {
    Unit.GRAM: (Dimension.MASS, Decimal(1)),
    Unit.KILOGRAM: (Dimension.MASS, Decimal(1000)),
    Unit.MILLILITER: (Dimension.VOLUME, Decimal(1)),
    Unit.LITER: (Dimension.VOLUME, Decimal(1000)),
    Unit.CUP: (Dimension.VOLUME, Decimal(240)),
    Unit.TABLESPOON: (Dimension.VOLUME, Decimal(15)),
    Unit.TEASPOON: (Dimension.VOLUME, Decimal(5)),
    Unit.UNIT: (Dimension.COUNT, Decimal(1)),
    Unit.PINCH: (Dimension.PINCH, Decimal(1)),
}
"""Unidad → (dimensión, factor a la unidad base). Taza = 240 ml, cda = 15 ml, cdta = 5 ml."""

BASE_UNIT = {
    Dimension.MASS: Unit.GRAM,
    Dimension.VOLUME: Unit.MILLILITER,
    Dimension.COUNT: Unit.UNIT,
    Dimension.PINCH: Unit.PINCH,
}
LARGE_UNIT = {Dimension.MASS: Unit.KILOGRAM, Dimension.VOLUME: Unit.LITER}
"""A partir de 1000 unidades base se presenta en kg / l."""

CATEGORY_ORDER = {c: i for i, c in enumerate(GroceryCategory)}
QUANTUM = Decimal("0.001")


def _clean(quantity: Decimal) -> Decimal:
    """Redondea a 3 decimales (mínimo 0.001) y quita ceros sobrantes sin notación científica."""
    q = quantity.quantize(QUANTUM, rounding=ROUND_HALF_UP).normalize()
    if q == 0 and quantity > 0:
        return QUANTUM  # nunca 0: una pizca de azafrán sigue siendo algo que comprar
    return q.quantize(Decimal(1)) if q.as_tuple().exponent > 0 else q


def _present(base_quantity: Decimal, dimension: Dimension) -> tuple[Decimal, Unit]:
    large = LARGE_UNIT.get(dimension)
    if large and base_quantity >= 1000:
        return _clean(base_quantity / 1000), large
    return _clean(base_quantity), BASE_UNIT[dimension]


class _Line:
    def __init__(self, category: GroceryCategory) -> None:
        self.total = Decimal(0)
        self.category = category
        self.recipes: list[str] = []


def build_shopping_list(ctx: DailyContext, menu: WeeklyMenu) -> EngineResult[ShoppingList]:
    """Consolida los ingredientes del menú semanal en una lista de compras ordenada."""
    warnings: list[str] = []
    if not menu.meals:
        warnings.append("El menú semanal no tiene comidas; la lista de compras está vacía.")

    lines: dict[tuple[str, Dimension], _Line] = {}
    for meal in menu.meals:
        factor = Decimal(meal.servings) / Decimal(meal.recipe.servings)
        for ingredient in meal.recipe.ingredients:
            dimension, to_base = TO_BASE[ingredient.unit]
            line = lines.setdefault((ingredient.name, dimension), _Line(ingredient.category))
            line.total += ingredient.quantity * to_base * factor
            if meal.recipe.name not in line.recipes:
                line.recipes.append(meal.recipe.name)

    items = []
    for (name, dimension), line in lines.items():
        quantity, unit = _present(line.total, dimension)
        items.append(ShoppingItem(name=name, quantity=quantity, unit=unit,
                                  category=line.category, source_recipes=line.recipes))
    items.sort(key=lambda i: (CATEGORY_ORDER[i.category], i.name))

    shopping = ShoppingList(user_id=ctx.user.id, week_start=menu.week_start, items=items,
                            generated_from_menu_id=menu.id)
    return EngineResult[ShoppingList](
        engine=EngineName.DAILY_LIFE, user_id=ctx.user.id, data=shopping, warnings=warnings
    )
