# Diseño — Paso 4 · Motor 3: Finanzas y reportes PDF

> **Nota (2026-12-02):** la parte PDF de este documento queda sustituida por `docs/superpowers/specs/2026-12-02-motor3-reportes-app-design.md`: los reportes se muestran en la app.

Estado: **aprobado por el usuario (2026-12-01)** · Rama: `fase1/paso4-finanzas`

## 1. Intención

Dar al usuario (en Venezuela, gastos en VES, USD, USDT y EUR) una visión fiable de su dinero:
clasificar cada transacción (categoría + naturaleza fija/variable/recurrente/extraordinaria), resumir el
mes contra sus presupuestos, alertar de excesos y gastos inusuales, y generar PDFs Ejecutivo / Detallado /
Comparativo. Todo convertido con la **tasa de cambio que el usuario elija** (BCV, BCV euro, Binance P2P,
paralelo) y con la tasa de la **fecha de cada transacción**.

## 2. Objetivos, no-objetivos y anti-objetivos

**Objetivos:** conversión multimoneda por fecha y fuente; clasificador por reglas + historial; resumen
mensual con presupuestos; señales `BUDGET_OVERRUN` y `UNUSUAL_EXPENSE`; tres PDFs.

**No-objetivos:** obtener tasas reales de internet (Fase 2); tasa propia por transacción (opción C,
futura); clasificación con LLM; ejecutar pagos u órdenes.

**Anti-objetivos:** inventar una tasa cuando no existe (se excluye con aviso); sumar monedas distintas sin
convertir; reescribir clasificaciones con `is_manual_override`; resultados no deterministas; `float` para
dinero.

## 3. Enfoques considerados

| Decisión | Opciones | Elegida |
|---|---|---|
| Multimoneda | A) una moneda por reporte, excluir el resto · **B) convertir con tasas** | **B** |
| Qué tasa usar | A) por reporte · **B) preferida en el perfil + cambiable por reporte** · C) por transacción | **B** (C podrá añadirse sin romper nada) |
| Clasificador | **Reglas + historial** · LLM | **Reglas** (explicable, probable con datos simulados) |
| PDF | **reportlab** (ya declarado en `reports`) · HTML→PDF | **reportlab** |

## 4. Cambios de modelo aprobados (solo añadidos)

- `finance.py`: `RateSource(StrEnum)`: `BCV="bcv"`, `BINANCE_P2P="binance_p2p"`, `PARALLEL="parallel"`.
- `finance.py`: `ExchangeRate(JomModel)`: `source: RateSource`, `base_currency: CurrencyCode` (USD/EUR/USDT),
  `quote_currency: CurrencyCode = "VES"`, `rate: Decimal (gt=0)` (= VES por 1 unidad base),
  `effective_date: date`.
- `user.py`: `RegionalSettings.preferred_rate_source: RateSource = RateSource.BCV`.
- `finance.py`: `ReportRequest.rate_source: RateSource | None = None` (None ⇒ preferencia del usuario).
- `finance.py`: `MonthlySummary.rate_source: RateSource | None = None`.

`RateSource` se define en `finance.py`; `user.py` lo importa de ahí (sin ciclo: `finance.py` no importa
`user.py`).

## 5. Diseño del motor (`src/jomai/engines/finance/`)

### 5.1 Conversión — `rates.py`

`class RateTable(rates: list[ExchangeRate])` con
`convert(money: Money, to: str, on: date, source: RateSource) -> Money | None`:
- Misma moneda, o USD↔USDT ⇒ 1:1.
- VES ↔ dólar con la fuente elegida: BCV→`USD`, PARALLEL→`USD`, BINANCE_P2P→`USDT`.
- EUR ↔ dólar con el cruce oficial BCV (`EUR/VES ÷ USD/VES`), con cualquier fuente; EUR ↔ VES pasa
  por ese cruce y luego por el dólar de la fuente elegida. *(Ajuste tras la revisión final: antes el
  euro se infravaloraba 17–23 % con paralelo/Binance.)*
- Se usa la tasa más reciente con `effective_date ≤ on`. Sin tasa ⇒ `None`.
- Resultado redondeado a 2 decimales (ROUND_HALF_UP).

### 5.2 Clasificador — `classifier.py`

