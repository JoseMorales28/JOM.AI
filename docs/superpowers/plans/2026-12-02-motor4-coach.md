# Motor 4 (5b) — Coach de trading · Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Evaluar cada operación del usuario frente a la teoría de velas, separar su error del ruido del mercado, recalcular su perfil desde el historial y darle feedback con sus propias notas.

**Architecture:** `engines/market/outcome.py` (objetivo/stop por ATR) y `engines/market/coach.py` (evaluación, perfil, recurrencia, feedback, `run_coach`). `alerts.py` expone `assess_patterns` sin cambiar su comportamiento. Funciones puras, sin señales.

**Tech Stack:** Python 3.11+, Pydantic v2, pytest. Sin dependencias nuevas.

**Spec:** `docs/superpowers/specs/2026-12-02-motor4-coach-design.md` (y §6 de `2026-12-02-motor4-velas-design.md` para patrones y confirmaciones).

## Global Constraints

- `engine=EngineName.MARKET`; el coach devuelve `signals=[]`. Ids con `stable_id` (`engines/_common.py`).
- Pesos de error: SIN_PATRON 0.8, CONTRA_PATRON 1.0, SIN_CONFIRMACION 0.75, PATRON_DEBIL 0.5, ENTRADA_TARDIA 0.3.
- Resultado: ATR14 de la vela de entrada, objetivo +1.5·ATR, stop −1·ATR, 5 velas, empate → stop.
- Contexto: patrón no doji con última vela en `[e − 6, e]`; alerta «existía» solo si `k < e`; tardía si `e − k > 2`.
- Perfil: precisión inicial 0.5, `p += f·(puntuación − p)` a 4 decimales con puntuación 1 sin error y `(1 − magnitud)·p` con error (ver spec §6.3), `f ∈ [0.1, 0.3]` (0.15 por defecto); las esperas no la mueven.
- Recurrencia: ≥ 3 en las últimas 20 operaciones BUY/SELL; SIN_CONFIRMACION → volumen × 1.15; SIN_PATRON o PATRON_DEBIL → confianza mínima + 0.05 (tope 0.8).
- La evaluación usa `SignalThresholds()` por defecto. Textos de feedback en español (plantillas del spec §6.5).
- Las 190 pruebas existentes siguen en verde. `pytest -q` antes de cada commit.

## Review Focus

1. Acción fuera del rango de velas o de otro símbolo/temporalidad: se ignora con warning, sin error → prueba en Task 3.
2. Entrada en la última vela (sin velas posteriores): resultado `PENDING`, nunca excepción → prueba en Task 2.
3. Corrección de una acción inexistente o dos correcciones para la misma acción (gana la más reciente) → prueba en Task 3.
4. Historial vacío: perfil con precisión 0.5, sin errores, umbrales por defecto → prueba en Task 4.
5. BUY/SELL sin precio: el modelo lo rechaza (`ValidationError`) → prueba en Task 1.

---

### Task 1: Modelos del coach

**Files:** Modify `src/jomai/core/models/market.py`, `src/jomai/core/models/__init__.py`; Test `tests/core/test_models.py`.

**Interfaces — Produces:** exactamente los enums y modelos del spec §5 (`TradeDecision`, `TradeErrorCode`, `TradeOutcome`, `ErrorAttribution`, `FeedbackLevel`, `UserTradeAction`, `TradeEvaluation`, `EvaluationCorrection`, `TradingNote`, `RecurrentError`, `TraderProfile`, `CoachFeedback`, `CoachReport`), exportados desde `jomai.core.models`.

- [ ] **Step 1: Write the failing test** — `test_coach_models` en `tests/core/test_models.py`:

