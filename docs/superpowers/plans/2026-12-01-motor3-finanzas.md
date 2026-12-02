# Motor 3 — Finanzas y reportes PDF · Plan de implementación

> **Nota (2026-12-02):** la parte PDF de este documento queda sustituida por `docs/superpowers/plans/2026-12-02-motor3-reportes-app.md`: los reportes se muestran en la app.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Conversión multimoneda por fecha y fuente, clasificador de transacciones, resumen mensual con presupuestos y PDFs Ejecutivo/Detallado/Comparativo.

**Architecture:** `src/jomai/engines/finance/` con `rates.py` → `classifier.py` → `summary.py` → `reports.py` (cada uno usa el anterior). Modelos añadidos en `finance.py`/`user.py`. Señales con `engines/_common.make_signal`.

**Tech Stack:** Python 3.11+, Pydantic v2, reportlab 5 (extra `reports`), pytest + pypdf (dev).

**Spec:** `docs/superpowers/specs/2026-12-01-motor3-finanzas-design.md`

## Global Constraints

- Funciones públicas `(ctx, ...) -> EngineResult[T]`, `engine=EngineName.FINANCE`; puras salvo la escritura del PDF en `output_dir`.
- Dinero siempre `Money`/`Decimal`, 2 decimales ROUND_HALF_UP; nunca sumar monedas distintas.
- Deterministas: ids uuid5 (`_common.stable_id`), `emitted_at`/`generated_at = ctx.now`, PDF `invariant=1`.
- Hora local = zona del usuario. Textos en español. `pytest -q` verde y `ruff` limpio en archivos nuevos antes de cada commit.

## Datos simulados (Task 1) — valores que usan las pruebas

Tasas (BCV USD; EUR = ×1.08, Binance USDT = ×1.20, paralelo = ×1.30) con fechas 01 y 15 de sep–nov:
BCV USD 150 / 160 / 175 / 190 / 210 / 230.
Noviembre a BCV: ingresos 1500.00, gastos 917.29; por naturaleza FIXED 410.00, VARIABLE 145.30,
RECURRING 61.99, EXTRAORDINARY 300.00. Mercado nov 430.30 vs presupuesto 300 ⇒ `BUDGET_OVERRUN` 0.9343.
Gama 20/11 300.00 vs mediana 88.75 ⇒ `UNUSUAL_EXPENSE` ≈ 0.5634. Amazon 45 EUR (18/10) = 48.60 USD.
Noviembre a paralelo: gastos 886.13.

## Review Focus

1. Transacción sin tasa disponible (fecha anterior a la primera tasa) → excluida con aviso, nunca convertida a 0. Test en Task 2 y Task 4.
2. Transacción con `is_manual_override` → nunca reescrita, aunque las reglas digan otra cosa. Test en Task 3.
3. Presupuesto en VES y reporte en USD → límite convertido, no comparado crudo. Test en Task 4.
4. Mes sin transacciones → resumen en ceros y PDF válido (sin dividir por cero en tasa de ahorro). Test en Task 4 y Task 5.
5. Transacciones de otro mes en la lista → no cuentan en el resumen del periodo. Test en Task 4.

---

### Task 1: Modelos y datos simulados
**Files:** `src/jomai/core/models/finance.py`, `user.py`, `__init__.py`; `tests/mocks/factories.py`; `tests/core/test_models.py`; `pyproject.toml` (`pypdf` en `dev`).
**Produces:** `RateSource`, `ExchangeRate`, campos `preferred_rate_source`, `ReportRequest.rate_source`, `MonthlySummary.rate_source`; fábricas `make_exchange_rates()`, `make_finance_history(user)`, `make_budgets(user)`.
- [ ] Test `test_exchange_rate_models`: defaults (`BCV`, `VES`, `None`), `rate` > 0 validado, round-trip JSON; fábricas construyen (24 tasas, 27 transacciones, 4 presupuestos).
- [ ] Ver fallar → implementar → `pytest -q` → commit.

