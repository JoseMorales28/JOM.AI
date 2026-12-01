# Motor 1 — Vida diaria · Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implementar el Motor 1 (priorización de tareas, plan del día sin solapes y lista de compras consolidada) como funciones puras que devuelven `EngineResult[T]`.

**Architecture:** Tres módulos en `src/jomai/engines/daily_life/` (`prioritization.py`, `scheduling.py`, `shopping.py`) que consumen los modelos de `jomai.core.models`; `plan_day` reutiliza `prioritize_tasks`. Cuatro modelos nuevos (solo añadidos) en `core/models/daily_life.py`.

**Tech Stack:** Python 3.11+, Pydantic v2, pytest. Sin dependencias nuevas.

**Spec:** `docs/superpowers/specs/2026-12-01-motor1-vida-diaria-design.md`

## Global Constraints

- Funciones públicas: `(ctx: DailyContext, ...) -> EngineResult[T]` con `engine=EngineName.DAILY_LIFE` y `user_id=ctx.user.id`.
- Puras: nunca mutar las entradas; devolver copias (`model_copy(update=...)`).
- Hora local = `ZoneInfo(ctx.user.regional.timezone)`; nada de datetimes sin zona.
- Deterministas: mismas entradas → misma salida (desempates explícitos).
- Propuestas de mover eventos nacen en `ApprovalStatus.PENDING`.
- Textos (warnings, motivos, payloads) en español.
- `pytest` completo en verde antes de cada commit. Pie de commit:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` + `Claude-Session: https://claude.ai/code/session_01DQXFbtbLnmmMvK9jnDVQGL`.

## Review Focus

1. `ctx.now` posterior a la hora de dormir (día terminado) → plan sin tareas colocadas, todas en `unscheduled`, sin excepción. Test en Task 4.
2. Hora de dormir que cruza medianoche (p. ej. 01:00) → la ventana termina al día siguiente y las tareas pueden ir después de las 00:00. Test en Task 3.
3. `due_at` expresado en otra zona (UTC) → se compara correctamente con la hora local. Test en Task 2.
4. Tarea más larga que cualquier hueco libre → `unscheduled` con motivo, nunca bloques solapados. Test en Task 4.
5. Mismo ingrediente en gramos y en tazas → dos líneas separadas, no una suma errónea. Test en Task 5.

---

### Task 1: Modelos nuevos del plan del día

**Files:**
- Modify: `src/jomai/core/models/daily_life.py` (añadir al final, sección «Plan del día»)
- Modify: `src/jomai/core/models/__init__.py` (exportar los nuevos)
- Test: `tests/core/test_models.py`

**Interfaces:**
- Produces: `BlockKind(StrEnum: TASK="task", EVENT="event")`, `ScheduledBlock`, `RescheduleProposal`, `UnscheduledTask`, `DayPlan` con los campos exactos de la sección 5 del spec.

- [ ] **Step 1: Test que falla** — `test_day_plan_models`: construye un `DayPlan` con un `ScheduledBlock(kind=BlockKind.TASK, ...)`, una `RescheduleProposal` y un `UnscheduledTask`; asserts: `proposal.status == ApprovalStatus.PENDING`, `block.is_proposed is False`, y `DayPlan.model_validate_json(plan.model_dump_json()) == plan`.
- [ ] **Step 2:** `pytest tests/core/test_models.py::test_day_plan_models -v` → FAIL (ImportError).
- [ ] **Step 3:** Añadir los modelos (importar `ApprovalStatus` desde `.base`) y exportarlos.
- [ ] **Step 4:** `pytest -q` → todo PASS.
- [ ] **Step 5:** Commit `Motor 1: modelos DayPlan, ScheduledBlock, RescheduleProposal`.

### Task 2: Priorización ponderada

**Files:**
- Create: `src/jomai/engines/daily_life/prioritization.py`
- Modify: `src/jomai/engines/daily_life/__init__.py` (exportar)
- Create: `tests/engines/__init__.py`, `tests/engines/conftest.py`, `tests/engines/test_prioritization.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class PriorityWeights: urgency=0.35, impact=0.30, deadline=0.25, energy=0.10`
  - `def prioritize_tasks(ctx: DailyContext, tasks: list[Task], weights: PriorityWeights = PriorityWeights()) -> EngineResult[list[Task]]`
  - `LOW_ENERGY_REASON = "Modo baja energía: se pospone una tarea no esencial."`
- `conftest.py` fixtures: `user` (`f.make_user()`), `ctx` = `DailyContext(user=user, today=date(2026,12,2), now=f.local(2026,12,2,7), energy_level=3)`.

