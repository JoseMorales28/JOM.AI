# Motor 4 (5a) — Señales y alertas de velas · Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Indicadores, detección de los 6 patrones de velas y alertas `TradeAlert` confirmadas (pocas y fiables), con señal `TRADE_ALERT`.

**Architecture:** `engines/market/` con `indicators.py` (listas alineadas, Python puro), `patterns.py` (reglas fijas), `rules.py` (umbrales personalizables) y `alerts.py` (vela de confirmación + confianza). Funciones puras `EngineResult[T]`.

**Tech Stack:** Python 3.11+, Pydantic v2, pytest. Sin dependencias nuevas.

**Spec:** `docs/superpowers/specs/2026-12-02-motor4-velas-design.md` (§5–§8; §9 es 5b y no se implementa aquí).

## Global Constraints

- `engine=EngineName.MARKET`; señales con `make_signal`, ids con `stable_id` (`engines/_common.py`).
- Parámetros: RSI 14 (Wilder), ATR 14 (Wilder), SMA 10/20, EMA 9/21 (semilla SMA, α = 2/(n+1)), volumen / media de los 20 **anteriores**.
- Umbrales por defecto: doji `b ≤ 0.10·r`; RSI 35/65; volumen 1.5; soporte 0.5·ATR; confianza mínima 0.6; `confidence = 0.4·strength + 0.6·(cumplidas_opcionales/4)`; `strength` y `confidence` a 4 decimales; RSI del snapshot a 2.
- Las reglas geométricas y la tendencia previa no son configurables; solo `SignalThresholds`.
- Docs y textos en español. `pytest -q` en verde antes de cada commit.

## Review Focus

1. Velas sin volumen (forex): sin errores; `volume_ratio=None` y `volumen_alto` no cumplida → prueba en Task 3.
2. Serie demasiado corta (10 velas): sin errores, sin patrones con tendencia, warning → prueba en Task 2.
3. Vela plana (`high == low`): sin división por cero, no es doji ni martillo → prueba en Task 2.
4. Entrada desordenada o mezclada (otro símbolo, timeframe o fechas no crecientes): `ValueError` → prueba en Task 3.
5. Dos patrones de la misma dirección confirmados en la misma vela: una sola alerta → prueba en Task 3 (escenario `hammer_engulfing`).

---

### Task 1: Indicadores

**Files:** Create `src/jomai/engines/market/indicators.py`, `tests/engines/test_market_indicators.py`.

**Interfaces — Produces** (todas devuelven `list[float | None]` de la misma longitud que la entrada):
`sma(values: list[float], n: int)`, `ema(values: list[float], n: int)`, `rsi(closes: list[float], n: int = 14)` (primer valor en el índice `n`), `atr(candles: list[Candle], n: int = 14)` (primer valor en `n − 1`; TR de la vela 0 = high − low), `volume_ratio(volumes: list[float], n: int = 20)`; y `snapshot(candles: list[Candle], i: int) -> IndicatorSnapshot` (rsi 2 decimales, sma_fast=SMA10, sma_slow=SMA20, ema_fast=EMA9, ema_slow=EMA21, volume_ratio).

- [ ] **Step 1: Write the failing tests**

```python
def test_sma_and_ema():
    assert sma([1, 2, 3, 4, 5], 3) == [None, None, 2.0, 3.0, 4.0]
    assert ema([1, 2, 3, 4, 5], 3) == [None, None, 2.0, 3.0, 4.0]
    assert ema([2, 4, 6, 10], 2) == [None, 3.0, 5.0, pytest.approx(25 / 3)]

def test_rsi_wilder():
    assert rsi([1, 2, 1, 2], 2) == [None, None, 50.0, 75.0]
    assert rsi([1, 2, 3, 4], 2)[-1] == 100.0 and rsi([4, 3, 2, 1], 2)[-1] == 0.0

def test_atr_wilder():   # velas (o, h, l, c): (10,11,9,10) (10,12,10,11) (11,15,11,14)
    assert atr(_candles([(10, 11, 9, 10), (10, 12, 10, 11), (11, 15, 11, 14)]), 2) == [None, 2.0, 3.0]

def test_volume_ratio():
    assert volume_ratio([10, 10, 30], 2) == [None, None, 3.0]
    assert volume_ratio([0, 0, 5], 2) == [None, None, None]   # media 0 (forex): None

def test_snapshot_shapes():   # sobre f.make_candles(): el último índice tiene todo; el 5 solo parcial
    full = snapshot(f.make_candles(), 29)
    assert None not in (full.rsi, full.sma_fast, full.sma_slow, full.ema_fast, full.ema_slow, full.volume_ratio)
    assert full.volume_ratio > 1.5 and full.rsi < 35
    assert snapshot(f.make_candles(), 5).sma_fast is None
```
(`_candles` = helper del test que crea velas BTC D1 consecutivas desde tuplas `(o, h, l, c)`, volumen 1.)

