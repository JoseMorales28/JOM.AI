"""Motor 4 — Análisis técnico de velas (candlesticks).

Nota: las velas usan ``float`` (no ``Decimal``) porque los cálculos de
indicadores son vectoriales y numéricos; el dinero del usuario sigue en
``Money``. Las alertas son informativas: JOM.AI no ejecuta órdenes.
"""

import uuid
from enum import StrEnum
from typing import Self

from pydantic import AwareDatetime, ConfigDict, Field, model_validator

from .base import ApprovalStatus, CurrencyCode, JomModel, Score, UserOwned


class AssetClass(StrEnum):
    CRYPTO = "crypto"
    STOCK = "stock"
    ETF = "etf"
    FOREX = "forex"


class Timeframe(StrEnum):
    M15 = "15m"
    H1 = "1h"
    H4 = "4h"
    D1 = "1d"
    W1 = "1w"


class Asset(JomModel):
    symbol: str = Field(min_length=1, max_length=20, description="BTC, AAPL...")
    asset_class: AssetClass
    quote_currency: CurrencyCode = "USD"
    exchange: str | None = Field(default=None, description="BINANCE, NASDAQ...")

    @property
    def pair(self) -> str:
        return f"{self.symbol}/{self.quote_currency}"


class WatchlistItem(UserOwned):
    asset: Asset
    timeframes: list[Timeframe] = Field(default_factory=lambda: [Timeframe.H4, Timeframe.D1])
    alerts_enabled: bool = True


