"""Motor 3 — Finanzas personales y reportes en la app."""

import uuid
from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import AwareDatetime, Field

from .base import CurrencyCode, JomModel, Money, Score, UserOwned, YearMonth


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
    DETAILED = "detailed"  # por categoría, comercio o fecha
    MONTHLY_COMPARISON = "monthly_comparison"  # evolución vs meses anteriores


class ReportGrouping(StrEnum):
    CATEGORY = "category"
    MERCHANT = "merchant"
    DATE = "date"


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
    group_by: ReportGrouping = Field(
        default=ReportGrouping.CATEGORY, description="Solo para DETAILED."
    )
    nature_filter: ExpenseNature | None = Field(
        default=None, description="Solo para DETAILED; None = todas las naturalezas."
    )


class CategoryTotal(JomModel):
    category: ExpenseCategory
    total: Money
    transaction_count: int = Field(ge=0)
    budget_limit: Money | None = None


class MonthlySummary(JomModel):
    """Agregado mensual que alimenta los reportes."""

    user_id: uuid.UUID
    period: YearMonth
    total_income: Money
    total_expenses: Money
    by_category: list[CategoryTotal] = Field(default_factory=list)
    by_nature: dict[ExpenseNature, Money] = Field(default_factory=dict)
    rate_source: RateSource | None = None


class ReportAlertKind(StrEnum):
    """Mismos valores que ``SignalType`` (no se importa para evitar un ciclo de módulos)."""

    BUDGET_OVERRUN = "budget_overrun"
    UNUSUAL_EXPENSE = "unusual_expense"


class ReportAlert(JomModel):
    """Alerta mostrada en el reporte Ejecutivo."""

    kind: ReportAlertKind
    category: ExpenseCategory
    amount: Money = Field(description="Gastado en la categoría / monto convertido del gasto.")
    limit: Money | None = Field(default=None, description="Solo BUDGET_OVERRUN.")
    transaction: Transaction | None = Field(default=None, description="Solo UNUSUAL_EXPENSE.")
    severity: Score


class ReportLine(JomModel):
    transaction: Transaction = Field(description="Clasificada, con monto y moneda originales.")
    amount: Money = Field(description="Convertido a la moneda del reporte.")


class TransactionGroup(JomModel):
    key: str = Field(description="Valor de ExpenseCategory, comercio o fecha ISO (YYYY-MM-DD).")
    total: Money
    transaction_count: int = Field(ge=0)
    budget_limit: Money | None = Field(default=None, description="Solo agrupando por categoría.")
    lines: list[ReportLine] = Field(default_factory=list)


class MonthPoint(JomModel):
    period: YearMonth
    total_expenses: Money
    by_nature: dict[ExpenseNature, Money] = Field(default_factory=dict)


class CategoryChange(JomModel):
    category: ExpenseCategory
    current: Money
    average_previous: Money
    change: Money = Field(description="current − average_previous (con signo).")


class ReportBase(JomModel):
    """Campos comunes de los tres reportes."""

    user_id: uuid.UUID
    period: YearMonth
    currency: CurrencyCode
    rate_source: RateSource


class ExecutiveReport(ReportBase):
    total_income: Money
    total_expenses: Money
    savings: Money = Field(description="Ingresos − gastos (puede ser negativo).")
    savings_rate: float | None = Field(description="savings / ingresos; None si ingresos = 0.")
    income_change: float | None = Field(description="Fracción vs. mes anterior (0.05 = +5 %).")
    expense_change: float | None
    by_nature: dict[ExpenseNature, Money]
    top_categories: list[CategoryTotal]
    alerts: list[ReportAlert]


class DetailedReport(ReportBase):
    group_by: ReportGrouping
    nature_filter: ExpenseNature | None
    total: Money
    transaction_count: int = Field(ge=0)
    groups: list[TransactionGroup]


class ComparisonReport(ReportBase):
    compared_months: list[YearMonth] = Field(description="Meses anteriores con datos.")
    current_total: Money
    average_previous_total: Money | None
    total_change: float | None = Field(description="Fracción; None sin meses de comparación.")
    series: list[MonthPoint]
    by_category: list[CategoryChange] = Field(description="Ordenado por |change| desc.")
    biggest_change: CategoryChange | None
