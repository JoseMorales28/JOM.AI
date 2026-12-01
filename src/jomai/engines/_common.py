"""Utilidades compartidas por los motores: ids deterministas y construcción de señales."""

import uuid
from typing import Any

from jomai.core.models import DailyContext, EngineName, Signal, SignalType

ID_NAMESPACE = uuid.UUID("6b1f3c2e-7d4a-4e0b-9a51-2f6c8d0e1a37")
"""Espacio para ids deterministas (uuid5): mismas entradas → mismos ids."""


def stable_id(*parts: object) -> uuid.UUID:
    return uuid.uuid5(ID_NAMESPACE, "|".join(str(p) for p in parts))


def make_signal(
    ctx: DailyContext,
    source: EngineName,
    kind: SignalType,
    severity: float,
    ids: list[uuid.UUID],
    payload: dict[str, Any],
    key: str = "",
) -> Signal:
    """Señal reproducible: id derivado de su contenido y ``emitted_at = ctx.now``.

    ``key`` distingue señales sobre las mismas entidades calculadas de forma distinta
    (p. ej. con otra fuente de tasa)."""
    parts = (kind, *ids, ctx.now.isoformat(), *((key,) if key else ()))
    return Signal(id=stable_id(*parts), user_id=ctx.user.id,
                  source=source, type=kind, severity=severity, emitted_at=ctx.now,
                  related_entity_ids=ids, payload=payload)