```python
def test_coach_models():
    import jomai.core.models as m
    uid, t = f.make_user().id, f.make_candles()[-1].open_time
    buy = m.UserTradeAction(user_id=uid, symbol="BTC", timeframe=m.Timeframe.D1,
                            decision=m.TradeDecision.BUY, executed_at=t, price=100.0)
    assert buy.alert_id is None
    m.UserTradeAction(user_id=uid, symbol="BTC", timeframe=m.Timeframe.D1,
                      decision=m.TradeDecision.WAIT, executed_at=t)          # espera sin precio: válida
    with pytest.raises(ValidationError):                                       # compra sin precio
        m.UserTradeAction(user_id=uid, symbol="BTC", timeframe=m.Timeframe.D1,
                          decision=m.TradeDecision.SELL, executed_at=t)
    with pytest.raises(ValidationError):                                       # quitar y reasignar a la vez
        m.EvaluationCorrection(user_id=uid, action_id=buy.id, remove_error=True,
                               error_code=m.TradeErrorCode.NO_PATTERN)
    with pytest.raises(ValidationError):                                       # corrección vacía
        m.EvaluationCorrection(user_id=uid, action_id=buy.id)
    assert m.TradeErrorCode.NO_CONFIRMATION.value == "ERR_SIN_CONFIRMACION"
    with pytest.raises(ValidationError):
        m.TraderProfile(user_id=uid, precision_index=0.5, learning_factor=0.5, trades_evaluated=0,
                        errors=[], volume_ratio_min=1.5, min_confidence=0.6)
```

- [ ] **Step 2:** `pytest tests/core/test_models.py::test_coach_models -q` → FAIL.
- [ ] **Step 3:** Añade los modelos del spec §5 en `market.py` con sus validadores (precio obligatorio salvo WAIT; corrección con al menos un cambio y sin `remove_error` + `error_code`).
- [ ] **Step 4:** `pytest -q` → PASS.
- [ ] **Step 5: Commit** — `Motor 4: modelos del coach de trading`.

### Task 2: Resultado por ATR y `assess_patterns`

**Files:** Create `src/jomai/engines/market/outcome.py`, `tests/engines/test_market_outcome.py`; Modify `src/jomai/engines/market/alerts.py`.

**Interfaces — Produces:**
- `trade_outcome(candles: list[Candle], entry_index: int, direction: SignalDirection, entry_price: float) -> TradeOutcome`.
- En `alerts.py`: `@dataclass(frozen=True) class PatternAssessment` con `first: int`, `last: int`, `detection: PatternDetection`, `confirmation_index: int | None`, `met: list[str]`, `unmet: list[str]`, `confidence: float | None`, `confirmed: bool`, `alerted: bool`; `assess_patterns(candles: list[Candle], thresholds: SignalThresholds | None = None) -> tuple[list[PatternAssessment], list[str]]` (solo patrones BUY/SELL; `confirmation_index=None`, listas vacías y `confidence=None` si la vela siguiente no existe); y `alert_id(user_id: uuid.UUID, assessment: PatternAssessment, candles: list[Candle]) -> uuid.UUID`. `generate_trade_alerts` los usa.

- [ ] **Step 1: Write the failing tests** — helper `_flat(n)`: `n` velas BTC D1 con o=c=100, h=101, l=99 (ATR = 2), y `_with(candles, (h, l, c))` que añade velas tras ellas.

```python
def test_success_and_failure():
    base = _flat(20)                                   # entrada en el índice 19 a 100 → objetivo 103, stop 98
    assert trade_outcome(_with(base, (103.5, 99.5, 101)), 19, SignalDirection.BUY, 100) == TradeOutcome.SUCCESS
    assert trade_outcome(_with(base, (100.5, 97.5, 98)), 19, SignalDirection.BUY, 100) == TradeOutcome.FAILURE
    assert trade_outcome(_with(base, (103.5, 97.5, 100)), 19, SignalDirection.BUY, 100) == TradeOutcome.FAILURE  # ambos → stop

def test_sell_is_mirrored():   # SELL a 100: objetivo 97, stop 102
    assert trade_outcome(_with(_flat(20), (100.5, 96.5, 97)), 19, SignalDirection.SELL, 100) == TradeOutcome.SUCCESS

def test_neutral_and_pending():
    quiet = [(101, 99, 100)] * 5
    assert trade_outcome(_with(_flat(20), *quiet), 19, SignalDirection.BUY, 100) == TradeOutcome.NEUTRAL
    assert trade_outcome(_with(_flat(20), *quiet[:3]), 19, SignalDirection.BUY, 100) == TradeOutcome.PENDING
    assert trade_outcome(_flat(20), 19, SignalDirection.BUY, 100) == TradeOutcome.PENDING      # entrada en la última vela
    assert trade_outcome(_with(_flat(5), *quiet), 4, SignalDirection.BUY, 100) == TradeOutcome.PENDING  # sin ATR

def test_assess_patterns_matches_alerts(ctx, item):  # en cada escenario de 5a: los alerted coinciden con generate_trade_alerts(latest_only=False)
    ...  # mismos patrones y mismos ids (alert_id) que las alertas emitidas
```

