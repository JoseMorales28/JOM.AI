# Diseño — Paso 3 · Motor 2: Sueño y desconexión

Estado: **aprobado por el usuario (2026-12-01)** · Rama: `fase1/paso3-sueno-desconexion`

## 1. Intención

Medir cómo durmió el usuario a partir de la telemetría del teléfono (primera y última interacción del día)
en su zona horaria registrada, y, ante un déficit, endurecer automáticamente la desconexión digital para
proteger la noche siguiente. Las señales alimentan al Orquestador (Paso 7), que puede activar el
`low_energy_mode` del Motor 1.

## 2. Objetivos, no-objetivos y anti-objetivos

**Objetivos**
- `SleepAssessment` por noche: horas, déficit, déficit acumulado 7 días, alineación circadiana, pantalla
  tardía, puntuación y calidad.
- Señales `SLEEP_DEFICIT`, `LOW_ENERGY`, `HIGH_SCREEN_TIME`.
- Reglas `AppBlockRule` automáticas (`AUTO_ADJUSTED`) que caducan solas:
  **A** bloqueo nocturno (siempre ante déficit) y **B** pausa diurna de redes sociales (interruptor del
  usuario, apagado por defecto).

**No-objetivos**
- Detectar despertares nocturnos o sueño sin teléfono (la telemetría no lo permite).
- Jet lag / cambio de zona del dispositivo: todo se convierte a la zona registrada.
- Ejecutar el bloqueo en el sistema operativo (Fase 2: Screen Time / UsageStats).

**Anti-objetivos**
- Modificar o desactivar reglas creadas por el usuario.
- Reglas automáticas sin caducidad.
- Resultados no deterministas (mismas entradas → mismas salidas, ids incluidos).

## 3. Restricciones

- Funciones puras `(ctx: DailyContext, ...) -> EngineResult[T]`, `engine=EngineName.WELLBEING`.
- Zona horaria = `ctx.user.regional.timezone`. Sin datetimes sin zona.
- El bloqueo afecta solo al usuario: se aplica sin aprobación (el plan del proyecto pide «ejecución
  automática»), pero siempre con `valid_until`.

## 4. Enfoques considerados (bloqueo ante déficit)

| Enfoque | Qué hace | Compromiso | Decisión |
|---|---|---|---|
| A — Solo antes de dormir | Bloquea apps que distraen desde 30/60 min antes de dormir hasta despertar, esa noche. | Poco invasivo, ataca la causa. | **Siempre activo** |
| B — A + pausa diurna de redes | Con déficit severo, bloquea redes sociales durante el día. | Protege la energía, puede molestar. | **Interruptor del usuario** |

## 5. Cambio de modelo aprobado (`core/models/user.py`)

```python
class DisconnectPreferences(JomModel):
    daytime_social_block_on_severe_deficit: bool = False

class User(Entity):
    ...
    disconnect: DisconnectPreferences = Field(default_factory=DisconnectPreferences)
```

Exportado desde `jomai.core.models`. Ningún otro modelo cambia.

## 6. Diseño del motor (`src/jomai/engines/wellbeing/`)

### 6.1 `assess_sleep(ctx, activity: list[DailyDeviceActivity]) -> EngineResult[list[SleepAssessment]]`

- Se ordena la actividad por `activity_date`. Noche del día D = `last_interaction_at(D)` →
  `first_interaction_at(D+1)`, convertidos a la zona del usuario. Si falta D+1 en medio de la serie, la
  noche se omite con warning; el último día (sin D+1 aún) se omite sin warning. Si la duración no es
  positiva, se omite con warning.
- `estimated_sleep_hours` = duración; `target_sleep_hours` = `sleep.target_sleep_hours`;
  `sleep_debt_hours` = objetivo − real.
- `rolling_debt_7d_hours` = suma de deudas de las noches en `[D−6, D]`, mínimo 0.
- `circadian_alignment` = `max(0, 1 − desfase_h / 4)`, donde desfase = distancia circular (en 24 h) entre
  el punto medio del sueño real y el del horario objetivo (`target_bedtime` → `target_wake_time`).
