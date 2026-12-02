"""Datos simulados (mock data) reutilizables por las pruebas de todos los motores.

Usuario de ejemplo en Caracas (America/Caracas, UTC-4).
"""

from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from jomai.core.models import (
    SentMessage,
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
    EvaluationCorrection,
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
    TradeDecision,
    TradeErrorCode,
    TradingNote,
    Timeframe,
    Transaction,
    Unit,
    User,
    UserTradeAction,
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



# --- Escenarios de velas (Motor 4) -------------------------------------------

_SCENARIO_START = datetime(2026, 11, 1, tzinfo=UTC)


class _Series:
    """Constructor de series BTC D1 deterministas para los escenarios de velas."""

    def __init__(self, price: float = 100_000.0) -> None:
        self.candles: list[Candle] = []
        self.price = price

    def add(self, o: float, h: float, lo: float, c: float, volume: float = 1_000) -> "_Series":
        self.candles.append(Candle(symbol="BTC", timeframe=Timeframe.D1,
                                   open_time=_SCENARIO_START + timedelta(days=len(self.candles)),
                                   open=o, high=h, low=lo, close=c, volume=volume))
        self.price = c
        return self

    def trend(self, n: int, pct: float, volume: float = 1_000) -> "_Series":
        """``n`` velas que mueven ``pct`` cada una, con sombras de 0,3 %."""
        for _ in range(n):
            o = self.price
            c = o * (1 + pct)
            self.add(o, max(o, c) * 1.003, min(o, c) * 0.997, c, volume)
        return self

    def hammer(self, volume: float = 2_500, body: float = 0.005, lower: float = 0.03) -> "_Series":
        """Martillo alcista: cuerpo ``body``, sombra inferior ``lower`` y superior de 0,2 cuerpos."""
        o = self.price
        c = o * (1 + body)
        return self.add(o, c + 0.2 * (c - o), o * (1 - lower), c, volume)

    def confirm(self, pct: float, volume: float = 1_800) -> "_Series":
        """Vela de confirmación que mueve ``pct`` desde el cierre anterior."""
        o = self.price
        c = o * (1 + pct)
        return self.add(o, max(o, c) * 1.003, min(o, c) * 0.997, c, volume)


def make_candle_scenarios() -> dict[str, list[Candle]]:
    """Escenarios del Motor 4 (BTC, D1) con su resultado esperado con los umbrales por defecto.

    Ver ``docs/superpowers/specs/2026-12-02-motor4-velas-design.md`` §7.
    """
    scenarios: dict[str, list[Candle]] = {}

    # Martillo tras bajada, con volumen alto y vela de confirmación → 1 alerta BUY.
    scenarios["hammer_confirmed"] = _Series().trend(28, -0.01).hammer().confirm(0.02).candles

    # El martillo final de make_candles, sin vela de confirmación → 0 alertas.
    scenarios["hammer_unconfirmed"] = make_candles()

    # Martillo confirmado pero débil: bajada suave y oscilante (RSI neutro), lejos del soporte (una
    # mecha profunda anterior lo marca muy abajo) y sin volumen → 0 alertas.
    weak = _Series()
    for k in range(14):
        weak.trend(1, 0.01)
        if k == 7:  # mecha profunda: fija el soporte muy por debajo del martillo
            o = weak.price
            weak.add(o, o * 1.02, o * 0.92, o * 0.985)
        else:
            weak.trend(1, -0.015)
    scenarios["hammer_weak"] = weak.hammer(volume=1_000, body=0.002, lower=0.005).confirm(
        0.005, volume=1_000).candles

    # Envolvente bajista en techo + confirmación → 1 alerta SELL.
    up = _Series().trend(28, 0.01)
    v1 = up.candles[-1]
    up.add(v1.close * 1.002, v1.close * 1.004, v1.open * 0.993, v1.open * 0.995, 2_500)
    scenarios["bearish_engulfing"] = up.confirm(-0.02).candles

    # Estrella de la mañana: bajada, vela bajista larga, cuerpo pequeño, alcista sobre el medio.
    ms = _Series().trend(27, -0.01)
    o = ms.price
    ms.add(o, o * 1.002, o * 0.97 * 0.998, o * 0.97)                     # v1: -3 %
    o2 = ms.price * 0.998
    ms.add(o2, o2 * 1.003, o2 * 0.997, o2 * 1.001)                        # v2: cuerpo 0,1 %
    ms.add(ms.price, o * 0.997, ms.price * 0.998, o * 0.995, 2_500)       # v3: sobre el medio de v1
    scenarios["morning_star"] = ms.confirm(0.015, 1_500).candles

    # Estrella vespertina: espejo en subida.
    es = _Series().trend(27, 0.01)
    o = es.price
    es.add(o, o * 1.03 * 1.002, o * 0.998, o * 1.03)                      # v1: +3 %
    o2 = es.price * 1.002
    es.add(o2, o2 * 1.003, o2 * 0.997, o2 * 0.999)                        # v2: cuerpo 0,1 %
    es.add(es.price, es.price * 1.002, o * 1.003, o * 1.005, 2_500)       # v3: bajo el medio de v1
    scenarios["evening_star"] = es.confirm(-0.015, 1_500).candles

    # Doji «libélula» (sombra inferior larga) tras bajada: se detecta como DOJI, nunca como martillo.
    dj = _Series().trend(28, -0.01)
    o = dj.price
    dj.add(o, o * 1.0005, o * 0.985, o * 1.0001, 2_500)
    scenarios["doji"] = dj.confirm(0.003).candles  # vela pequeña: no forma estrella de la mañana

    # Vela con forma de martillo tras subida → no es HAMMER.
    scenarios["hammer_in_uptrend"] = _Series().trend(28, 0.01).hammer().confirm(0.02).candles

    # Vela que es a la vez martillo y envolvente alcista, confirmada → una sola alerta.
    he = _Series().trend(27, -0.01)
    o = he.price
    he.add(o, o * 1.001, o * 0.997 * 0.999, o * 0.997)                    # v1: bajista pequeña
    o2 = he.price * 0.999
    c2 = o * 1.001
    he.add(o2, c2 * 1.001, o2 * 0.985, c2, 3_000)                         # v2: martillo envolvente
    scenarios["hammer_engulfing"] = he.confirm(0.02).candles

    return scenarios


# --- Coach de trading (Motor 4, 5b) -------------------------------------------

_COACH_START = datetime(2026, 8, 1, tzinfo=UTC)

COACH_INDEX = {
    # A: martillo 28, confirmación 29, subida → entrada correcta con éxito en 30
    "a_hammer": 28, "a_confirm": 29,
    # B: martillo 47, confirmación 48; la vela 49 es muy amplia y luego cae → error del mercado
    "b_hammer": 47, "b_confirm": 48,
    # C: martillo 67, confirmación 68, subida → sin confirmación, contra el patrón, espera, tardía
    "c_hammer": 67, "c_confirm": 68,
    # D: martillo débil 85 (sin volumen), confirmación 86 → patrón débil en 87
    "d_hammer": 85, "d_confirm": 86,
    # E: subida sin patrones 89–96 → sin patrón en 95 y 96
    # F: martillo 109, confirmación 110 → tercera entrada sin confirmación en 109
    "f_hammer": 109, "f_confirm": 110,
}


def make_coach_candles() -> list[Candle]:
    """Serie BTC D1 de 114 velas (desde 2026-08-01) para el coach. Índices clave en ``COACH_INDEX``."""
    s = _Series()
    s.trend(28, -0.01).hammer().confirm(0.02).trend(5, 0.02)                    # A: 0–34
    s.trend(12, -0.015).hammer().confirm(0.02)                                  # B: 35–48
    o = s.price
    s.add(o, o * 1.01 * 1.08, o * 0.92, o * 1.01)                               # 49: vela muy amplia
    s.trend(1, -0.08).trend(4, 0.0)                                             # 50–54: cae bajo el stop
    s.trend(12, -0.015).hammer().confirm(0.02).trend(4, 0.02)                   # C: 55–72
    s.trend(12, -0.015).hammer(volume=1_000, body=0.002, lower=0.005).confirm(  # D: 73–86
        0.005, volume=1_000)
    s.trend(2, 0.005)                                                           # 87–88
    s.trend(8, 0.01)                                                            # E: 89–96
    s.trend(12, -0.015).hammer().confirm(0.02).trend(3, 0.02)                   # F: 97–113
    return [c.model_copy(update={"open_time": _COACH_START + timedelta(days=i)})
            for i, c in enumerate(s.candles)]


def make_trading_history(
    user: User, candles: list[Candle],
) -> tuple[list[UserTradeAction], list[EvaluationCorrection], list[TradingNote]]:
    """Operaciones simuladas sobre ``make_coach_candles()`` que cubren todo el catálogo de errores,
    una corrección y una nota del usuario."""

    def act(i: int, decision: TradeDecision) -> UserTradeAction:
        return UserTradeAction(
            user_id=user.id, symbol=candles[i].symbol, timeframe=candles[i].timeframe,
            decision=decision, executed_at=candles[i].open_time + timedelta(hours=12),
            price=None if decision == TradeDecision.WAIT else candles[i].close)

    buy, sell, wait = TradeDecision.BUY, TradeDecision.SELL, TradeDecision.WAIT
    actions = [
        act(30, buy),    # A: correcta → éxito
        act(49, buy),    # B: correcta → stop por ruido, volatilidad anómala (mercado)
        act(67, buy),    # C: ERR_SIN_CONFIRMACION (1.ª)
        act(68, buy),    # C: ERR_SIN_CONFIRMACION (2.ª)
        act(69, wait),   # C: espera ante alerta que funciona → oportunidad perdida
        act(69, sell),   # C: ERR_CONTRA_PATRON
        act(72, buy),    # C: ERR_ENTRADA_TARDIA
        act(87, buy),    # D: ERR_PATRON_DEBIL
        act(95, buy),    # E: ERR_SIN_PATRON
        act(96, buy),    # E: sin patrón, pero el usuario lo corrige («fue una noticia»)
        act(109, buy),   # F: ERR_SIN_CONFIRMACION (3.ª) → aviso histórico
        act(111, buy),   # F: correcta
    ]
    corrections = [EvaluationCorrection(
        user_id=user.id, action_id=actions[9].id, remove_error=True,
        comment="Entré por una noticia del mercado, no por impulso.",
        created_at=local(2026, 11, 7, 9), updated_at=local(2026, 11, 7, 9))]
    notes = [
        TradingNote(user_id=user.id, error_code=TradeErrorCode.NO_CONFIRMATION,
                    text="Esperar a que cierre la vela verde de confirmación.",
                    created_at=local(2026, 10, 10, 20), updated_at=local(2026, 10, 10, 20)),
        TradingNote(user_id=user.id, error_code=TradeErrorCode.NO_CONFIRMATION,
                    text="No entrar antes del cierre: ya me pasó varias veces.",
                    created_at=local(2026, 10, 18, 21), updated_at=local(2026, 10, 18, 21)),
    ]
    return actions, corrections, notes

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


# ---------------------------------------------------------------------------
# Motor 5 — mensajería: contactos, historial enviado, bandeja y tareas
# ---------------------------------------------------------------------------

ANA = Contact(name="Ana (Jefa)", address="ana@empresa.com", is_vip=True, relationship="jefe")
CARLOS = Contact(name="Carlos (Socio Proyecto)", address="+584121112233", relationship="socio")
MAMA = Contact(name="Mamá", address="+584142223344", relationship="mamá")
LUIS = Contact(name="Luis", address="+584163334455", relationship="amigo")
BANCO = Contact(name="Banco Mercantil", address="atencion@banco.example", relationship="banco")


def make_sent_history(user: User) -> list[SentMessage]:
    """Mensajes que José escribió él mismo (su estilo real por contexto)."""
    wa, mail = Channel.WHATSAPP, Channel.EMAIL
    rows = [
        # Laboral: «Hola {nombre},», «dale/perfecto/revisamos/en concreto», sin emojis
        (CARLOS, wa, "Hola Carlos, dale. Revisamos el modelo de datos hoy en la tarde. "
                     "Cualquier cosa me avisas."),
        (CARLOS, wa, "Hola Carlos, perfecto. En concreto falta probar el clasificador, mañana lo "
                     "dejamos listo."),
        (ANA, mail, "Hola Ana, ya te envié el informe. Revisamos los números en la reunión. "
                    "Cualquier cosa me avisas."),
        (ANA, mail, "Hola Ana, dale. Mañana a las 10 te paso las cifras. Cualquier cosa me avisas."),
        (CARLOS, wa, "Dale, revisamos eso el jueves. En concreto necesito los datos de ventas."),
        (CARLOS, wa, "Hola Carlos, perfecto. Ya subí los cambios al repositorio. "
                     "Cualquier cosa me avisas."),
        (ANA, mail, "Hola Ana, listo. El presupuesto queda en 1200 dólares, en concreto lo "
                    "revisamos el lunes."),
        (CARLOS, wa, "Hola Carlos, dale. Hoy a las 4 te paso el avance."),
        (ANA, mail, "Hola Ana, perfecto. Revisamos la propuesta y te confirmo el viernes a las 9. "
                    "Cualquier cosa me avisas."),
        (CARLOS, wa, "Perfecto, en concreto lo dejamos listo hoy. Cualquier cosa me avisas."),
        # Cercano: «Epa», «listo/va/de una», emojis, frases cortas
        (LUIS, wa, "Epa Luis, de una 😄 nos vemos a las 8"),
        (LUIS, wa, "Va, listo. Paso por ti a las 7 🙌"),
        (MAMA, wa, "Epa ma, todo bien por aquí ❤️ ¿y tú?"),
        (MAMA, wa, "Listo ma, mañana te llamo 😘"),
        (LUIS, wa, "Jajaja de una, dale 😂"),
        (MAMA, wa, "Va ma, el domingo voy a almorzar ❤️"),
        (LUIS, wa, "Epa Luis, listo. ¿Dónde nos vemos?"),
        (MAMA, wa, "Epa ma, ya llegué 🙌"),
        (LUIS, wa, "De una, va 👍"),
        (MAMA, wa, "Listo, te aviso cuando salga 😘"),
        # Formal: «Buenos días,», frases completas
        (BANCO, mail, "Buenos días, les escribo para solicitar la constancia de saldo de mi "
                      "cuenta. Quedo atento, gracias."),
        (BANCO, mail, "Buenos días, adjunto el comprobante de pago de la tarjeta. Por favor "
                      "confirmar la recepción. Gracias."),
        (BANCO, mail, "Buenos días, ¿podrían indicarme el horario de atención de la agencia de "
                      "Chacao? Gracias."),
    ]
    start = local(2026, 11, 2, 9)
    return [
        SentMessage(user_id=user.id, channel=channel, recipient=contact, body=body,
                    sent_at=start + timedelta(days=i))
        for i, (contact, channel, body) in enumerate(rows)
    ]


def make_inbox(user: User) -> list[IncomingMessage]:
    """Bandeja del miércoles 02/12/2026 (Caracas)."""
    uid = user.id

    def msg(ext, contact, channel, body, hh, mm=0, subject=None):
        return IncomingMessage(user_id=uid, channel=channel, external_id=ext, sender=contact,
                               subject=subject, body=body, received_at=local(2026, 12, 2, hh, mm))

    wa, mail = Channel.WHATSAPP, Channel.EMAIL
    return [
        msg("wa-104", CARLOS, wa, "Oye, ¿pudiste revisar lo del algoritmo? Avísame si lo dejamos "
                                  "listo hoy.", 8, 10),
        msg("gm-201", ANA, mail, "José, necesito las cifras del trimestre antes de las 9am.", 7, 30,
            subject="URGENTE: cifras para la reunión"),
        msg("wa-105", LUIS, wa, "¿Nos vemos más tarde?", 8, 12),
        msg("wa-106", MAMA, wa, "Hola mijo, ¿cómo va todo? 😘", 8, 5),
        msg("wa-107", CARLOS, wa, "¿Estás libre hoy a las 3pm para revisar el presupuesto?", 8, 14),
        msg("wa-108", CARLOS, wa, "¿Podemos vernos hoy a las 9:30 para lo del clasificador?", 8, 15),
        msg("gm-202", BANCO, mail, "Estimado cliente, le informamos que su estado de cuenta de "
                                   "noviembre ya está disponible en línea.", 6, 0,
            subject="Estado de cuenta disponible"),
        msg("gm-203", Contact(name="Tienda Online", address="news@tienda.example"), mail,
            "Oferta exclusiva: 30% de descuento en tu suscripción. Si no deseas recibir más "
            "correos, puedes darte de baja.", 6, 30, subject="Solo por hoy"),
        msg("wa-779", Contact(address="+584147654321"), wa,
            "🔥 ¡Gana dinero fácil! Haz clic aquí http://bit.ly/xyz", 7, 0),
        msg("gm-204", Contact(name="Pedro Gómez", address="pedro@cliente.example"), mail,
            "Hola, ¿me podría enviar la cotización del servicio?", 8, 0,
            subject="Cotización"),
    ]


def make_comm_tasks(user: User) -> list[Task]:
    """Tareas que el Motor 5 consulta para no inventar respuestas."""
    uid = user.id
    return [
        Task(user_id=uid, title="Preparar cifras del trimestre", category=TaskCategory.WORK,
             urgency=5, impact=5, energy_required=3, estimated_minutes=60,
             due_at=local(2026, 12, 2, 9)),
        Task(user_id=uid, title="Revisar el algoritmo de mensajería", category=TaskCategory.WORK,
             urgency=4, impact=4, energy_required=3, estimated_minutes=90,
             due_at=local(2026, 12, 2, 18)),
    ]
