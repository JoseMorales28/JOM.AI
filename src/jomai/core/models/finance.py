"""Motor 3 — Finanzas personales y reportes PDF."""

import uuid
from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import AwareDatetime, Field

from .base import CurrencyCode, JomModel, Money, Score, UserOwned, YearMonth, utcnow


class TransactionDirection(StrEnum):
    EXPENSE = "expense"
    INCOME = "income"
    TRANSFER = "transfer"


class ExpenseNature(StrEnum):
    """Clasificación que exige la Fase 1."""

    FIXED = "fixed"  # mismo monto cada mes (alquiler, cuota)
    VARIABLE = "variable"  # necesario pero de monto variable (mercado, gasolina)
    RECURRING = "recurring"  # periódico pero prescindible (suscripciones)
    EXTRAORDINARY = "extraordinary"  # puntual / fuera de patrón


class ExpenseCategory(StrEnum):
    HOUSING = "housing"
    UTILITIES = "utilities"
    GROCERIES = "groceries"
    DINING = "dining"
    TRANSPORT = "transport"
    HEALTH = "health"
    EDUCATION = "education"
    ENTERTAINMENT = "entertainment"
    SUBSCRIPTIONS = "subscriptions"
    SHOPPING = "shopping"
    DEBT = "debt"
    SAVINGS_INVESTMENT = "savings_investment"
    INCOME = "income"
    OTHER = "other"


class RateSource(StrEnum):
    """Fuente de la tasa de cambio usada para convertir a la moneda del reporte."""

    BCV = "bcv"  # oficial (USD y EUR)
    BINANCE_P2P = "binance_p2p"  # USDT/VES
    PARALLEL = "parallel"  # dólar paralelo


class ExchangeRate(JomModel):
    """Tasa de una fuente en una fecha: ``rate`` VES por 1 unidad de ``base_currency``."""

    source: RateSource
    base_currency: CurrencyCode = Field(description="USD, EUR o USDT.")
    quote_currency: CurrencyCode = "VES"
    rate: Decimal = Field(gt=0)
    effective_date: date


class Transaction(UserOwned):
    occurred_at: AwareDatetime
    amount: Money = Field(description="Siempre positivo; el sentido lo da 'direction'.")
    direction: TransactionDirection = TransactionDirection.EXPENSE
    description: str = Field(min_length=1, max_length=300)
    merchant: str | None = None
    payment_method: str | None = None

    # Salida del clasificador (Motor 3)
    category: ExpenseCategory | None = None
    nature: ExpenseNature | None = None
    classification_confidence: Score | None = None
    is_manual_override: bool = Field(
        default=False, description="El usuario corrigió la clasificación (no reescribir)."
    )


class Budget(UserOwned):
    month: YearMonth
    category: ExpenseCategory
    limit: Money


class ReportType(StrEnum):
    EXECUTIVE = "executive"  # KPIs de alto nivel
    DETAILED_BY_CATEGORY = "detailed_by_category"  # categorías, comercios, fechas
    MONTHLY_COMPARISON = "monthly_comparison"  # evolución vs meses anteriores


class ReportRequest(UserOwned):
    report_type: ReportType
    period: YearMonth
    compare_with_months: int = Field(
        default=3, ge=1, le=24, description="Solo para MONTHLY_COMPARISON."
    )
    currency: CurrencyCode = "USD"
    rate_source: RateSource | None = Field(
        default=None, description="None ⇒ la tasa preferida del usuario."
    )
    include_charts: bool = True


class CategoryTotal(JomModel):
    category: ExpenseCategory
    total: Money
    transaction_count: int = Field(ge=0)
    budget_limit: Money | None = None


class MonthlySummary(JomModel):
    """Agregado mensual que consume el generador de PDF."""

    user_id: uuid.UUID
    period: YearMonth
    total_income: Money
    total_expenses: Money
    by_category: list[CategoryTotal] = Field(default_factory=list)
    by_nature: dict[ExpenseNature, Money] = Field(default_factory=dict)
    rate_source: RateSource | None = None


class GeneratedReport(UserOwned):
    request_id: uuid.UUID
    file_path: str
    generated_at: AwareDatetime = Field(default_factory=utcnow)
    page_count: int = Field(ge=1)
