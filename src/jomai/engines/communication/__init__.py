"""Motor 5 — Mensajería (Email y WhatsApp): clasificación, estilo, borradores y aprendizaje. Paso 6."""

from .classifier import classify_message
from .style import build_style_profiles

__all__ = ["build_style_profiles", "classify_message"]
