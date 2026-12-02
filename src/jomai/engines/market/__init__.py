"""Motor 4 — Análisis técnico de velas: indicadores, patrones y alertas confirmadas. Paso 5."""

from .alerts import generate_trade_alerts
from .coach import build_trader_profile, evaluate_trades, run_coach, thresholds_for
from .outcome import trade_outcome
from .patterns import detect_patterns
from .rules import SignalThresholds

__all__ = [
    "SignalThresholds",
    "build_trader_profile",
    "detect_patterns",
    "evaluate_trades",
    "generate_trade_alerts",
    "run_coach",
    "thresholds_for",
    "trade_outcome",
]
