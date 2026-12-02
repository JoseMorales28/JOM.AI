"""Motor 4 — Análisis técnico de velas: indicadores, patrones y alertas confirmadas. Paso 5."""

from .alerts import generate_trade_alerts
from .coach import evaluate_trades
from .outcome import trade_outcome
from .patterns import detect_patterns
from .rules import SignalThresholds

__all__ = [
    "SignalThresholds",
    "detect_patterns",
    "evaluate_trades",
    "generate_trade_alerts",
    "trade_outcome",
]
