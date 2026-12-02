"""Motor 5 — Mensajería (Email y WhatsApp): clasificación, estilo, borradores y aprendizaje. Paso 6."""

from .classifier import classify_message
from .drafting import draft_reply, process_inbox, process_message
from .learning import learn_from_outcome
from .style import build_style_profiles

__all__ = [
    "build_style_profiles",
    "classify_message",
    "draft_reply",
    "learn_from_outcome",
    "process_inbox",
    "process_message",
]
