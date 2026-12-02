"""Motor 4 — Análisis técnico de velas (candlesticks).

Nota: las velas usan ``float`` (no ``Decimal``) porque los cálculos de
indicadores son vectoriales y numéricos; el dinero del usuario sigue en
``Money``. Las alertas son informativas: JOM.AI no ejecuta órdenes.
"""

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
