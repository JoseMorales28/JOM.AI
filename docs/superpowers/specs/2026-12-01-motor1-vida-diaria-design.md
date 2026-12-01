# Diseño — Paso 2 · Motor 1: Vida diaria

Estado: **aprobado por el usuario (2026-12-01)** · Rama: `fase1/paso2-vida-diaria`

## 1. Intención

El Motor 1 organiza la logística personal del usuario: decide **qué** hacer primero, **cuándo** hacerlo
dentro del día y **qué comprar** para el menú de la semana. Alimenta el Panel de Inicio («tareas de máxima
prioridad para la jornada») y la pestaña Agenda y Hogar, y emite señales para que el Orquestador
(Paso 7) pueda reaccionar (p. ej. ante un déficit de sueño activa `low_energy_mode` y el motor deja solo
lo esencial).

Fase 1 = solo algoritmos puros validados con datos simulados; sin API, sin base de datos, sin UI.

## 2. Objetivos, no-objetivos y anti-objetivos

**Objetivos**
- Priorización ponderada y explicable de tareas (urgencia, impacto, fecha límite, energía).
- Plan del día sin solapamientos: eventos + tareas colocadas en huecos libres (opción **B** aprobada).
- Lista de compras consolidada a partir del menú semanal.
- Señales `SCHEDULE_CONFLICT` y `DEADLINE_RISK` para el Orquestador.

**No-objetivos (este paso)**
- Recurrencias (`RecurrenceRule`) y recordatorios (`Reminder`): se ignoran en la planificación.
- Planificación de varios días; dividir una tarea en varios bloques.
- Inventario de despensa (no existe el modelo); conversión peso↔volumen (requiere densidades).
- Aprendizaje de pesos a partir del comportamiento del usuario (lo hará el Orquestador más adelante).

**Anti-objetivos (sería un fracaso aunque “funcione”)**
- Mover automáticamente un evento crítico, o aplicar un cambio de agenda sin aprobación.
- Resultados no deterministas (mismas entradas → mismo plan, siempre).
- Mutar los objetos de entrada (las funciones son puras: devuelven copias).
- Fechas sin zona horaria o sumar gramos con mililitros.

## 3. Restricciones

- Usar los modelos de `src/jomai/core/models/`; los únicos añadidos son los aprobados en la sección 5.
- Cada función pública recibe `DailyContext` + datos y devuelve `EngineResult[T]` con
  `engine=EngineName.DAILY_LIFE`.
- Hora local = `ctx.user.regional.timezone` (por defecto `America/Caracas`).
- Lo que afecta a terceros nace en `ApprovalStatus.PENDING` (propuestas de mover eventos).
- Python 3.11+, Pydantic v2, pytest; sin dependencias nuevas.

## 4. Enfoques considerados

| Enfoque | Qué hace | Compromiso | Decisión |
|---|---|---|---|
| A — Solo validar agenda | Detecta solapes entre eventos, propone mover flexibles, emite señales. | Sin cambios de modelo, pero no responde «¿qué hago y cuándo?». | Descartado |
| **B — Validar + repartir tareas en huecos** | Lo de A + coloca las tareas priorizadas en los huecos libres del día. | Requiere modelos nuevos (`DayPlan`…); más útil para el Panel de Inicio. | **Elegido por el usuario** |
| C — Optimizador (programación entera / CP-SAT) | Plan óptimo global. | Dependencia pesada, menos explicable; excesivo para un día. | Descartado |

Para B se usa un **algoritmo voraz determinista** (no un optimizador): suficiente para un día, explicable
y fácil de probar.

## 5. Cambios de modelo aprobados (`core/models/daily_life.py`)

Solo **añadidos**; ningún modelo existente cambia.

```python
class BlockKind(StrEnum):
    TASK = "task"
    EVENT = "event"

class ScheduledBlock(JomModel):
    kind: BlockKind
    ref_id: uuid.UUID          # id de la Task o del CalendarEvent
    title: str
    time_range: TimeRange
    is_proposed: bool = False  # True si el evento está en una hora propuesta (pendiente)

class RescheduleProposal(JomModel):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    event_id: uuid.UUID
    original: TimeRange
    proposed: TimeRange
    reason: str
    status: ApprovalStatus = ApprovalStatus.PENDING

class UnscheduledTask(JomModel):
    task_id: uuid.UUID
    title: str
    reason: str

class DayPlan(UserOwned):
    day: date
    blocks: list[ScheduledBlock]          # ordenados por inicio, sin solapes
    unscheduled: list[UnscheduledTask]
    proposals: list[RescheduleProposal]
```

Se exportan desde `jomai.core.models`.

## 6. Diseño del motor (`src/jomai/engines/daily_life/`)

Módulos: `prioritization.py`, `scheduling.py`, `shopping.py`, y `__init__.py` que exporta las tres
funciones públicas.

### 6.1 Priorización — `prioritize_tasks(ctx, tasks) -> EngineResult[list[Task]]`

- Solo considera tareas `PENDING` o `IN_PROGRESS`; las demás se omiten (warning con el conteo).
- Términos normalizados 0..1:
  - `urgencia = (urgency - 1) / 4`, `impacto = (impact - 1) / 4`
  - `cercanía`: sin `due_at` → 0; horas restantes (`due_at - ctx.now`) ≤ 24 (o vencida) → 1;
    ≥ 168 h (7 días) → 0; entre medias, lineal: `1 - (h - 24) / 144`.
  - `encaje_energía = 1 - |energy_required - ctx.energy_level| / 4`
- `score = 0.35·urgencia + 0.30·impacto + 0.25·cercanía + 0.10·encaje_energía`, redondeado a 4 decimales.
  Los pesos viven en un `dataclass(frozen=True) PriorityWeights` (configuración del motor, no esquema) y
  la función acepta `weights` opcional.