- `late_screen_minutes` = minutos de `last_interaction_at(D)` posteriores a `target_bedtime` de la noche D
  (0 si se acostó antes).
- `performance_score = 0.60·min(real/objetivo, 1) + 0.25·alineación + 0.15·(1 − min(pantalla_tardía/120, 1))`,
  redondeado a 4 decimales.
- `quality` por deuda de la noche: ≤ 0.5 h `OPTIMAL`; ≤ 1.5 h `ADEQUATE`; ≤ 3 h `DEFICIT`; > 3 h
  `SEVERE_DEFICIT`. Además, deuda acumulada ≥ 10 h ⇒ `SEVERE_DEFICIT`.
- Señales (solo de la noche más reciente):
  - `SLEEP_DEFICIT` si calidad es `DEFICIT`/`SEVERE_DEFICIT`: severidad `min(deuda/4, 1)` (con
    deuda acumulada ≥ 10 h, 1.0).
  - `LOW_ENERGY` en esos mismos casos: severidad `1 − performance_score`, payload
    `suggested_energy_level` = 2 (déficit) o 1 (severo).
  - `HIGH_SCREEN_TIME` si el día D tuvo > 360 min de pantalla o > 180 min en apps que distraen
    (`AppCategory.is_distracting`): severidad `min(pantalla/720, 1)`.
- Las señales usan `emitted_at = ctx.now` e ids deterministas (uuid5).

### 6.2 `adjust_app_blocks(ctx, assessment, existing_rules) -> EngineResult[list[AppBlockRule]]`

- Calidad `OPTIMAL`/`ADEQUATE` → lista vacía (las reglas automáticas previas caducan solas).
- `DEFICIT`/`SEVERE_DEFICIT`:
  - Las reglas previas `origin=AUTO_ADJUSTED` y `active=True` se devuelven con `active=False`
    (reemplazadas). Las del usuario nunca se tocan ni se devuelven.
  - **A — «Desconexión nocturna automática»**: ventana `target_bedtime − N` → `target_wake_time`
    (N = 30 min déficit, 60 min severo); `days_of_week=[ctx.today.weekday()]`; bloquea
    `SOCIAL, ENTERTAINMENT, GAMES, NEWS`; `valid_until` = `target_wake_time` de `ctx.today + 1`.
  - **B — «Pausa de redes sociales»** (solo severo y si
    `user.disconnect.daytime_social_block_on_severe_deficit`): ventana `target_wake_time` →
    `target_bedtime − 60 min`; bloquea `SOCIAL`; `days_of_week=[ctx.today.weekday()]`;
    `valid_until` = `target_bedtime − 60 min` de `ctx.today`.
  - Reglas nuevas con `origin=AUTO_ADJUSTED`, `reason` explicativo en español e id determinista.
- Orden: primero las desactivadas, luego las nuevas (A, B).

### 6.3 Utilidad compartida

`_stable_id` y `_signal` del Motor 1 pasan a `src/jomai/engines/_common.py` (con `source` como
parámetro) y ambos motores la usan. Sin cambio de comportamiento del Motor 1.

## 7. Pruebas y demo

- `tests/engines/test_sleep.py`, `tests/engines/test_app_blocks.py`, con `tests/mocks/factories.py`
  (noche del 30/11: 01:30 → 06:45 = 5.25 h, deuda 2.75 h, `DEFICIT`).
- `scripts/demo_motor2_sueno.py`.
- README/CLAUDE.md: Paso 2 → ✅ Aprobado, Paso 3 → 🔍 En revisión (PR).

## 8. Decisiones tomadas por Claude (revisables)

- Pesos 0.60/0.25/0.15, umbrales de calidad, 4 h de desfase para alineación 0, 120 min de pantalla tardía.
- El cronotipo no se usa: el horario objetivo declarado ya expresa el ideal del usuario.
- Umbrales de `HIGH_SCREEN_TIME` (6 h total / 3 h distracción) y nivel de energía sugerido.
- La pausa diurna B bloquea solo `SOCIAL` (lo que pidió el usuario: «redes sociales»).
