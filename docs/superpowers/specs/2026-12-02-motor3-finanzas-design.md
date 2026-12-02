# Diseño — Paso 4 · Motor 3: Finanzas y reportes en la app

Estado: **borrador para revisión del usuario** · Rama: `fase1/paso4-finanzas`

Prototipo aprobado (desechable, datos simulados): <https://claude.ai/artifact/QSCKx1Nhow7VcjNcMfau4g>

## 1. Intención

Clasificar automáticamente los gastos del usuario (fijo, variable, recurrente o extraordinario, más su
categoría) y calcular tres reportes —**Ejecutivo**, **Detallado** y **Comparativo**— que se consultan en
una sección de la propia app (pantalla «Finanzas»), no como archivos PDF. El usuario cambió el plan
original: prefiere ver los reportes dentro de la app.

En la Fase 1 no se construye la pantalla: el motor entrega los datos de cada reporte **ya calculados**,
de modo que la futura pantalla solo tenga que mostrarlos tal como en el prototipo. Las alertas del mes
salen además como señales para el Orquestador (Paso 7).

## 2. Objetivos, no-objetivos y anti-objetivos

**Objetivos**
- `classify_transactions`: categoría + naturaleza + confianza para cada transacción, respetando siempre
  las correcciones manuales.
- Tres reportes con exactamente la información del prototipo (§6).
- Señales `BUDGET_OVERRUN` y `UNUSUAL_EXPENSE`.

**No-objetivos**
- Generar PDF u otros archivos (se elimina del plan).
- Construir la pantalla (Fase 2/3).
- Conversión entre monedas / tasas de cambio.
- Aprendizaje automático o aprender de las correcciones manuales (no hay datos para entrenar).
- Alertas de «cerca del presupuesto» (el prototipo solo muestra presupuestos superados).

**Anti-objetivos**
- Sobrescribir una transacción con `is_manual_override=True`.
- Lógica de negocio que la pantalla tenga que calcular (totales, cambios, agrupaciones, alertas).
- Resultados no deterministas (mismas entradas → mismas salidas, ids incluidos).
- Mezclar monedas en un total.

## 3. Restricciones

- Funciones puras `(ctx: DailyContext, ...) -> EngineResult[T]`, `engine=EngineName.FINANCE`
  (`docs/ARQUITECTURA.md`). Señales con `make_signal` / `stable_id` de `engines/_common.py`.
- Dinero siempre con `Money` (Decimal). Fechas con zona; el mes de una transacción es el de
  `occurred_at` en `ctx.user.regional.timezone` (`YYYY-MM`).
- Cambios de modelo solo los de §5 (aprobados junto con este documento).

## 4. Enfoques considerados (cómo se entregan los reportes)

| Enfoque | Qué devuelve el motor | Compromiso | Decisión |
|---|---|---|---|
| **A — Un modelo por reporte** | `ExecutiveReport`, `DetailedReport`, `ComparisonReport` con todo calculado | Más modelos; la pantalla solo muestra; todo probado en Fase 1 | **Elegido por el usuario** |
| B — Datos crudos | `MonthlySummary` + transacciones; la app calcula | Pocos modelos, pero la lógica queda en la interfaz sin pruebas | Descartado |
| C — Bloques genéricos | Lista de «widgets» (cifra, barra, tabla) | Flexible pero excesivo para 3 reportes fijos y difícil de probar | Descartado |

El clasificador usa un único enfoque razonable: **reglas + historial** (§6.1). Un modelo de ML no encaja
porque no hay datos de entrenamiento.

## 5. Cambios de modelo (`src/jomai/core/models/finance.py`)

Se eliminan: `GeneratedReport` y `ReportRequest.include_charts`. `ReportType.DETAILED_BY_CATEGORY` se
renombra a `ReportType.DETAILED = "detailed"` (ahora agrupa también por comercio o fecha). Sale el extra `reports = ["reportlab"]`
de `pyproject.toml`.

Se añaden (y se exportan desde `jomai.core.models`):