- [ ] **Step 2:** `pytest tests/engines/test_market_outcome.py -q` → FAIL.
- [ ] **Step 3:** Implementa `trade_outcome` (spec §6.1) y extrae `assess_patterns`/`alert_id` de la lógica actual de `generate_trade_alerts`, que pasa a construir sus alertas a partir de ellos.
- [ ] **Step 4:** `pytest -q` → PASS (incluidas las 17 pruebas de `test_market_alerts.py` sin tocarlas).
- [ ] **Step 5: Commit** — `Motor 4: resultado por ATR y evaluación reutilizable de patrones`.

### Task 3: Evaluación de operaciones

**Files:** Create `src/jomai/engines/market/coach.py`, `tests/engines/test_market_coach.py`.

**Interfaces:**
- Consumes: `assess_patterns`, `alert_id`, `trade_outcome`, `atr`.
- Produces: `evaluate_trades(ctx, item: WatchlistItem, candles: list[Candle], actions: list[UserTradeAction], corrections: Sequence[EvaluationCorrection] = ()) -> EngineResult[list[TradeEvaluation]]` (orden de `executed_at`, empate id); constante `ERROR_WEIGHTS: dict[TradeErrorCode, float]`.

- [ ] **Step 1: Write the failing tests** — sobre los escenarios de 5a extendidos con velas posteriores. Helper `_extend(candles, *moves)` (cada `move` = % de cierre; sombras de 0,3 %) y `_act(decision, candles, i, price=None)` que crea la acción a las 12:00 UTC de la vela `i` (precio por defecto = cierre de la vela). En `hammer_confirmed` el martillo es la vela 28 y la confirmación la 29.

```python
def test_error_catalog(ctx, item):
    c = _extend(f.make_candle_scenarios()["hammer_confirmed"], 0.01, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01)
    cases = {28: TradeErrorCode.NO_CONFIRMATION, 29: TradeErrorCode.NO_CONFIRMATION,
             30: None, 31: None, 32: TradeErrorCode.LATE_ENTRY}
    for i, code in cases.items():
        [ev] = evaluate_trades(ctx, item, c, [_act(TradeDecision.BUY, c, i)]).data
        assert ev.error_code == code, i
    [ev] = evaluate_trades(ctx, item, c, [_act(TradeDecision.SELL, c, 30)]).data
    assert (ev.error_code, ev.error_magnitude, ev.attribution) == (TradeErrorCode.AGAINST_PATTERN, 1.0, ErrorAttribution.USER)
    [ev] = evaluate_trades(ctx, item, c, [_act(TradeDecision.BUY, c, 30)]).data
    assert (ev.candles_after_confirmation, ev.expected_decision, ev.alert_id is not None) == (1, TradeDecision.BUY, True)

def test_no_pattern(ctx, item): ...            # "hammer_in_uptrend" + 3 velas, BUY en la vela 31 → NO_PATTERN 0.8
def test_weak_pattern(ctx, item): ...          # "hammer_weak" + 2 velas, BUY en la 30 → WEAK_PATTERN 0.5, rules_unmet no vacío
def test_failed_confirmation(ctx, item): ...   # "hammer_unconfirmed" + vela bajista (-1 %) + 1 vela, BUY en la 31 → NO_CONFIRMATION
def test_market_error(ctx, item): ...          # hammer_confirmed + velas que caen bajo el stop; BUY en la 30 → error None, outcome FAILURE, attribution MARKET
def test_anomalous_volatility(ctx, item): ...  # igual pero con la vela 30 de rango 10× (con 5× el ATR de Wilder solo sube ~1,29×) → anomalous_volatility True
def test_missed_opportunity(ctx, item): ...    # hammer_confirmed + subidas de +2 %; WAIT en la 30 → sin error, outcome SUCCESS, missed_opportunity True
def test_wait_without_alert(ctx, item): ...    # WAIT en "hammer_in_uptrend" → outcome None, attribution NONE
def test_corrections(ctx, item): ...           # SIN_CONFIRMACION en la 28: remove_error → error None, magnitud 0, corrected; error_code=LATE_ENTRY → 0.3; dos correcciones → gana la de created_at más reciente; outcome=SUCCESS se respeta
def test_unknown_correction_and_foreign_action_warn(ctx, item): ...  # corrección de acción inexistente y acción de ETH / fuera del rango → ignoradas con warnings
def test_deterministic_ids(ctx, item): ...     # id == stable_id("trade_eval", action.id); dos llamadas iguales → mismo model_dump()
```

