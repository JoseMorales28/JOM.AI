"""Tipos base compartidos por todos los motores de JOM.AI.

Reglas del esquema:
- Todas las fechas/horas son *timezone-aware* (se guardan en UTC y se
  convierten a la zona horaria del usuario solo para cálculos regionales).
- Los montos de dinero usan ``Decimal`` + código de moneda (nunca ``float``).
- Las puntuaciones normalizadas van de 0.0 a 1.0 (tipo ``Score``).
- Las escalas subjetivas (urgencia, impacto, energía) van de 1 a 5 (``Level``).
"""

import uuid
from datetime import UTC, datetime, time, timedelta, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)


def utcnow() -> datetime:
    """Fecha/hora actual en UTC (con zona horaria)."""
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Tipos anotados reutilizables
# ---------------------------------------------------------------------------

Score = Annotated[float, Field(ge=0.0, le=1.0)]
"""Valor normalizado 0..1 (confianza, severidad, rendimiento...)."""

Level = Annotated[int, Field(ge=1, le=5)]
"""Escala subjetiva 1..5 (1 = muy bajo, 5 = muy alto)."""


def _validate_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"Zona horaria IANA inválida: {value!r}") from exc
    return value


TimeZoneName = Annotated[str, AfterValidator(_validate_timezone)]
"""Nombre IANA de zona horaria, p. ej. ``America/Caracas``."""

CurrencyCode = Annotated[str, Field(pattern=r"^[A-Z]{3,5}$")]
"""Código de moneda: ISO 4217 (USD, VES, EUR) o ticker estable (USDT)."""

CountryCode = Annotated[str, Field(pattern=r"^[A-Z]{2}$")]
"""Código de país ISO 3166-1 alfa-2 (VE, CO, ES...)."""

YearMonth = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
"""Periodo mensual en formato ``YYYY-MM``."""

Weekday = Annotated[int, Field(ge=0, le=6)]
"""Día de la semana: 0 = lunes ... 6 = domingo (convención de ``datetime``)."""


# ---------------------------------------------------------------------------
# Enumeraciones transversales
# ---------------------------------------------------------------------------


class EngineName(StrEnum):
    """Identificador de cada motor del sistema."""

    DAILY_LIFE = "daily_life"  # Motor 1
    WELLBEING = "wellbeing"  # Motor 2
    FINANCE = "finance"  # Motor 3
    MARKET = "market"  # Motor 4
    COMMUNICATION = "communication"  # Motor 5
    ORCHESTRATOR = "orchestrator"  # Núcleo central


class PriorityLevel(StrEnum):
    """Nivel de prioridad legible, común a tareas, mensajes y alertas."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NOISE = "noise"  # ruido / spam / irrelevante

    @classmethod
    def from_score(cls, score: float) -> "PriorityLevel":
        """Convierte una puntuación 0..1 en un nivel de prioridad."""
        if score >= 0.85:
            return cls.CRITICAL
        if score >= 0.65:
            return cls.HIGH
        if score >= 0.40:
            return cls.MEDIUM
        if score >= 0.15:
            return cls.LOW
        return cls.NOISE


class ApprovalStatus(StrEnum):
    """Ciclo de vida de todo lo que la IA propone y el usuario aprueba
    (principio de UX "Un Solo Toque")."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXECUTED = "executed"
    EXPIRED = "expired"


# ---------------------------------------------------------------------------
# Modelos base
# ---------------------------------------------------------------------------


class JomModel(BaseModel):
    """Modelo base: estricto con campos desconocidos y valida al asignar."""

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        str_strip_whitespace=True,
    )


class Entity(JomModel):
    """Entidad persistible con identidad y marcas de tiempo."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    created_at: AwareDatetime = Field(default_factory=utcnow)
    updated_at: AwareDatetime = Field(default_factory=utcnow)


class UserOwned(Entity):
    """Entidad que pertenece a un usuario concreto."""

    user_id: uuid.UUID


class Money(JomModel):
    """Monto monetario exacto con su moneda."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    amount: Decimal
    currency: CurrencyCode = "USD"

    def __add__(self, other: "Money") -> "Money":
        if other.currency != self.currency:
            raise ValueError(
                f"No se pueden sumar monedas distintas: {self.currency} y {other.currency}"
            )
        return Money(amount=self.amount + other.amount, currency=self.currency)


class TimeRange(JomModel):
    """Intervalo de tiempo absoluto ``[start, end)``.

    Validación, duración y solapamiento se calculan en tiempo real (UTC): Python
    compara y resta en hora de pared dos ``datetime`` con el mismo ``ZoneInfo``, lo que
    falla en los cambios de horario (p. ej. 01:30 EDT → 01:15 EST son 45 min reales).
    """

    start: AwareDatetime
    end: AwareDatetime

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.end_utc <= self.start_utc:
            raise ValueError("TimeRange: 'end' debe ser posterior a 'start'")
        return self

    @property
    def start_utc(self) -> datetime:
        return self.start.astimezone(UTC)

    @property
    def end_utc(self) -> datetime:
        return self.end.astimezone(UTC)

    @property
    def duration(self) -> timedelta:
        return self.end_utc - self.start_utc

    def overlaps(self, other: "TimeRange") -> bool:
        """True si los intervalos se solapan (tocarse en el borde no cuenta)."""
        return self.start_utc < other.end_utc and other.start_utc < self.end_utc


class TimeOfDayWindow(JomModel):
    """Ventana horaria diaria en hora local del usuario.

    Puede cruzar la medianoche (p. ej. 22:30 → 06:30).
    """

    start: time
    end: time

    @model_validator(mode="after")
    def _check_not_empty(self) -> Self:
        if self.start == self.end:
            raise ValueError("TimeOfDayWindow: 'start' y 'end' no pueden ser iguales")
        return self

    @property
    def crosses_midnight(self) -> bool:
        return self.end < self.start

    def contains(self, moment: time) -> bool:
        if self.crosses_midnight:
            return moment >= self.start or moment < self.end
        return self.start <= moment < self.end
