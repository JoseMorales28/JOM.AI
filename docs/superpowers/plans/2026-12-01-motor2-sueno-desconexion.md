# Motor 2 — Sueño y desconexión · Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Evaluar el sueño desde la telemetría del dispositivo y ajustar automáticamente el bloqueo de apps ante déficit (A siempre, B con interruptor).

**Architecture:** Dos módulos en `src/jomai/engines/wellbeing/` (`sleep.py`, `app_blocks.py`); utilidades de señales/ids compartidas en `src/jomai/engines/_common.py`; un modelo nuevo `DisconnectPreferences` en `user.py`.

**Tech Stack:** Python 3.11+, Pydantic v2, pytest.

**Spec:** `docs/superpowers/specs/2026-12-01-motor2-sueno-desconexion-design.md`

## Global Constraints

- Funciones públicas `(ctx: DailyContext, ...) -> EngineResult[T]` con `engine=EngineName.WELLBEING`, `user_id=ctx.user.id`.
- Puras y deterministas: señales con `emitted_at=ctx.now` e ids uuid5; reglas con ids uuid5.
- Zona horaria = `ZoneInfo(ctx.user.regional.timezone)`. Textos en español.
- `pytest -q` verde y `ruff check` limpio en archivos nuevos antes de cada commit. Pie de commit con `Co-Authored-By` y `Claude-Session` del proyecto.

## Review Focus

1. Serie con un día faltante en medio → esa noche se omite con warning, el resto se evalúa. Test en Task 2.
2. Usuario que se acuesta antes de su hora objetivo → `late_screen_minutes == 0`. Test en Task 2.
3. Timestamps de telemetría en UTC → mismos resultados que en hora local. Test en Task 2.
4. Reglas del usuario presentes junto a automáticas → las del usuario nunca se devuelven ni cambian. Test en Task 3.
5. Interruptor B activo pero déficit no severo → no hay pausa diurna. Test en Task 3.

---

### Task 1: Modelo `DisconnectPreferences` y utilidades compartidas

**Files:** Modify `src/jomai/core/models/user.py`, `src/jomai/core/models/__init__.py`, `src/jomai/engines/daily_life/scheduling.py`; Create `src/jomai/engines/_common.py`; Test `tests/core/test_models.py`.

**Interfaces — Produces:**
- `DisconnectPreferences(daytime_social_block_on_severe_deficit: bool = False)`; `User.disconnect`.
- `_common.stable_id(*parts: object) -> uuid.UUID` y `_common.make_signal(ctx, source: EngineName, kind: SignalType, severity: float, ids: list[uuid.UUID], payload: dict[str, Any]) -> Signal` (id = `stable_id(kind, *ids, ctx.now.isoformat())`, `emitted_at=ctx.now`).

- [ ] Test `test_disconnect_preferences_default_off`: `make_user().disconnect.daytime_social_block_on_severe_deficit is False`; un `User` con `disconnect={"daytime_social_block_on_severe_deficit": True}` hace round-trip JSON.
- [ ] Ver fallar → implementar modelo → `scheduling.py` usa `_common` (mismo `ID_NAMESPACE`, sin cambio de comportamiento) → `pytest -q` verde (53 + 1) → commit.

### Task 2: Evaluación del sueño

**Files:** Create `src/jomai/engines/wellbeing/sleep.py`; Modify `src/jomai/engines/wellbeing/__init__.py`; Test `tests/engines/test_sleep.py`.

**Interfaces — Produces:** `assess_sleep(ctx: DailyContext, activity: list[DailyDeviceActivity]) -> EngineResult[list[SleepAssessment]]`.
Fixture local: `ctx` = `DailyContext(user, today=date(2026,12,1), now=f.local(2026,12,1,8))`.