- Devuelve **copias** (`model_copy(update=...)`) con `priority_score` asignado, ordenadas por
  score desc → `due_at` asc (sin fecha al final) → título.
- `ctx.low_energy_mode=True`: las no esenciales pasan a `status=DEFERRED` con
  `deferred_reason="Modo baja energía: se pospone una tarea no esencial."` (conservan su score).
- Nivel legible: `PriorityLevel.from_score` (ya existe), no se guarda en el modelo.

### 6.2 Plan del día — `plan_day(ctx, tasks, events) -> EngineResult[DayPlan]`

1. **Prioriza** internamente con `prioritize_tasks` (sus warnings se propagan). Las tareas diferidas no se
   colocan.
2. **Ventana del día** (hora local, `ctx.today`): de `sleep.target_wake_time` a `sleep.target_bedtime`;
   si la hora de dormir es ≤ la de despertar, termina al día siguiente. Si `ctx.now` cae dentro del día,
   el inicio es `max(despertar, now)` redondeado hacia arriba al múltiplo de 5 minutos.
3. **Eventos del día**: los que intersectan la ventana. Ocupación de un evento = su `time_range`
   ampliado por `buffer_minutes` antes y después.
4. **Resolución de solapes** (eventos ordenados por inicio, luego título): para cada par que se solapa
   (con buffers):
   - Movible = `is_flexible and not is_critical`. Si solo uno es movible, se mueve ese; si ambos, el que
     empieza más tarde; si ninguno, no se toca nada y se emite `SCHEDULE_CONFLICT`
     (severidad 1.0 si ambos críticos, 0.8 si no).
   - Nueva hora: primer hueco libre (misma duración + buffers) que empiece en o después de su inicio
     original; si no hay, el primero del día; si tampoco, `SCHEDULE_CONFLICT` (0.8) sin propuesta.
   - Cada movimiento genera una `RescheduleProposal` (`PENDING`) y una señal `SCHEDULE_CONFLICT`
     con severidad 0.4 y el id de la propuesta en el payload.
   - El plan usa la hora propuesta (bloque con `is_proposed=True`) para ser coherente; si el usuario
     rechaza, se vuelve a ejecutar el motor.
5. **Huecos libres** = ventana del día − ocupación de eventos.
6. **Colocación de tareas** (por orden de prioridad, sin dividirlas, `estimated_minutes` contiguos):
   - Día laboral (`today.weekday() in work.workdays`): tareas `WORK` solo dentro de `work.window`; las
     demás solo fuera. Día no laboral: sin restricción.
   - Si la tarea vence dentro de la ventana, debe terminar antes de `due_at`.
   - `energy_required ≥ 4`: primero se busca un hueco cuyo inicio caiga en `peak_energy_hours`; si no,
     el más temprano. Resto: el más temprano en que quepa.
   - Si no cabe → `UnscheduledTask` con motivo («no hay hueco suficiente», «no cabe antes de la fecha
     límite»).
7. **`DEADLINE_RISK`**: por cada tarea sin colocar (incluidas las diferidas) cuya `due_at` esté vencida
   o a ≤ 48 h de `ctx.now`: severidad 1.0 si vencida o ≤ 24 h, 0.7 si ≤ 48 h.
8. Señales: `source=DAILY_LIFE`, `user_id`, `related_entity_ids` y `payload` descriptivo.

### 6.3 Lista de compras — `build_shopping_list(ctx, menu) -> EngineResult[ShoppingList]`

- Factor por comida = `planned.servings / recipe.servings` (Decimal).
- Normalización a unidad base por dimensión:
  masa `g` (kg×1000) · volumen `ml` (l×1000, cup=240, tbsp=15, tsp=5) · conteo `unit` · `pinch` aparte.
- Agrupa por (nombre normalizado, dimensión); suma cantidades; `source_recipes` = nombres únicos en
  orden de aparición; categoría de la primera aparición.
- Presentación: masa ≥ 1000 g → `kg`; volumen ≥ 1000 ml → `l`; cantidades sin ceros sobrantes ni
  notación científica.
- Orden: por el orden de `GroceryCategory`, luego nombre.
- `ShoppingList(user_id, week_start=menu.week_start, generated_from_menu_id=menu.id)`.
  Menú vacío → lista vacía + warning.

## 7. Pruebas y demo

- `tests/engines/test_prioritization.py`, `test_scheduling.py`, `test_shopping.py`: fórmula y orden,
  modo baja energía, sin solapes (propiedad verificada en todos los planes), críticos nunca se mueven,
  restricciones de horario laboral y fecha límite, señales, consolidación y unidades, inmutabilidad de
  entradas.
- Datos de `tests/mocks/factories.py`; se añade una función nueva con un evento flexible que choca con
  la cita del dentista para la demo (no se cambian las fábricas existentes).
- `scripts/demo_motor1_vida_diaria.py`: imprime tareas priorizadas, plan del día con propuestas y
  señales, y la lista de compras.
- Al terminar: tabla de progreso en `README.md` y `CLAUDE.md`.

## 8. Decisiones tomadas por Claude (revisables)

- Pesos 0.35/0.30/0.25/0.10 y la rampa de 24 h → 7 días para la fecha límite.
- Ventana del día = horario de sueño declarado; redondeo a 5 minutos.
- Ante dos flexibles en conflicto se mueve el que empieza más tarde.
- El plan usa la hora propuesta de los eventos movidos.
- Umbral de 48 h para `DEADLINE_RISK`.

## 9. Queda a criterio del implementador

- Estructura interna de helpers (cálculo de huecos, conversiones), mensajes exactos de warnings y
  payloads, siempre en español.