```python
class ReportGrouping(StrEnum):
    CATEGORY = "category"
    MERCHANT = "merchant"
    DATE = "date"


class ReportRequest(UserOwned):          # cambia
    report_type: ReportType
    period: YearMonth
    compare_with_months: int = Field(default=3, ge=1, le=24)   # solo COMPARATIVO
    currency: CurrencyCode = "USD"
    group_by: ReportGrouping = ReportGrouping.CATEGORY         # solo DETALLADO
    nature_filter: ExpenseNature | None = None                 # solo DETALLADO; None = todas


class ReportAlert(JomModel):
    kind: SignalType                     # BUDGET_OVERRUN o UNUSUAL_EXPENSE
    category: ExpenseCategory
    amount: Money                        # gastado en la categoría / monto de la transacción
    limit: Money | None = None           # solo BUDGET_OVERRUN
    transaction_id: uuid.UUID | None = None   # solo UNUSUAL_EXPENSE
    merchant: str | None = None
    description: str | None = None
    occurred_at: AwareDatetime | None = None
    severity: Score


class ExecutiveReport(JomModel):
    user_id: uuid.UUID
    period: YearMonth
    total_income: Money
    total_expenses: Money
    savings: Money                       # ingresos − gastos (puede ser negativo)
    savings_rate: float | None           # savings / ingresos; None si ingresos = 0
    income_change: float | None          # fracción vs. mes anterior (0.05 = +5 %); None sin datos
    expense_change: float | None
    by_nature: dict[ExpenseNature, Money]     # las 4 naturalezas, también en 0
    top_categories: list[CategoryTotal]       # 3 mayores, con budget_limit
    alerts: list[ReportAlert]


class TransactionGroup(JomModel):
    key: str                             # valor de ExpenseCategory, comercio o fecha ISO (YYYY-MM-DD)
    total: Money
    transaction_count: int = Field(ge=0)
    budget_limit: Money | None = None    # solo agrupando por categoría
    transactions: list[Transaction]


class DetailedReport(JomModel):
    user_id: uuid.UUID
    period: YearMonth
    group_by: ReportGrouping
    nature_filter: ExpenseNature | None
    total: Money
    transaction_count: int = Field(ge=0)
    groups: list[TransactionGroup]


class MonthPoint(JomModel):
    period: YearMonth
    total_expenses: Money
    by_nature: dict[ExpenseNature, Money]


class CategoryChange(JomModel):
    category: ExpenseCategory
    current: Money
    average_previous: Money
    change: Money                        # current − average_previous (con signo)


class ComparisonReport(JomModel):
    user_id: uuid.UUID
    period: YearMonth
    compared_months: list[YearMonth]     # meses anteriores con datos, en orden cronológico
    current_total: Money
    average_previous_total: Money | None
    total_change: float | None           # fracción; None si no hay meses con datos
    series: list[MonthPoint]             # compared_months + period, cronológico
    by_category: list[CategoryChange]    # ordenado por |change| desc
    biggest_change: CategoryChange | None
```

`MonthlySummary` y `CategoryTotal` se mantienen (cambia solo el docstring de `MonthlySummary`: «agregado
mensual que alimenta los reportes»). Las etiquetas en español (nombres de categorías, meses, frases como
«El mayor cambio está en…») las pone la pantalla; el motor entrega valores estructurados.

## 6. Diseño del motor (`src/jomai/engines/finance/`)

Módulos: `classifier.py` (§6.1), `reports.py` (§6.2–6.5) y `rules.py` (tablas de palabras clave y
umbrales).

### Reglas comunes

- **Moneda:** un reporte usa `request.currency`. Las transacciones en otra moneda se excluyen de todos
  los cálculos con un warning por moneda («Se ignoraron N transacciones en VES: no hay tasa de cambio»).
  Los `Budget` en otra moneda también se ignoran (warning).
- **Transferencias** (`direction=TRANSFER`) no cuentan como gasto ni ingreso.
- **Gasto del mes** = suma de transacciones `EXPENSE` del periodo. **Ingreso** = suma de `INCOME`.
- **Presupuesto:** el `Budget` cuya `month` es el periodo y cuya categoría coincide. Sin arrastre entre
  meses. Si hay dos para la misma categoría y mes, se usa el de mayor límite (warning).
- **Los gastos extraordinarios cuentan para el presupuesto de su categoría** (decisión del usuario al
  aprobar el prototipo: la reparación de la laptop sale como presupuesto superado y como inusual).
- Los reportes clasifican internamente todas las transacciones recibidas con `classify_transactions`
  (que usa el historial completo) y propagan sus warnings.
