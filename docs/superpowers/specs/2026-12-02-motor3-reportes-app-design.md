# Diseño — Paso 4 · Motor 3: reportes en la app (sustituye a los PDF)

Estado: **borrador para revisión del usuario** · Rama: `fase1/paso4-finanzas` (PR #8)

Modifica `2026-12-01-motor3-finanzas-design.md`: sustituye su §5.4 (PDF) y deja intacto el resto
(tasas de cambio, clasificador, resumen mensual, datos simulados).
Prototipo aprobado (desechable): <https://claude.ai/artifact/QSCKx1Nhow7VcjNcMfau4g>

## 1. Intención

El usuario ya no quiere reportes en PDF: los tres reportes (Ejecutivo, Detallado, Comparativo) se
consultan en una sección de la propia app (pantalla «Finanzas»), como en el prototipo. En la Fase 1 no
se construye la pantalla; el motor entrega los datos de cada reporte **ya calculados**, de modo que la
pantalla solo los muestre.

## 2. Objetivos, no-objetivos y anti-objetivos

**Objetivos:** tres funciones que devuelven `ExecutiveReport`, `DetailedReport` y `ComparisonReport` con
el contenido del prototipo, multimoneda con la tasa elegida (como el resto del Motor 3).

**No-objetivos:** generar archivos (PDF u otros); construir la pantalla; cambiar las tasas, el
clasificador o el resumen mensual de PR #8.

**Anti-objetivos:** cálculos que la pantalla tenga que hacer (totales, cambios, agrupaciones, alertas);
mezclar monedas sin convertir; señales duplicadas; resultados no deterministas.

## 3. Enfoques considerados

| Enfoque | Qué devuelve el motor | Decisión |
|---|---|---|
| **A — Un modelo por reporte** | Los tres reportes con todo calculado | **Elegido por el usuario** |
| B — Datos crudos | `MonthlySummary` + transacciones; la app calcula | Descartado: la lógica quedaría sin pruebas |
| C — Bloques genéricos | Lista de «widgets» | Descartado: excesivo para 3 reportes fijos |

Sobre PR #8: el usuario eligió **reutilizarlo** (se conserva tasas, clasificador y resumen; solo se
sustituye la parte de PDF) en lugar de cerrarlo y empezar de cero.

## 4. Cambios de modelo (`core/models/finance.py`)

**Se eliminan:** `GeneratedReport`, `ReportRequest.include_charts`.
**Se renombra:** `ReportType.DETAILED_BY_CATEGORY` → `ReportType.DETAILED = "detailed"`.
**Cambia:** docstring de `MonthlySummary` («agregado mensual que alimenta los reportes»).

**Se añaden** (exportados desde `jomai.core.models`):

```python
class ReportGrouping(StrEnum):
    CATEGORY = "category"; MERCHANT = "merchant"; DATE = "date"

class ReportRequest(UserOwned):            # campos nuevos
    group_by: ReportGrouping = ReportGrouping.CATEGORY      # solo DETAILED
    nature_filter: ExpenseNature | None = None              # solo DETAILED; None = todas

class ReportAlert(JomModel):
    kind: SignalType                       # BUDGET_OVERRUN o UNUSUAL_EXPENSE
    category: ExpenseCategory
    amount: Money                          # gastado en la categoría / monto convertido de la transacción
    limit: Money | None = None             # solo BUDGET_OVERRUN
    transaction: Transaction | None = None # solo UNUSUAL_EXPENSE
    severity: Score

class ReportLine(JomModel):
    transaction: Transaction               # clasificada, con su monto y moneda originales
    amount: Money                          # convertido a la moneda del reporte

class TransactionGroup(JomModel):
    key: str                               # valor de ExpenseCategory, comercio o fecha ISO
    total: Money
    transaction_count: int = Field(ge=0)
    budget_limit: Money | None = None      # solo agrupando por categoría
    lines: list[ReportLine]

class MonthPoint(JomModel):
    period: YearMonth
    total_expenses: Money
    by_nature: dict[ExpenseNature, Money]

class CategoryChange(JomModel):
    category: ExpenseCategory
    current: Money
    average_previous: Money
    change: Money                          # current − average_previous (con signo)

class _ReportBase(JomModel):               # campos comunes de los tres reportes
    user_id: uuid.UUID
    period: YearMonth
    currency: CurrencyCode
    rate_source: RateSource

class ExecutiveReport(_ReportBase):
    total_income: Money
    total_expenses: Money
    savings: Money                         # ingresos − gastos (puede ser negativo)
    savings_rate: float | None             # savings / ingresos; None si ingresos = 0
    income_change: float | None            # fracción vs. mes anterior (0.05 = +5 %)
    expense_change: float | None
    by_nature: dict[ExpenseNature, Money]  # las 4 naturalezas, también en 0
    top_categories: list[CategoryTotal]    # 3 mayores, con budget_limit
    alerts: list[ReportAlert]

class DetailedReport(_ReportBase):
    group_by: ReportGrouping
    nature_filter: ExpenseNature | None
    total: Money
    transaction_count: int = Field(ge=0)
    groups: list[TransactionGroup]

class ComparisonReport(_ReportBase):
    compared_months: list[YearMonth]       # meses anteriores con datos, cronológico
    current_total: Money
    average_previous_total: Money | None
    total_change: float | None             # fracción; None sin meses de comparación
    series: list[MonthPoint]               # compared_months + period, cronológico
    by_category: list[CategoryChange]      # ordenado por |change| desc
    biggest_change: CategoryChange | None
```

