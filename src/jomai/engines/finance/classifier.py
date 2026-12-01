"""Clasificador de transacciones por reglas + historial (Motor 3).

- Categoría: reglas sobre el comercio (confianza 0.9) y la descripción (0.75); si nada
  coincide, ``OTHER`` (0.3).
- Naturaleza: según el historial del mismo comercio/concepto en los 6 meses previos,
  comparado en USD con la tasa preferida del usuario (el bolívar no es comparable mes a mes).

Ver ``docs/superpowers/specs/2026-12-01-motor3-finanzas-design.md`` §5.2.
"""

import re
import unicodedata
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from zoneinfo import ZoneInfo

from jomai.core.models import (
    DailyContext,
    EngineName,
    EngineResult,
    ExchangeRate,
    ExpenseCategory,
    ExpenseNature,
    Signal,
    SignalType,
    Transaction,
    TransactionDirection,
)

from .._common import make_signal
from .rates import RateTable

C, N = ExpenseCategory, ExpenseNature

RULES: dict[ExpenseCategory, tuple[str, ...]] = {
    C.HOUSING: ("alquiler", "arriendo", "condominio"),
    C.UTILITIES: ("cantv", "corpoelec", "hidrocapital", "internet", "luz", "agua", "gas",
                  "movistar", "digitel"),
    C.GROCERIES: ("supermercado", "automercado", "gama", "central madeirense", "madeirense",
                  "forum", "mercado", "minalba", "agua minalba"),
    C.DINING: ("restaurante", "cena", "almuerzo", "pizza", "cafe", "la casa del llano",
               "uber eats", "pedidosya", "yummy"),
    C.TRANSPORT: ("gasolina", "uber", "ridery", "metro", "estacionamiento"),
    C.HEALTH: ("farmacia", "farmatodo", "locatel", "medico", "clinica", "gimnasio", "gym"),
    C.EDUCATION: ("colegio", "universidad", "curso", "matricula"),
    C.ENTERTAINMENT: ("cine", "cinex", "concierto", "teatro"),
    C.SUBSCRIPTIONS: ("netflix", "spotify", "disney", "youtube premium", "icloud", "chatgpt",
                      "prime video"),
    C.SHOPPING: ("amazon", "mercadolibre", "mercado libre", "tienda", "ropa"),
    C.DEBT: ("prestamo", "cuota", "tarjeta de credito"),
    C.SAVINGS_INVESTMENT: ("ahorro", "inversion"),
}
MERCHANT_CONFIDENCE = Decimal("0.9")
DESCRIPTION_CONFIDENCE = Decimal("0.75")
UNKNOWN_CONFIDENCE = Decimal("0.3")
DIRECTION_CONFIDENCE = Decimal("1.0")
NO_HISTORY_FACTOR = Decimal("0.85")

DISPENSABLE = frozenset({C.SUBSCRIPTIONS, C.ENTERTAINMENT, C.DINING, C.SHOPPING})
DEFAULT_NATURE = {
    **dict.fromkeys((C.GROCERIES, C.TRANSPORT, C.UTILITIES, C.HEALTH), N.VARIABLE),
    **dict.fromkeys((C.HOUSING, C.DEBT, C.EDUCATION), N.FIXED),
    C.SUBSCRIPTIONS: N.RECURRING,
}
HISTORY_MONTHS = 6
STABLE_TOLERANCE = Decimal("0.05")
OUTLIER_FACTOR = Decimal(3)
OUTLIER_SEVERITY_RATIO = Decimal(6)
SIGNAL_LOOKBACK = timedelta(days=30)
COMPARE_CURRENCY = "USD"

MONTHS = frozenset({
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
    "septiembre", "setiembre", "octubre", "noviembre", "diciembre",
})