- Orden estable en empates: por el orden de declaración del enum (`ExpenseCategory`, `ExpenseNature`) y,
  dentro de transacciones, por (`occurred_at`, `description`, `id`).

### 6.1 `classify_transactions(ctx, transactions) -> EngineResult[list[Transaction]]`

Devuelve copias (`model_copy`) en el mismo orden de entrada. Las que tienen `is_manual_override=True` se
devuelven sin cambios. El resto:

- `INCOME` → `category=INCOME`, `nature=None`, confianza 1.0.
- `TRANSFER` → sin cambios.
- `EXPENSE` → categoría y naturaleza como sigue; `classification_confidence = min(conf_categoría,
  conf_naturaleza)`.

**Categoría** (`rules.py`): texto normalizado (minúsculas, sin acentos, espacios colapsados).
1. Comercio en el diccionario de comercios conocidos → esa categoría, confianza 0.9.
2. Palabra clave en descripción o comercio → categoría, confianza 0.7.
3. Si no → `OTHER`, confianza 0.3.

Si la transacción ya trae `category` (no manual) se recalcula igualmente. Las tablas deben cubrir al
menos todos los comercios y descripciones de los datos simulados (§7); el resto del contenido es del
constructor.

**Naturaleza**, con el historial = todas las transacciones `EXPENSE` recibidas **en la misma moneda** (de
cualquier mes, antes o después), para no comparar montos de monedas distintas. *Clave* de una transacción = comercio normalizado, o descripción normalizada si no hay comercio.

1. Categoría `SUBSCRIPTIONS` → `RECURRING` (0.9).
2. *Periódica* = la clave aparece en ≥ 3 meses distintos del historial.
   - Periódica y *estable* (todas sus transacciones dentro de ±5 % de su mediana):
     `FIXED` si la categoría está en `{HOUSING, UTILITIES, DEBT}`, si no `RECURRING` (0.9).
   - Periódica y no estable → `VARIABLE` (0.8).
3. No periódica y *atípica* → `EXTRAORDINARY` (0.7). Atípica = el monto es > 3 × la mediana de las demás
   transacciones de la misma categoría en el historial, exigiendo al menos 2 de ellas.
4. Si no → `VARIABLE` (0.6).

Con los datos simulados esto da: alquiler e internet `FIXED`; Netflix, Spotify, gimnasio y curso de inglés
`RECURRING`; laptop, pasaje aéreo y seguro del carro `EXTRAORDINARY`; el resto `VARIABLE`.

### 6.2 `build_report(ctx, request, transactions, budgets) -> EngineResult[ExecutiveReport | DetailedReport | ComparisonReport]`

Despacha según `request.report_type` a las tres funciones siguientes (también públicas, con la misma
firma). Si `request.user_id != ctx.user.id` lanza `ValueError` (error de programación, no warning).

### 6.3 Ejecutivo — `build_executive_report`

- Totales del periodo, `savings`, `savings_rate`.
- `income_change` / `expense_change` contra el **mes calendario anterior**; `None` si en ese mes el total
  correspondiente es 0 (sin datos). Un mes actual sin gastos frente a uno con gastos da −1.0.
- Un periodo sin transacciones no es error: totales en 0, `by_nature` en 0, listas vacías.
- `by_nature`: suma por naturaleza (las 4 claves siempre presentes).
- `top_categories`: las 3 categorías de gasto con más total, con `transaction_count` y `budget_limit`.
- `alerts` (orden: primero presupuestos superados por % de uso desc, luego inusuales por monto desc):
  - `BUDGET_OVERRUN` por cada categoría con gasto > límite. Severidad `min(1, 0.5 + (gasto/límite − 1))`.
  - `UNUSUAL_EXPENSE` por cada transacción `EXTRAORDINARY` del periodo. Severidad
    `min(1, monto / (3 × mediana de referencia))`, con la mediana de §6.1-3; 0.6 si no hay referencia
    (p. ej. marcada a mano como extraordinaria).
- **Señales**: solo este reporte las emite, una por alerta, con los mismos tipo y severidad;
  `related_entity_ids` = [id del `Budget`] o [id de la transacción]; `payload` con `period`, `category`,
  montos como texto decimal y moneda.

### 6.4 Detallado — `build_detailed_report`

