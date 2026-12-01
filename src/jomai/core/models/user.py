"""Usuario, configuración regional y estado de energía."""

from datetime import time
from enum import StrEnum

from pydantic import AwareDatetime, Field

from .base import (
    CountryCode,
    CurrencyCode,
    Entity,
    JomModel,
    Level,
    TimeOfDayWindow,
    TimeZoneName,
    UserOwned,
    Weekday,
    utcnow,
)
from .finance import RateSource


class Chronotype(StrEnum):
    """Cronotipo: afecta la ventana de sueño ideal y las horas de mayor energía."""

    MORNING = "morning"  # alondra
    INTERMEDIATE = "intermediate"
    EVENING = "evening"  # búho


class RegionalSettings(JomModel):
    """Configuración regional usada para normalizar métricas (Motor 2) y
    formatear reportes (Motor 3)."""

    timezone: TimeZoneName = "America/Caracas"
    country_code: CountryCode = "VE"
    locale: str = "es-VE"
    currency: CurrencyCode = "USD"
    preferred_rate_source: RateSource = RateSource.BCV


class SleepPreferences(JomModel):
    """Objetivos de sueño declarados por el usuario."""

    target_bedtime: time = time(23, 0)
    target_wake_time: time = time(7, 0)
    target_sleep_hours: float = Field(default=8.0, ge=4.0, le=12.0)
    chronotype: Chronotype = Chronotype.INTERMEDIATE


class WorkSchedule(JomModel):
    """Horario laboral habitual: el agendador lo trata como restricción."""

    window: TimeOfDayWindow = TimeOfDayWindow(start=time(9, 0), end=time(17, 0))
    workdays: list[Weekday] = Field(default_factory=lambda: [0, 1, 2, 3, 4])


class DisconnectPreferences(JomModel):
    """Preferencias de desconexión digital (Motor 2)."""

    daytime_social_block_on_severe_deficit: bool = Field(
        default=False,
        description="Opción B: ante déficit severo de sueño, bloquear también las redes "
        "sociales durante el día.",
    )


class User(Entity):
    """Perfil del usuario: el contexto raíz que comparten todos los motores."""

    name: str = Field(min_length=1, max_length=120)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    regional: RegionalSettings = Field(default_factory=RegionalSettings)
    sleep: SleepPreferences = Field(default_factory=SleepPreferences)
    work: WorkSchedule = Field(default_factory=WorkSchedule)
    disconnect: DisconnectPreferences = Field(default_factory=DisconnectPreferences)
    peak_energy_hours: list[int] = Field(
        default_factory=lambda: [9, 10, 11],
        description="Horas locales (0-23) en que el usuario rinde mejor.",
    )


class EnergyCheckIn(UserOwned):
    """Registro puntual del nivel de energía (manual o inferido)."""

    level: Level
    recorded_at: AwareDatetime = Field(default_factory=utcnow)
    inferred: bool = Field(
        default=False,
        description="True si lo calculó el Orquestador (p. ej. a partir del sueño).",
    )
    note: str | None = None