- [ ] **Step 1: Tests que fallan** (`tests/engines/test_prioritization.py`, con `f.make_tasks(user)`):
  - `test_scores_and_order`: scores = `{"Entregar informe trimestral": 0.975, "Pagar condominio": 0.6205, "Leer capítulo de libro": 0.175, "Organizar armario": 0.1625}`; orden de `result.data` igual a ese orden.
  - `test_deadline_term_bounds`: tarea con `due_at` vencida → término 1; a 200 h → término 0 (compara scores de dos tareas idénticas salvo `due_at`).
  - `test_due_at_in_utc_is_equivalent`: la misma tarea con `due_at` en UTC equivalente a 17:00 Caracas da el mismo score.
  - `test_low_energy_mode_defers_non_essential`: con `ctx.model_copy(update={"low_energy_mode": True})` solo el informe queda `PENDING`; el resto `DEFERRED` con `deferred_reason == LOW_ENERGY_REASON` y `priority_score` no nulo.
  - `test_ignores_done_and_cancelled`: una tarea `DONE` no aparece y hay 1 warning.
  - `test_inputs_not_mutated`: tras ejecutar, las tareas originales siguen con `priority_score is None`.
  - `test_result_envelope`: `engine == EngineName.DAILY_LIFE`, `user_id == user.id`.
- [ ] **Step 2:** `pytest tests/engines/test_prioritization.py -v` → FAIL (ImportError).
- [ ] **Step 3:** Implementar según spec 6.1 (fórmula, rampa 24 h→168 h, redondeo a 4 decimales, orden score desc → `due_at` asc con `None` al final → título).
- [ ] **Step 4:** `pytest -q` → PASS.
- [ ] **Step 5:** Commit `Motor 1: priorización ponderada de tareas`.

### Task 3: Plan del día — ventana y conflictos de eventos

**Files:**
- Create: `src/jomai/engines/daily_life/scheduling.py`
- Modify: `tests/mocks/factories.py` (añadir `make_conflicting_event(user) -> CalendarEvent`: «Reunión de equipo», `EventType.WORK`, 2026-12-02 10:30–11:30, flexible, sin buffer)
- Create: `tests/engines/test_scheduling.py`

**Interfaces:**
- Consumes: `prioritize_tasks` (Task 2), modelos de Task 1.
- Produces: `def plan_day(ctx: DailyContext, tasks: list[Task], events: list[CalendarEvent]) -> EngineResult[DayPlan]` (en este task, con `tasks=[]` ya debe funcionar; la colocación de tareas llega en Task 4). Helper interno `day_window(ctx) -> TimeRange`.

- [ ] **Step 1: Tests que fallan:**
  - `test_day_window_default`: 07:00–23:00 del 2026-12-02 Caracas (con `now` 07:00).
  - `test_day_window_starts_at_now_rounded`: `now` 08:02 → inicio 08:05.
  - `test_day_window_crosses_midnight`: `target_bedtime=time(1,0)` → fin 2026-12-03 01:00.
  - `test_flexible_event_moved_after_critical`: eventos `make_events + [make_conflicting_event]` → 1 propuesta para la reunión: original 10:30–11:30, propuesta 11:15–12:15, `status=PENDING`; bloque de la reunión con `is_proposed=True`; señal `SCHEDULE_CONFLICT` severidad 0.4 con `payload["proposal_id"]`.
  - `test_critical_never_moved`: la cita del dentista mantiene 10:00–11:00 y nunca aparece en `proposals`.
  - `test_two_critical_conflict_signal_only`: dos críticos solapados → 0 propuestas, señal `SCHEDULE_CONFLICT` severidad 1.0 con ambos ids en `related_entity_ids`.
  - `test_events_outside_day_ignored`: evento del 2026-12-05 no aparece en `blocks`.
- [ ] **Step 2:** `pytest tests/engines/test_scheduling.py -v` → FAIL.
- [ ] **Step 3:** Implementar pasos 2–5 del spec 6.2 (ventana, ocupación con buffers, resolución de solapes, huecos libres). Para el hueco de un evento movido, la ocupación requerida es duración + 2·buffer y el bloque se coloca tras el buffer inicial.
- [ ] **Step 4:** `pytest -q` → PASS (incluye `test_mock_dataset_builds` sin cambios).
- [ ] **Step 5:** Commit `Motor 1: ventana del día y resolución de conflictos de agenda`.

### Task 4: Plan del día — colocación de tareas y riesgo de vencimiento

**Files:**
- Modify: `src/jomai/engines/daily_life/scheduling.py`
- Modify: `src/jomai/engines/daily_life/__init__.py` (exportar `plan_day`)
- Modify: `tests/engines/test_scheduling.py`

**Interfaces:**
- Consumes: `plan_day` de Task 3.
- Produces: `plan_day` completo (firma sin cambios).