Las etiquetas en español (categorías, meses, frases como «El mayor cambio está en…») las pone la
pantalla; el motor entrega valores estructurados.

## 5. Diseño del motor (`engines/finance/reports.py`, reescrito)

Firma común, sin `output_dir`:
`build_X_report(ctx, request, transactions, budgets, rates) -> EngineResult[XReport]` y el despachador
`build_report(...)` según `request.report_type`. Si `request.user_id != ctx.user.id` → `ValueError`.

Todas: `source = request.rate_source or ctx.user.regional.preferred_rate_source`; clasifican con
`classify_transactions` y resumen con `summarize_month` (los de PR #8, sin cambios), y propagan sus
warnings sin duplicados. **No emiten señales**: las señales ya las emiten `classify_transactions`
(`UNUSUAL_EXPENSE`) y `summarize_month` (`BUDGET_OVERRUN`), que el Orquestador llama directamente; los
reportes las muestran como `alerts` (datos).

### 5.1 Ejecutivo
- Totales, `savings`, `savings_rate` del resumen del periodo.
- `income_change`/`expense_change` contra el resumen del mes calendario anterior; `None` si ese total es 0.
- `by_nature` del resumen, completando con 0 las naturalezas ausentes. `top_categories` = los 3 primeros
  de `summary.by_category` (ya ordenados y con `budget_limit`).
- `alerts`: primero `BUDGET_OVERRUN` (una por categoría con gasto > límite, mismas cifras y severidad que
  `summarize_month`), ordenadas por % de uso desc; luego `UNUSUAL_EXPENSE` por cada transacción
  `EXTRAORDINARY` del periodo, por monto convertido desc. Severidad: la de la señal del clasificador
  para esa transacción si existe; si no, 0.5. **Los gastos extraordinarios cuentan para el
  presupuesto** (decisión del usuario al aprobar el prototipo; ya es así en `summarize_month`).

### 5.2 Detallado
- Gastos del periodo (hora local del usuario), filtrados por `nature_filter`. Cada uno se convierte con
  `RateTable.convert` en su fecha; sin tasa → se excluye con el mismo warning que `summarize_month`.
- `CATEGORY`: grupo por categoría con `budget_limit` del resumen; grupos por total desc.
  `MERCHANT`: por comercio (o descripción si no hay); total desc. `DATE`: por día local; cronológico.
- Dentro de cada grupo, líneas en orden (`occurred_at`, `description`, `id`). Sin gastos → `groups=[]`.

### 5.3 Comparativo
- Meses de referencia: los `compare_with_months` meses calendario anteriores; solo cuentan los que tienen
  gasto > 0 (los demás se omiten con warning). Sin ninguno: `compared_months=[]`, campos de comparación
  en `None`, `by_category` con `average_previous` = 0 y warning.
- `average_previous_total` = media de los meses usados; `total_change = (actual − media) / media`.
- `by_category`: categorías con gasto en el periodo o en algún mes usado; media contando 0 en los meses
  sin esa categoría; orden por |cambio| desc y luego por orden del enum. `biggest_change` = el primero.
- `series`: un `MonthPoint` por mes usado más el actual, cronológico.

Redondeo: `Money` a 2 decimales (ROUND_HALF_UP); fracciones a 4 decimales. Empates: orden del enum.

## 6. Lo que se elimina y se actualiza

- Código: toda la parte reportlab de `reports.py`; `generate_report` y sus pruebas PDF; las constantes
  `CATEGORY_LABELS`/`NATURE_LABELS`/`RATE_LABELS` pasan a la demo (son de presentación).
- `pyproject.toml`: fuera el extra `reports` (reportlab) y `pypdf` de `dev`. `.gitignore`: fuera
  `reports_out/` si está.
- Docs: `CLAUDE.md` y `README.md` (Paso 4 → «Motor 3 — Finanzas: clasificador multimoneda + reportes en
  la app (Ejecutivo / Detallado / Comparativo)»; instalación sin `reports`); `docs/ARQUITECTURA.md`
  (salidas del Motor 3); `docs/PLAN_DE_PROYECTO.md` (el «Motor Documental PDF» pasa a «Reportes en la
  app» en la Fase 1, la Pantalla 4 y el Sprint 2); aviso en el spec y el plan del 2026-12-01 de que su
  parte PDF queda sustituida por este documento.

## 7. Pruebas y demo

- `tests/engines/test_finance_reports.py` reescrito con los datos simulados de PR #8 (sep–nov 2026,
  USD/VES/EUR): Ejecutivo de noviembre (totales iguales a `summarize_month`, alertas de presupuesto e
  inusuales, cambio vs. octubre), Detallado (tres agrupaciones, filtro por naturaleza, montos original y
  convertido, mes vacío), Comparativo (noviembre vs. sep–oct; un mes sin anteriores), tasa de la
  petición frente a la preferida, usuario equivocado → `ValueError`, determinismo.
- `scripts/demo_motor3_finanzas.py`: clasificación, resumen y los tres reportes por consola.

## 8. Decisiones tomadas por Claude (revisables)

- Los reportes no emiten señales (las emiten el clasificador y el resumen) para no duplicarlas.
- Severidad 0.5 para un gasto extraordinario sin señal del clasificador (p. ej. marcado a mano o de más
  de 30 días).
- Agrupación por fecha por día; comercio = descripción cuando no hay comercio.
- Los meses sin gasto no entran en la media del Comparativo.
- `ReportType.DETAILED_BY_CATEGORY` pasa a `DETAILED`.
