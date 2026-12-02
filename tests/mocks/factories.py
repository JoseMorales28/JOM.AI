"""Datos simulados (mock data) reutilizables por las pruebas de todos los motores.

Usuario de ejemplo en Caracas (America/Caracas, UTC-4).
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from jomai.core.models import (
    Budget,
    ExchangeRate,
    ExpenseCategory,
    RateSource,
    TransactionDirection,
    AppCategory,
    AppUsage,
    Asset,
    AssetClass,
    CalendarEvent,
    Candle,
    Channel,
    Contact,
    DailyDeviceActivity,
    EventType,
    GroceryCategory,
    IncomingMessage,
    Ingredient,
    MealSlot,
    Money,
    PlannedMeal,
    Recipe,
    Task,
    TaskCategory,
    TimeRange,
    Timeframe,
    Transaction,
    Unit,
    User,
    WeeklyMenu,
)

TZ = ZoneInfo("America/Caracas")


def local(y: int, m: int, d: int, hh: int = 0, mm: int = 0) -> datetime:
    """Fecha/hora local de Caracas, con zona horaria."""
    return datetime(y, m, d, hh, mm, tzinfo=TZ)


def make_user() -> User:
    return User(name="José Morales", email="jose@example.com")


def make_tasks(user: User) -> list[Task]:
    uid = user.id
    return [
        Task(user_id=uid, title="Entregar informe trimestral", category=TaskCategory.WORK,
             urgency=5, impact=5, energy_required=4, estimated_minutes=120,
             due_at=local(2026, 12, 2, 17), is_essential=True),
        Task(user_id=uid, title="Pagar condominio", category=TaskCategory.FINANCE,
             urgency=4, impact=3, energy_required=1, estimated_minutes=10,
             due_at=local(2026, 12, 5, 12)),
        Task(user_id=uid, title="Leer capítulo de libro", category=TaskCategory.LEARNING,
             urgency=1, impact=2, energy_required=3, estimated_minutes=45),
        Task(user_id=uid, title="Organizar armario", category=TaskCategory.HOME,
             urgency=2, impact=1, energy_required=2, estimated_minutes=60),
    ]


def make_events(user: User) -> list[CalendarEvent]:
    uid = user.id
    return [
        CalendarEvent(user_id=uid, title="Cita con el dentista", event_type=EventType.HEALTH,
                      time_range=TimeRange(start=local(2026, 12, 2, 10), end=local(2026, 12, 2, 11)),
                      buffer_minutes=15, is_critical=True),
        CalendarEvent(user_id=uid, title="Gimnasio", event_type=EventType.HEALTH,
                      time_range=TimeRange(start=local(2026, 12, 2, 18), end=local(2026, 12, 2, 19))),
    ]


def make_conflicting_event(user: User) -> CalendarEvent:
    """Reunión flexible que choca con la cita del dentista (10:00–11:00 + 15 min de margen)."""
    return CalendarEvent(user_id=user.id, title="Reunión de equipo", event_type=EventType.WORK,
                         time_range=TimeRange(start=local(2026, 12, 2, 10, 30),
                                              end=local(2026, 12, 2, 11, 30)))


def make_weekly_menu(user: User) -> WeeklyMenu:
    arepas = Recipe(name="Arepas con queso", servings=2, ingredients=[
        Ingredient(name="Harina de maíz", quantity=Decimal("300"), unit=Unit.GRAM,
                   category=GroceryCategory.GRAINS_BAKERY),
        Ingredient(name="Queso blanco", quantity=Decimal("200"), unit=Unit.GRAM,
                   category=GroceryCategory.DAIRY_EGGS),
    ])
    pabellon = Recipe(name="Pabellón criollo", servings=4, ingredients=[
        Ingredient(name="Carne de res", quantity=Decimal("0.8"), unit=Unit.KILOGRAM,
                   category=GroceryCategory.MEAT_FISH),
        Ingredient(name="Caraotas negras", quantity=Decimal("500"), unit=Unit.GRAM,
                   category=GroceryCategory.PANTRY),
        Ingredient(name="Arroz", quantity=Decimal("400"), unit=Unit.GRAM,
                   category=GroceryCategory.GRAINS_BAKERY),
        Ingredient(name="Plátano", quantity=Decimal("2"), unit=Unit.UNIT,
                   category=GroceryCategory.PRODUCE),
    ])
    monday = date(2026, 11, 30)
    return WeeklyMenu(user_id=user.id, week_start=monday, meals=[
        PlannedMeal(day=monday, slot=MealSlot.BREAKFAST, recipe=arepas, servings=2),
        PlannedMeal(day=monday + timedelta(days=2), slot=MealSlot.BREAKFAST, recipe=arepas, servings=2),
        PlannedMeal(day=monday + timedelta(days=1), slot=MealSlot.LUNCH, recipe=pabellon, servings=4),
    ])


def make_device_activity(user: User) -> list[DailyDeviceActivity]:
    """Dos días: se acuesta 01:30 y se levanta 06:45 → déficit de sueño."""
    return [
        DailyDeviceActivity(user_id=user.id, activity_date=date(2026, 11, 30),
                            first_interaction_at=local(2026, 11, 30, 6, 30),
                            last_interaction_at=local(2026, 12, 1, 1, 30),
                            screen_time_minutes=410, pickups=96,
                            app_usage=[AppUsage(app_id="com.instagram.android", app_name="Instagram",
                                                category=AppCategory.SOCIAL, minutes=150)]),
        DailyDeviceActivity(user_id=user.id, activity_date=date(2026, 12, 1),
                            first_interaction_at=local(2026, 12, 1, 6, 45),
                            last_interaction_at=local(2026, 12, 1, 23, 10),
                            screen_time_minutes=280),
    ]


def make_transactions(user: User) -> list[Transaction]:
    uid = user.id
    return [
        Transaction(user_id=uid, occurred_at=local(2026, 11, 1, 9), description="Alquiler noviembre",
                    amount=Money(amount=Decimal("350.00"))),
        Transaction(user_id=uid, occurred_at=local(2026, 11, 3, 19), description="Supermercado Gama",
                    merchant="Gama", amount=Money(amount=Decimal("82.40"))),
        Transaction(user_id=uid, occurred_at=local(2026, 11, 5, 8), description="Netflix",
                    merchant="Netflix", amount=Money(amount=Decimal("9.99"))),
    ]


RATE_DATES = [date(2026, 9, 1), date(2026, 9, 15), date(2026, 10, 1), date(2026, 10, 15),
              date(2026, 11, 1), date(2026, 11, 15)]
BCV_USD = [Decimal(v) for v in ("150", "160", "175", "190", "210", "230")]


def make_exchange_rates() -> list[ExchangeRate]:
    """Tasas simuladas (VES por unidad) los días 1 y 15 de sep–nov 2026.

    BCV USD de referencia; BCV EUR = ×1.08, Binance USDT = ×1.20, paralelo USD = ×1.30.
    """
    rates: list[ExchangeRate] = []
    for day, usd in zip(RATE_DATES, BCV_USD, strict=True):
        for source, base, factor in (
            (RateSource.BCV, "USD", Decimal(1)),
            (RateSource.BCV, "EUR", Decimal("1.08")),
            (RateSource.BINANCE_P2P, "USDT", Decimal("1.20")),
            (RateSource.PARALLEL, "USD", Decimal("1.30")),
        ):
            rates.append(ExchangeRate(source=source, base_currency=base,
                                      rate=(usd * factor).quantize(Decimal("0.01")),
                                      effective_date=day))
    return rates


def make_finance_history(user: User) -> list[Transaction]:
    """Sep–nov 2026 en USD, VES y EUR: ingresos, fijos, variables, suscripciones, una compra
    en euros, una transferencia y un gasto inusual (Gama 20/11 por 300 USD)."""
    uid = user.id

    def tx(y, m, d, desc, amount, currency="USD", merchant=None,
           direction=TransactionDirection.EXPENSE):
        return Transaction(user_id=uid, occurred_at=local(y, m, d, 12), description=desc,
                           merchant=merchant, direction=direction,
                           amount=Money(amount=Decimal(amount), currency=currency))

    income = TransactionDirection.INCOME
    return [
        # Septiembre (BCV 150 → 160 desde el 15)
        tx(2026, 9, 1, "Salario septiembre", "1500", direction=income),
        tx(2026, 9, 1, "Alquiler septiembre", "350"),
        tx(2026, 9, 5, "Pago condominio", "6000", "VES"),
        tx(2026, 9, 6, "Supermercado Gama", "82.40", merchant="Gama"),
        tx(2026, 9, 10, "Netflix", "9.99", merchant="Netflix"),
        tx(2026, 9, 12, "Internet", "3000", "VES", merchant="Cantv"),
        tx(2026, 9, 20, "Gasolina", "1600", "VES"),
        # Octubre (BCV 175 → 190)
        tx(2026, 10, 1, "Salario octubre", "1500", direction=income),
        tx(2026, 10, 1, "Alquiler octubre", "350"),
        tx(2026, 10, 5, "Pago condominio", "7000", "VES"),
        tx(2026, 10, 7, "Supermercado Gama", "95.10", merchant="Gama"),
        tx(2026, 10, 10, "Netflix", "9.99", merchant="Netflix"),
        tx(2026, 10, 12, "Internet", "3500", "VES", merchant="Cantv"),
        tx(2026, 10, 18, "Pedido Amazon.es", "45", "EUR", merchant="Amazon"),
        tx(2026, 10, 20, "Gasolina", "2280", "VES"),
        tx(2026, 10, 25, "Cena con amigos", "38", merchant="La Casa del Llano"),
        # Noviembre (BCV 210 → 230)
        tx(2026, 11, 1, "Salario noviembre", "1500", direction=income),
        tx(2026, 11, 1, "Alquiler noviembre", "350"),
        tx(2026, 11, 3, "Supermercado Gama", "70.30", merchant="Gama"),
        tx(2026, 11, 5, "Pago condominio", "8400", "VES"),
        tx(2026, 11, 8, "Compra Central Madeirense", "12600", "VES"),
        tx(2026, 11, 10, "Netflix", "9.99", merchant="Netflix"),
        tx(2026, 11, 12, "Internet", "4200", "VES", merchant="Cantv"),
        tx(2026, 11, 20, "Supermercado Gama", "300", merchant="Gama"),
        tx(2026, 11, 22, "Gasolina", "3450", "VES"),
        tx(2026, 11, 25, "Transferencia a ahorro", "200",
           direction=TransactionDirection.TRANSFER),
        tx(2026, 11, 28, "Cena de cumpleaños", "52", merchant="La Casa del Llano"),
    ]


def make_budgets(user: User) -> list[Budget]:
    """Presupuestos de noviembre 2026 en USD."""
    return [
        Budget(user_id=user.id, month="2026-11", category=category,
               limit=Money(amount=Decimal(limit)))
        for category, limit in (
            (ExpenseCategory.GROCERIES, "300"),
            (ExpenseCategory.DINING, "60"),
            (ExpenseCategory.SUBSCRIPTIONS, "20"),
            (ExpenseCategory.TRANSPORT, "30"),
        )
    ]


def make_candles(n: int = 30, symbol: str = "BTC") -> list[Candle]:
    """Serie bajista suave seguida de un martillo en la última vela."""
    start = datetime(2026, 11, 1, tzinfo=timezone.utc)
    candles: list[Candle] = []
    price = 100_000.0
    for i in range(n - 1):
        o = price
        c = price * 0.99
        candles.append(Candle(symbol=symbol, timeframe=Timeframe.D1,
                              open_time=start + timedelta(days=i),
                              open=o, high=o * 1.003, low=c * 0.997, close=c, volume=1_000 + i))
        price = c
    # Martillo: cuerpo pequeño arriba, mecha inferior larga.
    o = price
    candles.append(Candle(symbol=symbol, timeframe=Timeframe.D1,
                          open_time=start + timedelta(days=n - 1),
                          open=o, high=o * 1.006, low=o * 0.97, close=o * 1.005, volume=2_500))
    return candles


def make_btc() -> Asset:
    return Asset(symbol="BTC", asset_class=AssetClass.CRYPTO, quote_currency="USDT", exchange="BINANCE")


def make_messages(user: User) -> list[IncomingMessage]:
    uid = user.id
    return [
        IncomingMessage(user_id=uid, channel=Channel.EMAIL, external_id="gm-001",
                        sender=Contact(name="Ana (Jefa)", address="ana@empresa.com", is_vip=True,
                                       relationship="jefe"),
                        subject="URGENTE: cifras para la reunión de mañana",
                        body="José, necesito las cifras antes de las 9am.",
                        received_at=local(2026, 12, 1, 17, 40)),
        IncomingMessage(user_id=uid, channel=Channel.WHATSAPP, external_id="wa-778",
                        sender=Contact(address="+584141234567"),
                        body="🔥 ¡Gana dinero fácil! Haz clic aquí",
                        received_at=local(2026, 12, 1, 18, 5)),
    ]
