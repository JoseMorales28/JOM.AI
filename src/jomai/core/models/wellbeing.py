"""Motor 2 — Bienestar digital, sueño y desconexión."""

from datetime import UTC, date
from enum import StrEnum
from typing import Self

from pydantic import AwareDatetime, Field, model_validator

from .base import JomModel, Score, TimeOfDayWindow, UserOwned, Weekday


class DevicePlatform(StrEnum):
    ANDROID = "android"
    IOS = "ios"
    WINDOWS = "windows"
    MACOS = "macos"
    LINUX = "linux"
    WEB = "web"


class AppCategory(StrEnum):
    SOCIAL = "social"
    ENTERTAINMENT = "entertainment"
    GAMES = "games"
    NEWS = "news"
    COMMUNICATION = "communication"
    PRODUCTIVITY = "productivity"
    FINANCE = "finance"
    HEALTH = "health"
    UTILITIES = "utilities"
    OTHER = "other"

    @property
    def is_distracting(self) -> bool:
        return self in {
            AppCategory.SOCIAL,
            AppCategory.ENTERTAINMENT,
            AppCategory.GAMES,
            AppCategory.NEWS,
        }


class AppUsage(JomModel):
    app_id: str = Field(description="Bundle id / package name, p. ej. com.instagram.android")
    app_name: str
    category: AppCategory = AppCategory.OTHER
    minutes: float = Field(ge=0)


class DailyDeviceActivity(UserOwned):
    """Telemetría de un día de uso del dispositivo.

    Convención: ``activity_date`` es el día local del usuario. El Motor 2
    estima la noche emparejando ``last_interaction_at`` del día D con
    ``first_interaction_at`` del día D+1.

    El orden se valida en tiempo real (UTC): Python compara en hora de pared dos
    ``datetime`` con el mismo ``ZoneInfo`` e ignora ``fold``, lo que falla en la hora
    repetida del cambio de horario (p. ej. 01:30 EDT → 01:15 EST son 45 min reales).
    """

    activity_date: date
    platform: DevicePlatform = DevicePlatform.ANDROID
    first_interaction_at: AwareDatetime
    last_interaction_at: AwareDatetime
    screen_time_minutes: float = Field(ge=0, le=24 * 60)
    pickups: int | None = Field(default=None, ge=0)
    app_usage: list[AppUsage] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.last_interaction_at.astimezone(UTC) < self.first_interaction_at.astimezone(UTC):
            raise ValueError("last_interaction_at no puede ser anterior a first_interaction_at")
        return self


class SleepQuality(StrEnum):
    OPTIMAL = "optimal"
    ADEQUATE = "adequate"
    DEFICIT = "deficit"
    SEVERE_DEFICIT = "severe_deficit"


class SleepAssessment(UserOwned):
    """Resultado del Motor 2 para una noche concreta."""

    night_of: date = Field(description="Fecha local en que el usuario se acostó.")
    estimated_sleep_start: AwareDatetime
    estimated_wake_time: AwareDatetime
    estimated_sleep_hours: float = Field(ge=0, le=24)
    target_sleep_hours: float = Field(ge=0, le=24)
    sleep_debt_hours: float = Field(description="Objetivo - real (positivo = déficit).")
    rolling_debt_7d_hours: float = 0.0
    circadian_alignment: Score = Field(
        description="Qué tan cerca estuvo del horario ideal para su zona/cronotipo."
    )
    late_screen_minutes: float = Field(
        default=0, ge=0, description="Minutos de pantalla dentro de la ventana de sueño."
    )
    performance_score: Score
    quality: SleepQuality


class RuleOrigin(StrEnum):
    USER = "user"  # creada manualmente
    AUTO_ADJUSTED = "auto_adjusted"  # ajustada por el Motor 2 / Orquestador


class AppBlockRule(UserOwned):
    """Regla de desconexión digital programada."""

    name: str = Field(min_length=1, max_length=120)
    window: TimeOfDayWindow
    days_of_week: list[Weekday] = Field(default_factory=lambda: list(range(7)))
    blocked_categories: list[AppCategory] = Field(default_factory=list)
    blocked_app_ids: list[str] = Field(default_factory=list)
    allowed_app_ids: list[str] = Field(
        default_factory=list, description="Lista blanca (teléfono, alarmas, salud...)."
    )
    active: bool = True
    origin: RuleOrigin = RuleOrigin.USER
    reason: str | None = None
    valid_until: AwareDatetime | None = Field(
        default=None, description="Las reglas automáticas caducan solas."
    )