- [ ] **Step 1: Tests que fallan** (escenario: `make_tasks`, `make_events + [make_conflicting_event]`, ctx del conftest):
  - `test_full_day_plan`: bloques de tarea esperados — condominio 07:00–07:10, libro 07:10–07:55, armario 07:55–08:55, informe 12:15–14:15.
  - `test_no_overlaps_property`: para todos los planes de este archivo, ningún par de `blocks` se solapa y están ordenados por inicio (helper `assert_no_overlaps(plan)`).
  - `test_work_tasks_inside_work_window`: toda tarea `WORK` colocada cae dentro de 09:00–17:00 en día laboral; tareas no laborales fuera.
  - `test_high_energy_prefers_peak_hours`: sin eventos y con `user.peak_energy_hours=[11]`, el informe (energía 4) se coloca 11:00–13:00 (no a las 09:00).
  - `test_task_must_finish_before_due`: tarea de 120 min con `due_at` 08:00 → `unscheduled` con motivo «no cabe antes de la fecha límite» y señal `DEADLINE_RISK` severidad 1.0.
  - `test_task_longer_than_any_gap`: tarea de 20 h → `unscheduled` («no hay hueco suficiente»), sin solapes.
  - `test_day_already_over`: `now` 23:30 → `blocks` de tareas vacío, todas en `unscheduled`, sin excepción.
  - `test_deferred_due_soon_raises_risk`: `low_energy_mode=True` y condominio con `due_at` a 30 h → `DEADLINE_RISK` severidad 0.7 para él.
- [ ] **Step 2:** `pytest tests/engines/test_scheduling.py -v` → FAIL.
- [ ] **Step 3:** Implementar pasos 1, 6, 7 y 8 del spec 6.2. Candidatos de inicio dentro de cada hueco permitido: inicio del hueco y, para `energy_required ≥ 4`, también cada hora en punto de `peak_energy_hours` dentro del hueco; se elige primero el candidato en horas pico, si no, el más temprano.
- [ ] **Step 4:** `pytest -q` → PASS.
- [ ] **Step 5:** Commit `Motor 1: colocación de tareas en huecos libres y DEADLINE_RISK`.

### Task 5: Lista de compras consolidada

**Files:**
- Create: `src/jomai/engines/daily_life/shopping.py`
- Modify: `src/jomai/engines/daily_life/__init__.py` (exportar `build_shopping_list`)
- Create: `tests/engines/test_shopping.py`

**Interfaces:**
- Produces: `def build_shopping_list(ctx: DailyContext, menu: WeeklyMenu) -> EngineResult[ShoppingList]`

- [ ] **Step 1: Tests que fallan** (con `f.make_weekly_menu(user)`):
  - `test_consolidates_menu`: ítems `(nombre, cantidad, unidad)` = harina de maíz `600 g`, queso blanco `400 g`, carne de res `0.8 kg`, caraotas negras `500 g`, arroz `400 g`, plátano `2 unit`; `harina de maíz.source_recipes == ["Arepas con queso"]`; `generated_from_menu_id == menu.id`, `week_start == menu.week_start`.
  - `test_order_by_category_then_name`: el orden sigue `GroceryCategory` (produce, meat_fish, dairy_eggs, grains_bakery, pantry…) y luego nombre.
  - `test_volume_units_normalized`: 1 cup + 2 tbsp + 1 tsp de leche → `275 ml`; 600 ml + 0.5 l → `1.1 l`.
  - `test_mass_and_volume_not_mixed`: «azúcar» 100 g y 1 cup → dos ítems (`100 g`, `240 ml`).
  - `test_servings_scale`: receta de 4 porciones planificada con 2 → mitad de cantidades.
  - `test_quantity_formatting`: ninguna cantidad usa notación científica (`"E" not in str(item.quantity)`).
  - `test_empty_menu_warns`: menú sin comidas → `items == []` y 1 warning.
- [ ] **Step 2:** `pytest tests/engines/test_shopping.py -v` → FAIL.
- [ ] **Step 3:** Implementar spec 6.3 (factores Decimal, tabla de conversión a g/ml/unit/pinch, agrupación por `(nombre, dimensión)`, presentación kg/l, orden).
- [ ] **Step 4:** `pytest -q` → PASS.
- [ ] **Step 5:** Commit `Motor 1: lista de compras consolidada desde el menú semanal`.

### Task 6: Demo y documentación del paso

**Files:**
- Create: `scripts/demo_motor1_vida_diaria.py`
- Modify: `README.md` (tabla: Paso 2 → `🔍 En revisión (PR)`; sección corta «Demo» con `python scripts/demo_motor1_vida_diaria.py`)
- Modify: `CLAUDE.md` (misma tabla)
- Modify: `docs/ARQUITECTURA.md` (fila del Motor 1: salida `DayPlan`)

- [ ] **Step 1:** Script con `sys.path` a `src` y raíz para importar `tests.mocks.factories`; ctx del 2026-12-02 07:00; imprime en español: tareas priorizadas (score + `PriorityLevel`), plan del día en hora local (marcando propuestas), propuestas pendientes, señales, y la lista de compras agrupada por categoría.
- [ ] **Step 2:** `python scripts/demo_motor1_vida_diaria.py` → termina con código 0 y muestra la propuesta de la reunión a las 11:15.
- [ ] **Step 3:** `pytest -q` y `ruff check src tests scripts` → limpios.
- [ ] **Step 4:** Commit `Motor 1: demo y actualización de progreso`, push a `fase1/paso2-vida-diaria` y PR a `main` (el usuario lo pidió como forma de entrega en `CLAUDE.md`).