- [ ] Tests con `f.make_device_activity(user)`:
  - `test_factory_night`: 1 evaluación, `night_of=2026-11-30`, inicio `f.local(2026,12,1,1,30)`, fin `f.local(2026,12,1,6,45)`, horas 5.25, deuda 2.75, acumulado 2.75, alineación ≈ 0.71875, pantalla tardía 150, score 0.5734, `DEFICIT`; 0 warnings.
  - `test_factory_signals`: `SLEEP_DEFICIT` 0.6875; `LOW_ENERGY` ≈ 0.4266 con `payload["suggested_energy_level"] == 2`; `HIGH_SCREEN_TIME` ≈ 0.5694.
  - `test_quality_thresholds`: deudas 0.5 / 1.5 / 3.0 / 3.5 → OPTIMAL / ADEQUATE / DEFICIT / SEVERE_DEFICIT (series sintéticas de 2 días).
  - `test_rolling_debt_escalates_to_severe`: 5 noches de 6 h (deuda 2 h c/u, acumulado 10) → última noche `SEVERE_DEFICIT`, `SLEEP_DEFICIT` severidad 1.0, `suggested_energy_level == 1`.
  - `test_surplus_offsets_debt_not_below_zero`: noches de 9 h → acumulado 0.
  - `test_missing_day_skipped_with_warning` (Focus 1), `test_early_bedtime_no_late_screen` (Focus 2), `test_utc_timestamps_equivalent` (Focus 3).
  - `test_no_signals_when_rested`: noche de 8 h a su hora → sin señales de sueño/energía.
  - `test_deterministic`: dos ejecuciones → señales iguales.
- [ ] Ver fallar → implementar spec §6.1 → `pytest -q` verde → commit.

### Task 3: Ajuste automático del bloqueo de apps

**Files:** Create `src/jomai/engines/wellbeing/app_blocks.py`; Modify `src/jomai/engines/wellbeing/__init__.py`; Test `tests/engines/test_app_blocks.py`.

**Interfaces — Consumes:** `assess_sleep` (Task 2). **Produces:** `adjust_app_blocks(ctx: DailyContext, assessment: SleepAssessment, existing_rules: list[AppBlockRule]) -> EngineResult[list[AppBlockRule]]`; constantes `NIGHT_RULE_NAME = "Desconexión nocturna automática"`, `DAY_RULE_NAME = "Pausa de redes sociales"`.

- [ ] Tests (assessment de la fábrica o `model_copy(update={"quality": ...})`):
  - `test_deficit_creates_night_rule`: 1 regla, ventana 22:30→07:00, `days_of_week == [1]`, categorías `{SOCIAL, ENTERTAINMENT, GAMES, NEWS}`, `origin == AUTO_ADJUSTED`, `valid_until == f.local(2026,12,2,7)`.
  - `test_severe_extends_wind_down`: ventana 22:00→07:00; sin regla diurna (interruptor apagado).
  - `test_severe_with_toggle_adds_day_rule`: 2 reglas; la diurna 07:00→22:00, solo `SOCIAL`, `valid_until == f.local(2026,12,1,22)`.
  - `test_toggle_ignored_when_not_severe` (Focus 5).
  - `test_rested_returns_nothing`: OPTIMAL/ADEQUATE → `[]`.
  - `test_previous_auto_rules_deactivated_user_rules_untouched` (Focus 4).
  - `test_rule_ids_deterministic`.
- [ ] Ver fallar → implementar spec §6.2 → `pytest -q` verde → commit.

### Task 4: Demo y documentación

**Files:** Create `scripts/demo_motor2_sueno.py`; Modify `README.md`, `CLAUDE.md` (Paso 2 ✅ Aprobado, Paso 3 🔍 En revisión (PR); demo en README).

- [ ] Demo (mismo patrón que `demo_motor1_vida_diaria.py`): evaluación por noche, señales, reglas con interruptor B apagado y encendido sobre la misma noche marcada como severa.
- [ ] `python scripts/demo_motor2_sueno.py` sale con 0; `pytest -q` verde → commit.