`classify_transactions(ctx, transactions, rates) -> EngineResult[list[Transaction]]` (copias):
- `is_manual_override` ⇒ intacta.
- **Categoría**: dirección `INCOME` ⇒ `INCOME`. Si no, reglas sobre comercio (confianza 0.9) y luego sobre
  descripción (0.75), sin acentos ni mayúsculas; sin coincidencia ⇒ `OTHER` (0.3).
- **Clave de historial**: comercio normalizado o, si no hay, descripción normalizada sin nombres de mes,
  dígitos ni signos.
- **Historial**: transacciones con la misma clave en los 6 meses anteriores al mes de la transacción,
  convertidas a USD con la fuente preferida.
- **Naturaleza** (solo gastos):
  1. Monto > 3 × mediana del historial ⇒ `EXTRAORDINARY` + `UNUSUAL_EXPENSE`.
  2. Con historial (≥ 1 mes previo distinto): categoría prescindible (`SUBSCRIPTIONS`, `ENTERTAINMENT`,
     `DINING`, `SHOPPING`) ⇒ `RECURRING`; monto dentro de ±5 % de la mediana ⇒ `FIXED`; si no ⇒ `VARIABLE`.
  3. Sin historial: `GROCERIES/TRANSPORT/UTILITIES/HEALTH` ⇒ `VARIABLE`; `HOUSING/DEBT/EDUCATION` ⇒ `FIXED`;
     `SUBSCRIPTIONS` ⇒ `RECURRING`; resto ⇒ `EXTRAORDINARY`.
- `classification_confidence` = confianza de categoría (× 0.85 si no hay historial), 2 decimales.
- `UNUSUAL_EXPENSE`: solo transacciones de los 30 días previos a `ctx.now`; severidad
  `min(1, ratio / 6)`.

### 5.3 Resumen — `summary.py`

`summarize_month(ctx, transactions, budgets, rates, period, currency="USD", source=None)
-> EngineResult[MonthlySummary]`:
- Transacciones del mes (hora local del usuario); `TRANSFER` se excluye; sin tasa ⇒ excluida con aviso.
- Totales de ingresos y gastos, `by_category` (orden: total desc, categoría) con `budget_limit`
  convertido con la tasa del último día del mes, `by_nature`. Sin categoría ⇒ `OTHER` + aviso.
- `BUDGET_OVERRUN` por categoría con gasto > límite: severidad `min(1, 0.5 + (gasto/límite − 1))`.
- `source=None` ⇒ `ctx.user.regional.preferred_rate_source`.

### 5.4 PDF — `reports.py`

`generate_report(ctx, request, transactions, budgets, rates, output_dir: Path)
-> EngineResult[GeneratedReport]`: clasifica, resume y escribe
`output_dir/jomai_<tipo>_<periodo>_<fuente>.pdf` (reportlab `invariant=1` ⇒ reproducible).
- **Ejecutivo** (1 página): ingresos, gastos, balance, tasa de ahorro, 3 categorías principales,
  presupuestos excedidos, gasto por naturaleza, gráfico circular por categoría (si `include_charts`).
- **Detallado**: tabla por categoría (total, n.º, presupuesto, % usado), por comercio, y lista de
  transacciones (fecha, descripción, categoría, naturaleza, monto original, monto convertido).
- **Comparativo**: periodo + `compare_with_months` anteriores; tabla categoría × mes, variación % del
  último mes vs el anterior; gráfico de barras de gasto total por mes.
- Todos indican la fuente de tasa y la moneda. Textos en español.

## 6. Datos simulados y pruebas

`tests/mocks/factories.py` (funciones nuevas, sin tocar las existentes): `make_exchange_rates()`,
`make_finance_history(user)` (sep–nov 2026 en USD/VES/EUR, con transferencia, ingreso, gasto inusual) y
`make_budgets(user)`. Pruebas en `tests/engines/test_finance_*.py`; textos del PDF verificados con
`pypdf` (dependencia solo de desarrollo). Demo: `scripts/demo_motor3_finanzas.py` → `reports_out/`.

## 7. Decisiones tomadas por Claude (revisables)

Diccionario de reglas, umbrales (±5 %, 3 × mediana, 6 meses, 30 días), confianzas, severidades,
nombres de archivo y maquetación de los PDFs.
