# Motor 3 — Reportes en la app · Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Sustituir los PDF del Motor 3 por tres reportes estructurados (`ExecutiveReport`, `DetailedReport`, `ComparisonReport`) que la pantalla de Finanzas solo tenga que mostrar.

**Architecture:** `engines/finance/reports.py` se reescribe: cada reporte clasifica con `classify_transactions`, resume con `summarize_month` (ambos de PR #8, sin cambios) y arma su modelo. Sin archivos ni señales propias.

**Tech Stack:** Python 3.11+, Pydantic v2, pytest. Se eliminan reportlab y pypdf.

**Spec:** `docs/superpowers/specs/2026-12-02-motor3-reportes-app-design.md` (modifica la §5.4 de `2026-12-01-motor3-finanzas-design.md`).

## Global Constraints

- Firma: `build_X_report(ctx: DailyContext, request: ReportRequest, transactions: list[Transaction], budgets: list[Budget], rates: list[ExchangeRate]) -> EngineResult[XReport]`, `engine=EngineName.FINANCE`, `signals=[]`.
- `request.user_id != ctx.user.id` → `ValueError`.
- `source = request.rate_source or ctx.user.regional.preferred_rate_source`; moneda = `request.currency`.
- `Money` a 2 decimales (ROUND_HALF_UP); fracciones (`*_change`, `savings_rate`) a 4 decimales.
- Warnings propagados de clasificador y resúmenes, sin duplicados y en orden de aparición.
- Empates: orden de declaración de los enums; líneas por (`occurred_at`, `description`, `id`).
- Responde y escribe docs en español. `pytest -q` en verde antes de cada commit.

## Review Focus

1. Moneda sin tasa (p. ej. `currency="COP"`): todo se excluye con aviso y los reportes salen en cero, sin error → prueba en Task 2.
2. Reporte en VES: todos los `Money` del reporte en VES → prueba en Task 2.
3. Gasto marcado a mano como extraordinario, sin señal del clasificador: alerta con severidad 0.5 → prueba en Task 2.
4. Comparativo que cruza el año (`2027-01`): usa dic/nov/oct de 2026 y omite los meses sin gasto → prueba en Task 4.
5. Mes sin datos (agosto 2026): Ejecutivo en ceros con `savings_rate=None`, Detallado sin grupos, Comparativo sin meses → pruebas en Tasks 2–4.

Datos de referencia (`f.make_finance_history`, `f.make_budgets`, `f.make_exchange_rates`, tasa BCV, USD, `ctx.now = 2026-12-01 08:00` Caracas):
nov → ingresos 1500.00, gastos 917.29 (fijo 410.00, variable 145.30, recurrente 61.99, extraordinario 300.00), mercado 430.30 (límite 300.00, 3 mov.), vivienda 390.00 (2), restaurantes 52.00 (límite 60.00), servicios 20.00, transporte 15.00 (límite 30.00), suscripciones 9.99 (límite 20.00); señal de presupuesto mercado 0.9343; señal inusual «Supermercado Gama» 300.00 severidad 0.5634. oct → gastos 613.69 (mercado 95.10, compras 48.60, restaurantes 38.00, vivienda 390.00, servicios 20.00, transporte 12.00, suscripciones 9.99). sep → gastos 512.39 (mercado 82.40, transporte 10.00, vivienda 390.00, servicios 20.00, suscripciones 9.99). ago → sin datos. Paralelo nov: gastos 886.13.

---

### Task 1: Modelos nuevos y retirada de los PDF

**Files:**
- Modify: `src/jomai/core/models/finance.py`, `src/jomai/core/models/__init__.py`
- Replace: `src/jomai/engines/finance/reports.py` (módulo vacío con docstring + helpers compartidos), `src/jomai/engines/finance/__init__.py`
- Modify: `scripts/demo_motor3_finanzas.py` (quita la sección 4 y los imports de `reports`; mueve `CATEGORY_LABELS`, `NATURE_LABELS`, `RATE_LABELS` y `fmt` al script)
- Modify: `pyproject.toml` (fuera `reports = [...]` y `pypdf` de `dev`), `.gitignore` (fuera `reports_out/`)
- Delete: `tests/engines/test_finance_reports.py`
- Test: `tests/core/test_models.py`

**Interfaces:**
- Produces: todos los modelos del spec §4 exportados desde `jomai.core.models` (`ReportGrouping`, `ReportAlert`, `ReportLine`, `TransactionGroup`, `MonthPoint`, `CategoryChange`, `ExecutiveReport`, `DetailedReport`, `ComparisonReport`); `ReportType.DETAILED`; `ReportRequest.group_by`, `ReportRequest.nature_filter`. En `reports.py`: `shift_period(period: str, months: int) -> str` y `_q(value: Decimal) -> Decimal` (2 decimales ROUND_HALF_UP), `_frac(value: Decimal | float) -> float` (4 decimales).
- La base común de los tres reportes se llama `ReportBase` (sin guion bajo, para que se pueda exportar y documentar).

- [ ] **Step 1: Write the failing test** — en `tests/core/test_models.py`:

```python
def test_report_models():
    import jomai.core.models as m

    assert not hasattr(m, "GeneratedReport")
    assert m.ReportType.DETAILED.value == "detailed"
    req = m.ReportRequest(user_id=f.make_user().id, report_type=m.ReportType.DETAILED, period="2026-11")
    assert req.group_by == m.ReportGrouping.CATEGORY and req.nature_filter is None
    assert "include_charts" not in m.ReportRequest.model_fields
    usd = m.Money(amount=Decimal("1"))
    rep = m.ComparisonReport(user_id=req.user_id, period="2026-11", currency="USD",
                             rate_source=m.RateSource.BCV, compared_months=[], current_total=usd,
                             average_previous_total=None, total_change=None, series=[],
                             by_category=[], biggest_change=None)
    assert m.ComparisonReport.model_validate_json(rep.model_dump_json()) == rep
```

- [ ] **Step 2:** `pytest tests/core/test_models.py::test_report_models -q` → FAIL.
- [ ] **Step 3:** Cambios de modelo del spec §4 exactamente; borra la parte reportlab de `reports.py` dejando solo los helpers del Interfaces; `finance/__init__.py` deja de exportar `generate_report` (los `build_*` se exportan en Task 4); ajusta demo, `pyproject.toml`, `.gitignore`; borra el test PDF.
- [ ] **Step 4:** `pytest -q` → todo PASS; `python scripts/demo_motor3_finanzas.py` termina sin error; `grep -rn "reportlab\|pypdf\|GeneratedReport\|DETAILED_BY_CATEGORY\|include_charts" src tests scripts pyproject.toml` → vacío.
- [ ] **Step 5: Commit** — `Motor 3: modelos de reportes en la app y retirada de los PDF`.

### Task 2: Reporte Ejecutivo

**Files:** Modify `src/jomai/engines/finance/reports.py`; Create `tests/engines/test_finance_reports.py`.

**Interfaces:**
- Consumes: `classify_transactions(ctx, transactions, rates)`, `summarize_month(ctx, transactions, budgets, rates, period, currency, source)`, `shift_period`.
- Produces: `build_executive_report(ctx, request, transactions, budgets, rates) -> EngineResult[ExecutiveReport]`; helper interno `_prepare(ctx, request, transactions, rates) -> tuple[RateSource, EngineResult[list[Transaction]], list[str]]` (fuente, clasificación, warnings) que reutilizan Tasks 3–4, y `_check_user(ctx, request)`.

- [ ] **Step 1: Write the failing tests** — fixture `ctx` como en el test de resumen (`today=2026-12-01`, `now=f.local(2026, 12, 1, 8)`); helper `_run(builder, ctx, user, **kw)` que arma el `ReportRequest` (periodo por defecto `"2026-11"`) con los datos simulados.

```python
def test_executive_november(ctx, user):
    r = _run(build_executive_report, ctx, user, report_type=ReportType.EXECUTIVE).data
    assert (r.total_income.amount, r.total_expenses.amount, r.savings.amount) == (D("1500.00"), D("917.29"), D("582.71"))
    assert r.savings_rate == 0.3885 and r.income_change == 0.0 and r.expense_change == 0.4947
    assert {n: m.amount for n, m in r.by_nature.items()} == {
        ExpenseNature.FIXED: D("410.00"), ExpenseNature.VARIABLE: D("145.30"),
        ExpenseNature.RECURRING: D("61.99"), ExpenseNature.EXTRAORDINARY: D("300.00")}
    assert [c.category for c in r.top_categories] == [ExpenseCategory.GROCERIES, ExpenseCategory.HOUSING, ExpenseCategory.DINING]
    budget, unusual = r.alerts
    assert (budget.kind, budget.category, budget.amount.amount, budget.limit.amount, budget.severity) == (
        SignalType.BUDGET_OVERRUN, ExpenseCategory.GROCERIES, D("430.30"), D("300.00"), 0.9343)
    assert (unusual.kind, unusual.amount.amount, unusual.transaction.description, unusual.severity) == (
        SignalType.UNUSUAL_EXPENSE, D("300.00"), "Supermercado Gama", 0.5634)
    assert (r.currency, r.rate_source) == ("USD", RateSource.BCV)

def test_executive_emits_no_signals_and_is_deterministic(ctx, user): ...   # signals == [], dos llamadas → mismo model_dump()
def test_executive_parallel_rate(ctx, user): ...                          # rate_source=PARALLEL → total_expenses 886.13, rate_source PARALLEL
def test_executive_in_ves(ctx, user): ...                                  # currency="VES" → todos los Money del reporte en "VES"
def test_executive_currency_without_rate(ctx, user): ...                   # currency="COP" → total_expenses 0.00, warnings no vacíos, sin excepción
def test_executive_empty_month(ctx, user): ...                             # period="2026-08" → ceros, savings_rate None, income_change None, top/alerts vacíos, by_nature con 4 ceros
def test_manual_extraordinary_alert_severity(ctx, user): ...               # añade gasto USD 40 «Regalo» 2026-11-15 con nature=EXTRAORDINARY, is_manual_override=True → alerta UNUSUAL con severidad 0.5, después de la de 300
def test_wrong_user_raises(ctx, user): ...                                 # ReportRequest con otro user_id → pytest.raises(ValueError)
```

- [ ] **Step 2:** `pytest tests/engines/test_finance_reports.py -q` → FAIL (`build_executive_report` no existe).
- [ ] **Step 3:** Implementa según spec §5 y §5.1. Las alertas `BUDGET_OVERRUN` salen de `summary.signals` del periodo (`spent`, `limit`, `category` del payload, `severity`); orden por `spent/limit` desc. Las `UNUSUAL_EXPENSE`: transacciones del periodo con `nature == EXTRAORDINARY` y `direction == EXPENSE`, monto convertido con `RateTable.convert` en su fecha; severidad = la de la señal del clasificador cuyo `related_entity_ids` contiene su id, si no 0.5; orden por monto desc.
- [ ] **Step 4:** `pytest -q` → PASS.
- [ ] **Step 5: Commit** — `Motor 3: reporte Ejecutivo para la app`.

### Task 3: Reporte Detallado

**Files:** Modify `src/jomai/engines/finance/reports.py`, `tests/engines/test_finance_reports.py`.

**Interfaces:**
- Consumes: `_prepare`, `_check_user`, `summarize_month` (para `budget_limit` y warnings de tasa), `RateTable`.
- Produces: `build_detailed_report(ctx, request, transactions, budgets, rates) -> EngineResult[DetailedReport]`.

- [ ] **Step 1: Write the failing tests**

```python
def test_detailed_by_category(ctx, user):
    r = _run(build_detailed_report, ctx, user, report_type=ReportType.DETAILED).data
    assert (r.total.amount, r.transaction_count) == (D("917.29"), 9)
    assert [g.key for g in r.groups] == ["groceries", "housing", "dining", "utilities", "transport", "subscriptions"]
    groceries = r.groups[0]
    assert (groceries.total.amount, groceries.budget_limit.amount) == (D("430.30"), D("300.00"))
    madeirense = next(l for l in groceries.lines if l.transaction.description == "Compra Central Madeirense")
    assert (madeirense.transaction.amount.amount, madeirense.transaction.amount.currency, madeirense.amount.amount) == (D("12600"), "VES", D("60.00"))
    assert [l.transaction.occurred_at.day for l in groceries.lines] == [3, 8, 20]

def test_detailed_by_merchant(ctx, user): ...      # group_by=MERCHANT → primer grupo key "Gama", total 370.30, 2 líneas; sin comercio usa la descripción («Alquiler noviembre»); ningún budget_limit
def test_detailed_by_date(ctx, user): ...          # group_by=DATE → keys en orden cronológico, el primero "2026-11-01" (Alquiler, 350.00); la transferencia y el ingreso no aparecen
def test_detailed_nature_filter(ctx, user): ...    # nature_filter=EXTRAORDINARY → total 300.00, 1 grupo, 1 línea
def test_detailed_empty_month(ctx, user): ...      # period="2026-08" → groups == [], total 0.00, transaction_count 0
```

- [ ] **Step 2:** `pytest tests/engines/test_finance_reports.py -q -k detailed` → FAIL.
- [ ] **Step 3:** Implementa según spec §5.2. Gastos sin tasa: se excluyen (el warning ya lo aporta `summarize_month` del periodo). `MERCHANT`: clave = `transaction.merchant or transaction.description` tal cual (sin normalizar).
- [ ] **Step 4:** `pytest -q` → PASS.
- [ ] **Step 5: Commit** — `Motor 3: reporte Detallado para la app`.

### Task 4: Reporte Comparativo y despachador

**Files:** Modify `src/jomai/engines/finance/reports.py`, `src/jomai/engines/finance/__init__.py`, `tests/engines/test_finance_reports.py`.

**Interfaces:**
- Consumes: `_prepare`, `_check_user`, `summarize_month`, `shift_period`.
- Produces: `build_comparison_report(...) -> EngineResult[ComparisonReport]`; `build_report(...) -> EngineResult[ExecutiveReport | DetailedReport | ComparisonReport]`. `finance/__init__.py` exporta `RateTable, classify_transactions, summarize_month, build_report, build_executive_report, build_detailed_report, build_comparison_report`.

- [ ] **Step 1: Write the failing tests**

```python
def test_comparison_november(ctx, user):
    res = _run(build_comparison_report, ctx, user, report_type=ReportType.MONTHLY_COMPARISON)
    r = res.data
    assert r.compared_months == ["2026-09", "2026-10"]          # agosto sin gasto: omitido
    assert any("2026-08" in w for w in res.warnings)
    assert (r.current_total.amount, r.average_previous_total.amount, r.total_change) == (D("917.29"), D("563.04"), 0.6292)
    assert [p.period for p in r.series] == ["2026-09", "2026-10", "2026-11"]
    assert [(c.category, c.change.amount) for c in r.by_category[:4]] == [
        (ExpenseCategory.GROCERIES, D("341.55")), (ExpenseCategory.DINING, D("33.00")),
        (ExpenseCategory.SHOPPING, D("-24.30")), (ExpenseCategory.TRANSPORT, D("4.00"))]
    assert [c.category for c in r.by_category[4:]] == [ExpenseCategory.HOUSING, ExpenseCategory.UTILITIES, ExpenseCategory.SUBSCRIPTIONS]
    assert r.biggest_change == r.by_category[0]

def test_comparison_without_previous_months(ctx, user): ...   # period="2026-09" → compared_months [], average/total_change/biggest None, average_previous 0.00, warning
def test_comparison_crosses_year(ctx, user): ...              # period="2027-01" → compared_months ["2026-10", "2026-11"] (dic sin datos)
def test_build_report_dispatches(ctx, user): ...              # un ReportType de cada → isinstance del modelo correcto
```

- [ ] **Step 2:** `pytest tests/engines/test_finance_reports.py -q -k "comparison or dispatch"` → FAIL.
- [ ] **Step 3:** Implementa según spec §5.3 y el despachador.
- [ ] **Step 4:** `pytest -q` → PASS; `ruff check src/jomai/engines/finance tests/engines/test_finance_reports.py` sin avisos nuevos.
- [ ] **Step 5: Commit** — `Motor 3: reporte Comparativo y build_report`.

### Task 5: Demo y documentación

**Files:** Modify `scripts/demo_motor3_finanzas.py`, `CLAUDE.md`, `README.md`, `docs/ARQUITECTURA.md`, `docs/PLAN_DE_PROYECTO.md`, `docs/superpowers/specs/2026-12-01-motor3-finanzas-design.md`, `docs/superpowers/plans/2026-12-01-motor3-finanzas.md`.

- [ ] **Step 1:** Demo: sección «4) Reportes en la app» que imprime los tres reportes de noviembre (Ejecutivo: KPIs, naturalezas, top 3, alertas; Detallado agrupado por categoría con monto original y convertido; Comparativo: cambio total, serie y tabla por categoría), con las etiquetas en español del script.
- [ ] **Step 2:** Docs según spec §6: Paso 4 → «Motor 3 — Finanzas: clasificador multimoneda + reportes en la app (Ejecutivo / Detallado / Comparativo)» (🔍 En revisión) en `CLAUDE.md` y `README.md`; instalación `pip install -e ".[dev]"`; línea de la demo sin «PDFs en reports_out/»; `ARQUITECTURA.md` salidas `ExecutiveReport`, `DetailedReport`, `ComparisonReport` (sin `GeneratedReport`); `PLAN_DE_PROYECTO.md` líneas 13, 28–33, 87 y 95 hablan de reportes en la app; nota al inicio del spec y del plan del 2026-12-01: «La parte PDF (§5.4 / Task 5) queda sustituida por `2026-12-02-motor3-reportes-app-design.md`».
- [ ] **Step 3:** `pytest -q` → PASS; `python scripts/demo_motor3_finanzas.py` muestra los tres reportes; `grep -rni "pdf" README.md CLAUDE.md docs/ARQUITECTURA.md docs/PLAN_DE_PROYECTO.md` → vacío.
- [ ] **Step 4: Commit** — `Motor 3: demo de los reportes en la app y documentación`; push a `fase1/paso4-finanzas` y actualizar título y descripción del PR #8 («Fase 1 · Paso 4: Motor 3 — Finanzas y reportes en la app»).