- [ ] **Step 2:** `pytest tests/engines/test_market_coach.py -q` → FAIL.
- [ ] **Step 3:** Implementa `evaluate_trades` según spec §6.2 (pasos 1–7). Duración de cada `Timeframe`: 15 min, 1 h, 4 h, 1 d, 1 semana.
- [ ] **Step 4:** `pytest -q` → PASS.
- [ ] **Step 5: Commit** — `Motor 4: evaluación de operaciones con error dual`.

### Task 4: Perfil, recurrencia y umbrales personalizados

**Files:** Modify `src/jomai/engines/market/coach.py`, `tests/engines/test_market_coach.py`.

**Interfaces — Produces:** `build_trader_profile(ctx, evaluations: list[TradeEvaluation], learning_factor: float = 0.15) -> EngineResult[TraderProfile]`; `thresholds_for(profile: TraderProfile) -> SignalThresholds`; helper interno `_recent_frequency(evaluations, upto_index) -> dict[TradeErrorCode, int]` (últimas 20 BUY/SELL hasta ese índice) que reutiliza Task 5. Helper de test `_ev(decision, magnitude, code, day)` que construye `TradeEvaluation` directamente.

- [ ] **Step 1: Write the failing tests**

```python
def test_precision_fold(ctx):
    evs = [_ev(BUY, 0.75, NO_CONFIRMATION, 1), _ev(BUY, 0, None, 2), _ev(SELL, 1.0, AGAINST_PATTERN, 3)]
    assert build_trader_profile(ctx, evs).data.precision_index == 0.4616   # 0.5 → 0.4625 → 0.5431 → 0.4616

def test_error_never_raises_precision(ctx): ...  # partiendo de varias precisiones, añadir una evaluación con error nunca la sube; las esperas no la cambian
def test_empty_history(ctx): ...                 # precisión 0.5, errors [], volume_ratio_min 1.5, min_confidence 0.6
def test_recurrent_no_confirmation(ctx): ...     # 3× NO_CONFIRMATION → is_recurrent, volume_ratio_min == pytest.approx(1.725), min_confidence 0.6
def test_recurrent_no_pattern(ctx): ...          # 3× NO_PATTERN (o WEAK_PATTERN) → min_confidence 0.65; ambos códigos → sigue 0.65
def test_window_of_20(ctx): ...                  # 3× NO_CONFIRMATION y luego 20 sin error → no recurrente, volumen 1.5
def test_invalid_learning_factor(ctx): ...       # learning_factor=0.05 → ValueError
def test_personalized_thresholds_block_alert(ctx, item):
    # morning_star con la vela 29 a volumen 1600 (ratio 1.6): por defecto alerta (confianza ~0.78);
    # con thresholds_for(perfil con volumen 1.725 y confianza 0.65) ya no alerta.
    ...
```

- [ ] **Step 2:** `pytest tests/engines/test_market_coach.py -q -k "precision or recurrent or window or empty or learning or personalized"` → FAIL.
- [ ] **Step 3:** Implementa según spec §6.3–§6.4.
- [ ] **Step 4:** `pytest -q` → PASS.
- [ ] **Step 5: Commit** — `Motor 4: perfil del trader y umbrales personalizados`.

### Task 5: Feedback, `run_coach` e historial simulado

**Files:** Modify `src/jomai/engines/market/coach.py`, `src/jomai/engines/market/__init__.py`, `tests/mocks/factories.py`, `tests/engines/test_market_coach.py`.