def normalize(text: str) -> str:
    """Minúsculas, sin acentos ni signos, espacios simples."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plain.lower()).split())


def _match(text: str) -> ExpenseCategory | None:
    """Categoría de la frase más específica (más larga) que aparece como palabras completas;
    así «mercado libre» gana a «mercado» y «uber eats» a «uber»."""
    padded = f" {normalize(text)} "
    best: tuple[int, ExpenseCategory] | None = None
    for category, phrases in RULES.items():
        for phrase in phrases:
            if f" {phrase} " in padded and (best is None or len(phrase) > best[0]):
                best = (len(phrase), category)
    return best[1] if best else None


def categorize(tx: Transaction) -> tuple[ExpenseCategory, Decimal]:
    if tx.direction == TransactionDirection.INCOME:
        return C.INCOME, DIRECTION_CONFIDENCE
    if tx.merchant and (category := _match(tx.merchant)):
        return category, MERCHANT_CONFIDENCE
    if category := _match(tx.description):
        return category, DESCRIPTION_CONFIDENCE
    return C.OTHER, UNKNOWN_CONFIDENCE


def history_key(tx: Transaction) -> str:
    if tx.merchant:
        return normalize(tx.merchant)
    words = [w for w in normalize(tx.description).split() if w not in MONTHS and not w.isdigit()]
    return " ".join(words)


def _month_index(day: date) -> int:
    return day.year * 12 + day.month - 1


def classify_transactions(
    ctx: DailyContext, transactions: list[Transaction], rates: list[ExchangeRate]
) -> EngineResult[list[Transaction]]:
    """Devuelve copias con categoría, naturaleza y confianza; respeta las correcciones manuales.

    Emite ``UNUSUAL_EXPENSE`` para gastos atípicos de los últimos 30 días.
    """
    tz = ZoneInfo(ctx.user.regional.timezone)
    table = RateTable(rates)
    source = ctx.user.regional.preferred_rate_source
    warnings: list[str] = []

    # Montos comparables (USD) agrupados por clave de historial: (índice de mes, monto).
    usd: dict[int, Decimal | None] = {}
    by_key: dict[str, list[tuple[int, Decimal]]] = {}
    for i, tx in enumerate(transactions):
        day = tx.occurred_at.astimezone(tz).date()
        converted = table.convert(tx.amount, COMPARE_CURRENCY, day, source)
        usd[i] = converted.amount if converted else None
        if converted and tx.direction == TransactionDirection.EXPENSE:
            by_key.setdefault(history_key(tx), []).append((_month_index(day), converted.amount))
    missing = sum(1 for v in usd.values() if v is None)
    if missing:
        warnings.append(f"{missing} transacción(es) sin tasa de cambio disponible: su naturaleza "
                        "se decide sin comparar con el historial.")

    out: list[Transaction] = []
    signals: list[Signal] = []
    for i, tx in enumerate(transactions):
        if tx.is_manual_override:
            out.append(tx.model_copy(deep=True))
            continue
        category, confidence = categorize(tx)
        nature: ExpenseNature | None = None
        if tx.direction == TransactionDirection.EXPENSE:
            month = _month_index(tx.occurred_at.astimezone(tz).date())
            prior = [
                amount for m, amount in by_key.get(history_key(tx), [])
                if month - HISTORY_MONTHS <= m < month
            ]
            amount = usd[i]
            if prior and amount is not None:
                typical = Decimal(median(prior))
                if typical > 0 and amount > OUTLIER_FACTOR * typical:
                    nature = N.EXTRAORDINARY
                    ratio = amount / typical
                    if ctx.now - SIGNAL_LOOKBACK <= tx.occurred_at <= ctx.now:
                        signals.append(make_signal(
                            ctx, EngineName.FINANCE, SignalType.UNUSUAL_EXPENSE,
                            float(min(Decimal(1), ratio / OUTLIER_SEVERITY_RATIO)
                                  .quantize(Decimal("0.0001"))),
                            [tx.id],
                            {"description": tx.description, "amount_usd": str(amount),
                             "typical_usd": str(typical.quantize(Decimal("0.01"))),
                             "ratio": str(ratio.quantize(Decimal("0.01")))},
                        ))
                elif category in DISPENSABLE:
                    nature = N.RECURRING
                elif abs(amount - typical) <= STABLE_TOLERANCE * typical:
                    nature = N.FIXED
                else:
                    nature = N.VARIABLE
            else:
                nature = DEFAULT_NATURE.get(category, N.EXTRAORDINARY)
                confidence *= NO_HISTORY_FACTOR
        out.append(tx.model_copy(update={
            "category": category,
            "nature": nature,
            "classification_confidence": float(
                confidence.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        }, deep=True))

    return EngineResult[list[Transaction]](
        engine=EngineName.FINANCE, user_id=ctx.user.id, data=out, signals=signals,
        warnings=warnings,
    )