- Transacciones `EXPENSE` del periodo, filtradas por `request.nature_filter` si lo hay.
- Agrupación según `request.group_by`:
  - `CATEGORY`: grupo por categoría con `budget_limit`; grupos por total desc.
  - `MERCHANT`: grupo por comercio (o descripción si no hay); grupos por total desc.
  - `DATE`: grupo por día local (`key` = fecha ISO); grupos en orden cronológico.
- Dentro de cada grupo, transacciones en orden cronológico. `total`/`transaction_count` del reporte =
  los del conjunto filtrado. Sin transacciones → `groups=[]` (no es error).

### 6.5 Comparativo — `build_comparison_report`

- Meses de referencia: los `compare_with_months` meses calendario anteriores al periodo; se usan solo
  los que tienen algún gasto (los demás se omiten con warning). Si no queda ninguno: `compared_months=[]`,
  `average_previous_total`/`total_change`/`biggest_change` en `None`, `by_category` con
  `average_previous=0`, y warning («No hay meses anteriores con datos para comparar»).
- `average_previous_total` = media de los totales de los meses usados; `total_change` =
  `(actual − media) / media`.
- `by_category`: categorías con gasto en el periodo o en algún mes usado; media por categoría contando 0
  en los meses sin gasto de esa categoría. `biggest_change` = el primero de la lista.
- `series`: un `MonthPoint` por mes usado más el periodo actual, en orden cronológico.

Redondeo: `Money` a 2 decimales (`ROUND_HALF_UP`) al construir cada salida; fracciones (`*_change`,
`savings_rate`) a 4 decimales.

## 7. Datos simulados, pruebas y demo

- `tests/mocks/factories.py`: `make_finance_history(user)` con los cuatro meses del prototipo
  (agosto–noviembre de 2026, mismos comercios, días y montos; ingresos sueldo 1.200 + freelance 180/0/320/250)
  y `make_budgets(user)` con los límites del prototipo para cada uno de los cuatro meses
  (mercado 220, restaurantes 90, transporte 50, suscripciones 20, compras 80, servicios 45, salud 40,
  ocio 40). `make_transactions` no cambia.
- `tests/engines/test_classifier.py` y `tests/engines/test_reports.py`. Casos mínimos: la clasificación
  esperada de §6.1, override manual intacto, moneda ajena excluida, Ejecutivo de noviembre (ahorro
  $415,62, gastos $1.034,38, 3 alertas: restaurantes, compras y laptop), agrupaciones y filtro del
  Detallado, Comparativo de noviembre (+12 % frente a $922,75; mayor cambio: compras) y de agosto (sin
  comparación), determinismo de señales.
- `scripts/demo_motor3_finanzas.py`: los tres reportes de noviembre de 2026 por consola.
- Documentación: `CLAUDE.md` y `README.md` (Paso 3 → ✅ Aprobado; Paso 4 renombrado «Motor 3 — Finanzas:
  clasificador + reportes en la app (Ejecutivo / Detallado / Comparativo)», → 🔍 En revisión),
  `docs/ARQUITECTURA.md` (salidas del Motor 3) y `docs/PLAN_DE_PROYECTO.md` (sustituir el «Motor
  Documental PDF» por la sección de reportes en la app, en la Fase 1, la Pantalla 4 y el Sprint 2).

## 8. Decisiones tomadas por Claude (revisables)

- Una sola moneda por reporte; lo demás se excluye con aviso (sin tasas de cambio en la Fase 1).
- Umbrales: 3 meses para «periódica», ±5 % para «estable», 3 × mediana para «atípica»; confianzas
  0.9/0.8/0.7/0.6 y 0.9/0.7/0.3.
- `FIXED` solo para vivienda, servicios y deudas; el resto de lo periódico y estable es `RECURRING`.
- El historial del clasificador mira todos los meses recibidos (también posteriores), para que el primer
  mes se clasifique igual que los demás.
- Las señales solo las emite el reporte Ejecutivo, para no duplicarlas.
- Fórmulas de severidad de las alertas.
- Las etiquetas y frases en español quedan en la pantalla; el motor no devuelve texto, salvo los warnings.
- La agrupación por fecha es por día (el prototipo mostraba una sola lista ordenada).
- `ReportType.DETAILED_BY_CATEGORY` pasa a `DETAILED`.
- El historial del clasificador se separa por moneda.