### Task 2: Conversión de monedas
**Files:** `src/jomai/engines/finance/rates.py`; `tests/engines/test_finance_rates.py`.
**Produces:** `RateTable(rates)`, `RateTable.convert(money, to, on, source) -> Money | None`, `RateTable.rate(source, base, on) -> Decimal | None`.
- [ ] Tests: VES→USD por BCV/paralelo/Binance con la tasa vigente en la fecha (6000 VES el 05/09 = 40.00 USD a BCV); EUR→USD (45 EUR el 18/10 = 48.60); USD↔USDT 1:1; misma moneda sin tasas; fecha anterior a toda tasa ⇒ `None`; USD→VES.
- [ ] Ver fallar → implementar → commit.

### Task 3: Clasificador
**Files:** `src/jomai/engines/finance/classifier.py`; `tests/engines/test_finance_classifier.py`.
**Produces:** `classify_transactions(ctx, transactions, rates) -> EngineResult[list[Transaction]]`.
ctx de pruebas: `today=2026-12-01`, `now=f.local(2026,12,1,8)`.
- [ ] Tests: categorías y confianzas (comercio 0.9 / descripción 0.75 / otros 0.3); naturalezas de noviembre (alquiler FIXED, Gama 03/11 VARIABLE, Netflix RECURRING, Cantv FIXED, Gama 20/11 EXTRAORDINARY, Madeirense VARIABLE sin historial, confianza ×0.85); Amazon (sin historial) EXTRAORDINARY; ingreso ⇒ `INCOME` sin naturaleza; `is_manual_override` intacto; 1 sola `UNUSUAL_EXPENSE` (Gama 20/11) ≈ 0.5634; entradas no mutadas; determinismo.
- [ ] Ver fallar → implementar → commit.

### Task 4: Resumen mensual y presupuestos
**Files:** `src/jomai/engines/finance/summary.py`; `tests/engines/test_finance_summary.py`.
**Produces:** `summarize_month(ctx, transactions, budgets, rates, period, currency="USD", source=None) -> EngineResult[MonthlySummary]`.
- [ ] Tests: totales y `by_nature` de noviembre a BCV; paralelo 886.13; `BUDGET_OVERRUN` solo mercado (0.9343); presupuesto en VES convertido; transferencia excluida; otro mes excluido; sin tasa ⇒ excluida + aviso; mes vacío ⇒ ceros; `rate_source` del resumen = preferencia cuando `source=None`.
- [ ] Ver fallar → implementar → commit.

### Task 5: Reportes PDF
**Files:** `src/jomai/engines/finance/reports.py`; `tests/engines/test_finance_reports.py`.
**Produces:** `generate_report(ctx, request, transactions, budgets, rates, output_dir: Path) -> EngineResult[GeneratedReport]`.
- [ ] Tests (con `tmp_path` y `pypdf`): ejecutivo 1 página con «Reporte Ejecutivo», «Noviembre 2026», «BCV», «917.29»; detallado contiene «Supermercado Gama» y «Mercado» y >1 fila por transacción; comparativo con 3 meses previos menciona «Septiembre», «Octubre», «Noviembre»; `rate_source` de la petición prevalece sobre la preferencia (archivo `..._parallel.pdf`, «886.13»); mes vacío genera PDF válido; mismo request ⇒ mismos bytes; `GeneratedReport.page_count` coincide con pypdf.
- [ ] Ver fallar → implementar → commit.

### Task 6: Demo y documentación
**Files:** `scripts/demo_motor3_finanzas.py`, `README.md`, `CLAUDE.md`, `docs/ARQUITECTURA.md`.
- [ ] Demo: clasificación de noviembre, resumen a BCV y paralelo, señales, y los 3 PDFs en `reports_out/`. Tablas: Paso 3 ✅, Paso 4 🔍.
- [ ] Demo sale con 0; `pytest -q` → commit.