- [ ] **Step 2:** `pytest tests/engines/test_market_indicators.py -q` → FAIL (módulo inexistente).
- [ ] **Step 3:** Implementa las funciones del Interfaces en `indicators.py` (Python puro, O(n), sin estado global). RSI: sin pérdidas → 100, sin ganancias → 0, y si no hay ni ganancias ni pérdidas (serie plana) → 50 (añade `assert rsi([3, 3, 3], 2)[-1] == 50.0` al test).
- [ ] **Step 4:** `pytest -q` → PASS.
- [ ] **Step 5: Commit** — `Motor 4: indicadores RSI, SMA, EMA, ATR y volumen`.

### Task 2: Patrones y escenarios simulados

**Files:** Create `src/jomai/engines/market/patterns.py`, `tests/engines/test_market_patterns.py`; Modify `tests/mocks/factories.py`.

**Interfaces:**
- Consumes: `sma`, `indicators` de Task 1.
- Produces: `detect_patterns(ctx: DailyContext, candles: list[Candle]) -> EngineResult[list[PatternDetection]]`; helper `find_patterns(candles: list[Candle]) -> tuple[list[tuple[int, int, PatternDetection]], list[str]]` (índice de primera y última vela, detección; warnings) que usará Task 3. `make_candle_scenarios() -> dict[str, list[Candle]]` con las claves de spec §7 más `hammer_engulfing` (una vela que es a la vez martillo y envolvente alcista, confirmada y con volumen alto).

- [ ] **Step 1: Write the failing tests**

```python
def test_hammer_in_make_candles(ctx):
    [d] = detect_patterns(ctx, f.make_candles()).data
    assert (d.pattern, d.bias, d.strength) == (CandlePattern.HAMMER, SignalDirection.BUY, 1.0)
    assert d.candle_times == [f.make_candles()[-1].open_time]

@pytest.mark.parametrize("key, pattern, bias", [
    ("hammer_confirmed", CandlePattern.HAMMER, SignalDirection.BUY),
    ("bearish_engulfing", CandlePattern.BEARISH_ENGULFING, SignalDirection.SELL),
    ("morning_star", CandlePattern.MORNING_STAR, SignalDirection.BUY),
    ("evening_star", CandlePattern.EVENING_STAR, SignalDirection.SELL),
    ("doji", CandlePattern.DOJI, SignalDirection.NEUTRAL),
])
def test_scenario_patterns(ctx, key, pattern, bias):
    found = [(d.pattern, d.bias) for d in detect_patterns(ctx, f.make_candle_scenarios()[key]).data]
    assert (pattern, bias) in found

def test_star_has_three_candles(ctx): ...        # MORNING_STAR → len(candle_times) == 3
def test_hammer_in_uptrend_not_detected(ctx): ... # ningún HAMMER en "hammer_in_uptrend"
def test_doji_is_not_also_hammer(ctx): ...       # en "doji", la vela doji no aparece como HAMMER
def test_hammer_engulfing_both_detected(ctx): ...# misma última vela: HAMMER y BULLISH_ENGULFING
def test_short_series_warns(ctx): ...            # make_candles()[-10:] → sin HAMMER, warnings no vacíos
def test_flat_candle(ctx): ...                   # vela con open=high=low=close al final → sin excepción, no DOJI ni HAMMER en esa vela
def test_strength_bounds_and_order(ctx): ...     # en todos los escenarios: 0.5 ≤ strength ≤ 1; detecciones ordenadas por su última vela
```

- [ ] **Step 2:** `pytest tests/engines/test_market_patterns.py -q` → FAIL.
- [ ] **Step 3:** Implementa reglas, tendencia previa y fuerza exactamente como spec §6.2; los escenarios con precios BTC D1 deterministas (≥ 30 velas, `start = 2026-11-01 UTC`).
- [ ] **Step 4:** `pytest -q` → PASS (también `test_models` sigue viendo `make_candles()` de 30 velas).
- [ ] **Step 5: Commit** — `Motor 4: detección de patrones de velas y escenarios simulados`.

### Task 3: Alertas confirmadas

**Files:** Create `src/jomai/engines/market/rules.py`, `src/jomai/engines/market/alerts.py`, `tests/engines/test_market_alerts.py`; Modify `src/jomai/core/models/market.py` (campo `unmet_confirmations` de spec §5), `src/jomai/engines/market/__init__.py`.

**Interfaces:**
- Consumes: `find_patterns`, `snapshot`, `ema`, `atr`, `rsi`, `volume_ratio`.
- Produces: `SignalThresholds` (dataclass frozen, campos de spec §6.4); `generate_trade_alerts(ctx, item: WatchlistItem, candles: list[Candle], *, latest_only: bool = True, thresholds: SignalThresholds | None = None) -> EngineResult[list[TradeAlert]]`. `market/__init__.py` exporta `detect_patterns`, `generate_trade_alerts`, `SignalThresholds`.

