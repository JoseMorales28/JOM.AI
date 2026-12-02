"""Umbrales de confirmación del Motor 4 (los únicos que el coach de 5b podrá personalizar).

Las reglas geométricas de los patrones (``patterns.py``) no están aquí: son la «capa base
inmutable» y nunca cambian por aprendizaje.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class SignalThresholds:
    rsi_oversold: float = 35
    rsi_overbought: float = 65
    volume_ratio_min: float = 1.5
    support_atr_factor: float = 0.5
    min_confidence: float = 0.6