class Candle(JomModel):
    """Vela OHLCV inmutable."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    symbol: str
    timeframe: Timeframe
    open_time: AwareDatetime
    open: float = Field(gt=0)
    high: float = Field(gt=0)
    low: float = Field(gt=0)
    close: float = Field(gt=0)
    volume: float = Field(ge=0)

    @model_validator(mode="after")
    def _check_ohlc(self) -> Self:
        if self.high < max(self.open, self.close) or self.low > min(self.open, self.close):
            raise ValueError("Vela incoherente: high/low no contienen open/close")
        return self

    # Geometría útil para el detector de patrones
    @property
    def body(self) -> float:
        return abs(self.close - self.open)

    @property
    def range(self) -> float:
        return self.high - self.low

    @property
    def upper_shadow(self) -> float:
        return self.high - max(self.open, self.close)

    @property
    def lower_shadow(self) -> float:
        return min(self.open, self.close) - self.low

    @property
    def is_bullish(self) -> bool:
        return self.close > self.open


class CandlePattern(StrEnum):
    HAMMER = "hammer"
    BULLISH_ENGULFING = "bullish_engulfing"
    BEARISH_ENGULFING = "bearish_engulfing"
    DOJI = "doji"
    MORNING_STAR = "morning_star"
    EVENING_STAR = "evening_star"


class SignalDirection(StrEnum):
    BUY = "buy"
    SELL = "sell"
    NEUTRAL = "neutral"


class PatternDetection(JomModel):
    pattern: CandlePattern
    symbol: str
    timeframe: Timeframe
    candle_times: list[AwareDatetime] = Field(min_length=1)
    bias: SignalDirection
    strength: Score


class IndicatorSnapshot(JomModel):
    """Indicadores de confirmación en el instante de la señal."""

    rsi: float | None = Field(default=None, ge=0, le=100)
    sma_fast: float | None = None
    sma_slow: float | None = None
    ema_fast: float | None = None
    ema_slow: float | None = None
    volume_ratio: float | None = Field(
        default=None, ge=0, description="Volumen actual / media de volumen."
    )


class TradeAlert(UserOwned):
    """Alerta de compra/venta: patrón + confirmaciones. Solo se emite si
    supera el umbral de confianza (reduce falsos positivos)."""

    asset: Asset
    timeframe: Timeframe
    direction: SignalDirection
    pattern: PatternDetection
    indicators: IndicatorSnapshot
    confirmations: list[str] = Field(
        default_factory=list, description="Confirmaciones cumplidas, p. ej. ['vela_confirmacion']."
    )
    unmet_confirmations: list[str] = Field(
        default_factory=list,
        description="Confirmaciones evaluadas que no se cumplieron, p. ej. ['volumen_alto'].",
    )
    confidence: Score
    price_at_signal: float = Field(gt=0)
    status: ApprovalStatus = ApprovalStatus.PENDING


# ---------------------------------------------------------------------------
# Coach de trading (Paso 5b)
# ---------------------------------------------------------------------------


class TradeDecision(StrEnum):
    BUY = "buy"
    SELL = "sell"
    WAIT = "wait"


class TradeErrorCode(StrEnum):
    """Catálogo de errores del usuario aprobado (pesos en el motor)."""

    NO_PATTERN = "ERR_SIN_PATRON"
    AGAINST_PATTERN = "ERR_CONTRA_PATRON"
    NO_CONFIRMATION = "ERR_SIN_CONFIRMACION"
    WEAK_PATTERN = "ERR_PATRON_DEBIL"
    LATE_ENTRY = "ERR_ENTRADA_TARDIA"


class TradeOutcome(StrEnum):
    SUCCESS = "success"  # tocó el objetivo antes que el stop
    FAILURE = "failure"  # tocó el stop primero
    NEUTRAL = "neutral"  # ninguno en la ventana
    PENDING = "pending"  # aún no hay velas suficientes


class ErrorAttribution(StrEnum):
    USER = "user"
    MARKET = "market"
    NONE = "none"


class FeedbackLevel(StrEnum):
    POSITIVE = "positive"
    INFO = "info"
    WARNING = "warning"
    HISTORICAL_WARNING = "historical_warning"


class UserTradeAction(UserOwned):
    """Operación (o espera) registrada por el usuario."""

    symbol: str
    timeframe: Timeframe
    decision: TradeDecision
    executed_at: AwareDatetime
    price: float | None = Field(default=None, gt=0, description="Obligatorio salvo en WAIT.")
    alert_id: uuid.UUID | None = Field(default=None, description="Alerta a la que responde (informativo).")

    @model_validator(mode="after")
    def _check_price(self) -> Self:
        if self.decision != TradeDecision.WAIT and self.price is None:
            raise ValueError("Una compra o venta necesita precio.")
        return self


class TradeEvaluation(UserOwned):
    """Evaluación de una operación frente a la teoría de velas."""

    action_id: uuid.UUID
    symbol: str
    timeframe: Timeframe
    decision: TradeDecision
    pattern: PatternDetection | None = None
    alert_id: uuid.UUID | None = None
    rules_met: list[str] = Field(default_factory=list)
    rules_unmet: list[str] = Field(default_factory=list)
    expected_decision: TradeDecision
    candles_after_confirmation: int | None = None
    error_code: TradeErrorCode | None = None
    error_magnitude: float = Field(ge=0, le=1)
    outcome: TradeOutcome | None = None
    attribution: ErrorAttribution
    anomalous_volatility: bool = False
    missed_opportunity: bool = False
    corrected: bool = False


class EvaluationCorrection(UserOwned):
    """Corrección del usuario a una evaluación: su versión prevalece."""

    action_id: uuid.UUID
    remove_error: bool = Field(default=False, description="«No fue mi error».")
    error_code: TradeErrorCode | None = None
    outcome: TradeOutcome | None = None
    comment: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _check_change(self) -> Self:
        if self.remove_error and self.error_code is not None:
            raise ValueError("No se puede quitar el error y reasignarlo a la vez.")
        if not self.remove_error and self.error_code is None and self.outcome is None:
            raise ValueError("La corrección debe cambiar algo.")
        return self


class TradingNote(UserOwned):
    """Nota propia del usuario sobre un error; JomAI la cita cuando se repite."""

    error_code: TradeErrorCode
    text: str = Field(min_length=1, max_length=280)


class RecurrentError(JomModel):
    code: TradeErrorCode
    frequency: int = Field(ge=1, description="En las últimas 20 operaciones.")
    is_recurrent: bool


class TraderProfile(JomModel):
    user_id: uuid.UUID
    precision_index: Score
    learning_factor: float = Field(ge=0.1, le=0.3)
    trades_evaluated: int = Field(ge=0)
    errors: list[RecurrentError] = Field(default_factory=list)
    volume_ratio_min: float = Field(gt=0)
    min_confidence: float = Field(ge=0, le=1)


class CoachFeedback(JomModel):
    action_id: uuid.UUID
    level: FeedbackLevel
    message: str
    user_note: TradingNote | None = None
    next_signal_adjustment: str | None = None


class CoachReport(JomModel):
    evaluations: list[TradeEvaluation] = Field(default_factory=list)
    profile: TraderProfile
    feedback: list[CoachFeedback] = Field(default_factory=list)