- [ ] **Step 1: Write the failing tests** — fixture `item = WatchlistItem(user_id=user.id, asset=f.make_btc())` (símbolo BTC).

```python
def test_confirmed_hammer_alert(ctx, item):
    candles = f.make_candle_scenarios()["hammer_confirmed"]
    res = generate_trade_alerts(ctx, item, candles)
    [alert] = res.data
    assert (alert.direction, alert.pattern.pattern, alert.status) == (SignalDirection.BUY, CandlePattern.HAMMER, ApprovalStatus.PENDING)
    assert alert.confirmations[0] == "vela_confirmacion" and "volumen_alto" in alert.confirmations
    assert alert.confidence >= 0.6 and alert.price_at_signal == candles[-1].close
    assert set(alert.confirmations).isdisjoint(alert.unmet_confirmations)
    assert len(alert.confirmations) + len(alert.unmet_confirmations) == 5
    [sig] = res.signals
    assert (sig.type, sig.severity, sig.related_entity_ids) == (SignalType.TRADE_ALERT, alert.confidence, [alert.id])

@pytest.mark.parametrize("key", ["hammer_unconfirmed", "hammer_weak", "doji", "hammer_in_uptrend"])
def test_no_alert(ctx, item, key): ...            # data == [] y signals == []
@pytest.mark.parametrize("key, direction", [("bearish_engulfing", "sell"), ("morning_star", "buy"), ("evening_star", "sell")])
def test_alert_direction(ctx, item, key, direction): ...   # una alerta con esa dirección
def test_single_alert_per_direction(ctx, item): ... # "hammer_engulfing" → 1 alerta, la de mayor confianza
def test_history_mode(ctx, item): ...             # hammer_confirmed + 1 vela más: latest_only → []; latest_only=False → 1 alerta y signals == []
def test_deterministic(ctx, item): ...            # dos llamadas iguales → mismos ids, confianzas y señales
def test_alerts_disabled(ctx, item): ...          # alerts_enabled=False → [], sin señales, warnings
def test_invalid_input(ctx, item): ...            # otro símbolo en la serie / fechas repetidas / item de ETH → ValueError
def test_zero_volume(ctx, item): ...              # hammer_confirmed con volume=0 y SignalThresholds(min_confidence=0) → alerta con "volumen_alto" en unmet
def test_custom_threshold(ctx, item): ...         # SignalThresholds(volume_ratio_min=100, min_confidence=0) → "volumen_alto" en unmet
def test_trade_alert_default_unmet(): ...         # TradeAlert sin unmet_confirmations → []
```

- [ ] **Step 2:** `pytest tests/engines/test_market_alerts.py -q` → FAIL.
- [ ] **Step 3:** Implementa según spec §6.3–§6.4: candidatos BUY/SELL, confirmación en la vela siguiente, tabla de confirmaciones en su orden, confianza, una alerta por dirección y vela, `latest_only`, señales, validaciones y warnings (`alerts_enabled`, timeframe fuera de `item.timeframes`). Id: `stable_id("trade_alert", ctx.user.id, symbol, timeframe, pattern, confirmación.open_time.isoformat())`.
- [ ] **Step 4:** `pytest -q` → PASS; `ruff check src/jomai/engines/market tests/engines/test_market_*.py` sin avisos.
- [ ] **Step 5: Commit** — `Motor 4: alertas confirmadas TradeAlert y señal TRADE_ALERT`.

### Task 4: Demo y documentación

**Files:** Create `scripts/demo_motor4_velas.py`; Modify `CLAUDE.md`, `README.md`, `docs/ARQUITECTURA.md`.

- [ ] **Step 1:** Demo (mismo estilo que las demás: `sys.path`, `title()`): por cada escenario, patrones detectados (nombre, sesgo, fuerza) y alertas (dirección, confianza, confirmaciones cumplidas / no cumplidas, precio); al final, una línea con el tiempo de calcular los indicadores sobre 10 000 velas sintéticas.
- [ ] **Step 2:** `CLAUDE.md` y `README.md`: Paso 4 → ✅ Aprobado; Paso 5 → «Motor 4 — Velas: 5a señales y alertas (🔍 En revisión) · 5b coach (⏳)»; README añade la línea de la demo del Motor 4. `ARQUITECTURA.md`: fila del Motor 4 con `TradeAlert.unmet_confirmations` y `SignalThresholds`.
- [ ] **Step 3:** `pytest -q` → PASS; `python scripts/demo_motor4_velas.py` muestra alertas en `hammer_confirmed`, `bearish_engulfing`, `morning_star`, `evening_star`, `hammer_engulfing` y ninguna en el resto.
- [ ] **Step 4: Commit** — `Motor 4: demo de señales y documentación`; push a `fase1/paso5-velas-senales` y PR contra `main` («Fase 1 · Paso 5a: Motor 4 — señales y alertas de velas»).
