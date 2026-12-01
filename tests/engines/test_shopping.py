"""Pruebas del Motor 1 — lista de compras consolidada."""

from datetime import date
from decimal import Decimal

from jomai.core.models import (
    GroceryCategory,
    Ingredient,
    MealSlot,
    PlannedMeal,
    Recipe,
    Unit,
    WeeklyMenu,
)
from jomai.engines.daily_life import build_shopping_list
from tests.mocks import factories as f

MONDAY = date(2026, 11, 30)


def _menu(user, *ingredients: Ingredient, servings: int = 1, recipe_servings: int = 1):
    recipe = Recipe(name="Prueba", servings=recipe_servings, ingredients=list(ingredients))
    return WeeklyMenu(user_id=user.id, week_start=MONDAY, meals=[
        PlannedMeal(day=MONDAY, slot=MealSlot.DINNER, recipe=recipe, servings=servings)])


def _rows(shopping):
    return [(i.name, i.quantity, i.unit) for i in shopping.items]


def test_consolidates_menu(ctx, user):
    menu = f.make_weekly_menu(user)
    shopping = build_shopping_list(ctx, menu).data
    assert set(_rows(shopping)) == {
        ("harina de maíz", Decimal(600), Unit.GRAM),
        ("queso blanco", Decimal(400), Unit.GRAM),
        ("carne de res", Decimal(800), Unit.GRAM),
        ("caraotas negras", Decimal(500), Unit.GRAM),
        ("arroz", Decimal(400), Unit.GRAM),
        ("plátano", Decimal(2), Unit.UNIT),
    }
    harina = next(i for i in shopping.items if i.name == "harina de maíz")
    assert harina.source_recipes == ["Arepas con queso"]
    assert shopping.generated_from_menu_id == menu.id
    assert shopping.week_start == menu.week_start
    assert shopping.user_id == user.id


def test_order_by_category_then_name(ctx, user):
    shopping = build_shopping_list(ctx, f.make_weekly_menu(user)).data
    assert [i.name for i in shopping.items] == [
        "plátano", "carne de res", "queso blanco", "arroz", "harina de maíz", "caraotas negras"]


def test_volume_units_normalized(ctx, user):
    milk = [Ingredient(name="Leche", quantity=Decimal(q), unit=u)
            for q, u in (("1", Unit.CUP), ("2", Unit.TABLESPOON), ("1", Unit.TEASPOON))]
    assert _rows(build_shopping_list(ctx, _menu(user, *milk)).data) == [
        ("leche", Decimal(275), Unit.MILLILITER)]

    water = [Ingredient(name="Agua", quantity=Decimal(600), unit=Unit.MILLILITER),
             Ingredient(name="Agua", quantity=Decimal("0.5"), unit=Unit.LITER)]
    assert _rows(build_shopping_list(ctx, _menu(user, *water)).data) == [
        ("agua", Decimal("1.1"), Unit.LITER)]


def test_mass_and_volume_not_mixed(ctx, user):
    sugar = [Ingredient(name="Azúcar", quantity=Decimal(100), unit=Unit.GRAM),
             Ingredient(name="Azúcar", quantity=Decimal(1), unit=Unit.CUP)]
    rows = _rows(build_shopping_list(ctx, _menu(user, *sugar)).data)
    assert sorted(rows, key=lambda r: r[2]) == sorted(
        [("azúcar", Decimal(100), Unit.GRAM), ("azúcar", Decimal(240), Unit.MILLILITER)],
        key=lambda r: r[2])


def test_servings_scale(ctx, user):
    rice = Ingredient(name="Arroz", quantity=Decimal(400), unit=Unit.GRAM,
                      category=GroceryCategory.GRAINS_BAKERY)
    menu = _menu(user, rice, servings=2, recipe_servings=4)
    assert _rows(build_shopping_list(ctx, menu).data) == [("arroz", Decimal(200), Unit.GRAM)]


def test_quantity_formatting(ctx, user):
    shopping = build_shopping_list(ctx, f.make_weekly_menu(user)).data
    assert all("E" not in str(i.quantity) for i in shopping.items)
    third = _menu(user, Ingredient(name="Sal", quantity=Decimal(10), unit=Unit.GRAM),
                  servings=1, recipe_servings=3)
    assert str(build_shopping_list(ctx, third).data.items[0].quantity) == "3.333"


def test_empty_menu_warns(ctx, user):
    menu = WeeklyMenu(user_id=user.id, week_start=MONDAY)
    result = build_shopping_list(ctx, menu)
    assert result.data.items == []
    assert len(result.warnings) == 1


def test_tiny_quantity_does_not_crash(ctx, user):
    saffron = Ingredient(name="Azafrán", quantity=Decimal("0.0004"), unit=Unit.GRAM)
    assert _rows(build_shopping_list(ctx, _menu(user, saffron)).data) == [
        ("azafrán", Decimal("0.001"), Unit.GRAM)]