**Interfaces — Produces:** `run_coach(ctx, item, candles, actions, corrections=(), notes: Sequence[TradingNote] = (), learning_factor: float = 0.15) -> EngineResult[CoachReport]`; `market/__init__.py` exporta además `evaluate_trades`, `build_trader_profile`, `thresholds_for`, `run_coach`, `trade_outcome`. Factories: `make_coach_candles() -> list[Candle]` y `make_trading_history(user: User, candles: list[Candle]) -> tuple[list[UserTradeAction], list[EvaluationCorrection], list[TradingNote]]`.

- [ ] **Step 1: Write the failing tests**

```python
def test_history_covers_catalog(ctx, user, item):
    candles = f.make_coach_candles()
    actions, corrections, notes = f.make_trading_history(user, candles)
    report = run_coach(ctx, item, candles, actions, corrections, notes).data
    codes = [e.error_code for e in report.evaluations]
    assert set(TradeErrorCode) <= set(codes) and codes.count(TradeErrorCode.NO_CONFIRMATION) >= 3
    assert any(e.attribution == ErrorAttribution.MARKET for e in report.evaluations)
    assert any(e.missed_opportunity for e in report.evaluations) and any(e.corrected for e in report.evaluations)
    assert any(e.outcome == TradeOutcome.SUCCESS and e.error_code is None for e in report.evaluations)
    assert len(report.feedback) == len(report.evaluations)
    assert [fb.action_id for fb in report.feedback] == [e.action_id for e in report.evaluations]

def test_feedback_levels(ctx, user, item): ...   # POSITIVE en la entrada correcta con éxito; INFO con «No cuenta en tu contra» en la de mercado; WARNING en el primer error
def test_historical_warning_quotes_note(ctx, user, item):
    # el 3.er NO_CONFIRMATION → HISTORICAL_WARNING, mensaje con «Has repetido este error 3 veces»,
    # «Tu nota del dd/mm» y el texto de la nota; user_note == la nota más reciente de ese código;
    # next_signal_adjustment == "Exigir volumen +15 % antes de notificarte una alerta."
    ...
def test_run_coach_no_signals_and_profile(ctx, user, item): ...  # signals == []; profile == build_trader_profile(...) de esas evaluaciones
```

- [ ] **Step 2:** `pytest tests/engines/test_market_coach.py -q -k "history or feedback or historical or run_coach"` → FAIL.
- [ ] **Step 3:** Implementa el feedback (plantillas del spec §6.5, nombres de patrón en español) y `run_coach`; construye la serie y el historial simulados (≥ 100 velas BTC D1 desde `2026-08-01 UTC`, deterministas) cubriendo lo que piden las pruebas.
- [ ] **Step 4:** `pytest -q` → PASS; `ruff check src/jomai/engines/market tests/engines/test_market_*.py` sin avisos.
- [ ] **Step 5: Commit** — `Motor 4: feedback del coach, run_coach e historial simulado`.

### Task 6: Demo y documentación

**Files:** Create `scripts/demo_motor4_coach.py`; Modify `CLAUDE.md`, `README.md`, `docs/ARQUITECTURA.md`.

- [ ] **Step 1:** Demo (estilo de las demás): cada operación del historial (fecha, decisión, precio) con su evaluación (código, peso, resultado, atribución) y feedback; al final el perfil (precisión, errores recurrentes, umbrales personalizados).
- [ ] **Step 2:** `CLAUDE.md`/`README.md`: Paso 5 → «5a ✅ Aprobado · 5b 🔍 En revisión (PR)»; README añade la línea de la demo del coach. `ARQUITECTURA.md`: fila del Motor 4 con `UserTradeAction`, `EvaluationCorrection`, `TradingNote` → `CoachReport` (sin señal nueva).
- [ ] **Step 3:** `pytest -q` → PASS; `python scripts/demo_motor4_coach.py` termina sin error y muestra al menos un aviso histórico con la nota del usuario.
- [ ] **Step 4: Commit** — `Motor 4: demo del coach y documentación`; push a `fase1/paso5-velas-coach` y PR contra `main` («Fase 1 · Paso 5b: Motor 4 — coach de trading»).
