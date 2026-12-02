# Diseño — Paso 5b · Motor 4: coach de trading

Estado: **aprobado por el usuario (2026-12-02)** · Rama: `fase1/paso5-velas-coach`

Continúa `2026-12-02-motor4-velas-design.md` (5a, ya fusionado) y su §9. Base de ideas: documento del
usuario «Arquitectura y Estructura de Datos — Algoritmo JomAI Candlesticks» (motor de error dual, ajuste
parcial acotado, feedback contextual).

## 1. Intención

Que JomAI aprenda de cómo opera el usuario: cada operación que registra (compra, venta o espera) se
compara con lo que dictaba la teoría de velas en ese momento; se separa su error del ruido del mercado;
su perfil (precisión, errores recurrentes) se ajusta poco a poco; y recibe feedback concreto que combina
la regla técnica, su historial y sus propias notas. Si un error se repite, sus próximas alertas se vuelven
más exigentes. El usuario puede corregir cualquier evaluación y su versión prevalece.

## 2. Objetivos, no-objetivos y anti-objetivos

**Objetivos**
- Resultado automático de una entrada: objetivo/stop por ATR (§6.1).
- Evaluación de **cualquier** operación registrada (decisión del usuario, opción B), con el catálogo de
  errores aprobado (§6.2) y atribución usuario / mercado.
- Perfil recalculado **desde el historial completo** en cada llamada (decisión del usuario, opción A).
- Correcciones del usuario (prevalecen) y notas propias citadas en el feedback.
- Umbrales personalizados (`SignalThresholds`) a partir de los errores recurrentes.

**No-objetivos**
- Leer operaciones de exchanges o brokers (Fase 2); calcular ganancias en dinero, comisiones o tamaño de
  posición; analizar salidas (solo se evalúa la entrada).
- Feedback redactado por IA (se usan plantillas en español).
- Valorar si el feedback fue útil (opción 3, descartada por el usuario).

**Anti-objetivos**
- Penalizar al usuario por una fluctuación del mercado cuando siguió la teoría.
- Que un error **suba** la precisión (incoherencia del documento original).
- Cambiar reglas geométricas de los patrones por aprendizaje (solo umbrales de confirmación).
- Mirar velas futuras para juzgar la decisión (solo para medir el resultado).
- Resultados no deterministas.

## 3. Restricciones

- Funciones puras `(ctx, ...) -> EngineResult[T]`, `engine=EngineName.MARKET`, ids con `stable_id`.
- Reutiliza `find_patterns`, indicadores y la evaluación de confirmaciones de 5a sin cambiar su
  comportamiento (las 190 pruebas existentes siguen en verde).
- El coach **no emite señales**: nada de lo que produce afecta a otros motores ni a terceros. Los umbrales
  personalizados solo cambian qué alertas recibe el propio usuario (se aplican sin aprobación, igual que
  el bloqueo de apps del Motor 2).

## 4. Enfoques considerados

| Decisión | Opciones | Elegida |
|---|---|---|
| Qué operaciones se evalúan | A) solo las que operan una alerta/patrón · **B) cualquier operación registrada** | **B** (usuario) |
| Cálculo del perfil | **A) recalcular desde el historial** · B) incremental · C) eventos con instantáneas | **A** (usuario) |
| Resultado de una entrada | **objetivo/stop por ATR** · % fijo · informado por el usuario | **ATR** + correcciones del usuario (usuario, 5a §9) |
| Feedback del usuario | **1) corregir la evaluación** · **2) notas propias** · 3) valorar el feedback | **1 y 2** (usuario) |
| Texto del feedback | **plantillas** · modelo de lenguaje | **plantillas** (Claude: Fase 1 sin IA generativa) |

## 5. Cambios de modelo (`core/models/market.py`, exportados desde `jomai.core.models`)

```python
class TradeDecision(StrEnum):
    BUY = "buy"; SELL = "sell"; WAIT = "wait"

class TradeErrorCode(StrEnum):                 # catálogo aprobado por el usuario
    NO_PATTERN = "ERR_SIN_PATRON"
    AGAINST_PATTERN = "ERR_CONTRA_PATRON"
    NO_CONFIRMATION = "ERR_SIN_CONFIRMACION"
    WEAK_PATTERN = "ERR_PATRON_DEBIL"
    LATE_ENTRY = "ERR_ENTRADA_TARDIA"

class TradeOutcome(StrEnum):
    SUCCESS = "success"        # tocó el objetivo antes que el stop
    FAILURE = "failure"        # tocó el stop primero
    NEUTRAL = "neutral"        # ninguno en la ventana
    PENDING = "pending"        # aún no hay velas suficientes

class ErrorAttribution(StrEnum):
    USER = "user"; MARKET = "market"; NONE = "none"

class FeedbackLevel(StrEnum):
    POSITIVE = "positive"; INFO = "info"; WARNING = "warning"
    HISTORICAL_WARNING = "historical_warning"

class UserTradeAction(UserOwned):              # lo que registra el usuario
    symbol: str
    timeframe: Timeframe
    decision: TradeDecision
    executed_at: AwareDatetime
    price: float | None = Field(default=None, gt=0)   # obligatorio salvo en WAIT (validador)
    alert_id: uuid.UUID | None = None                 # opcional: la alerta a la que responde

class TradeEvaluation(UserOwned):              # «registro_evaluacion» del documento
    action_id: uuid.UUID
    symbol: str
    timeframe: Timeframe
    decision: TradeDecision
    pattern: PatternDetection | None           # patrón de contexto (si lo había)
    alert_id: uuid.UUID | None                 # alerta de JomAI para ese patrón (si la hubo)
    rules_met: list[str]                       # confirmaciones cumplidas del patrón
    rules_unmet: list[str]
    expected_decision: TradeDecision           # lo que dictaba la teoría
    candles_after_confirmation: int | None     # velas entre la confirmación y la entrada
    error_code: TradeErrorCode | None
    error_magnitude: float = Field(ge=0, le=1)
    outcome: TradeOutcome | None               # None en una espera sin alerta
    attribution: ErrorAttribution
    anomalous_volatility: bool
    missed_opportunity: bool                   # espera ante una alerta que habría funcionado
    corrected: bool                            # el usuario corrigió esta evaluación

class EvaluationCorrection(UserOwned):         # opción 1 del usuario
    action_id: uuid.UUID
    remove_error: bool = False                 # «no fue mi error»
    error_code: TradeErrorCode | None = None   # o reasignar a otro código
    outcome: TradeOutcome | None = None        # o corregir el resultado
    comment: str | None = Field(default=None, max_length=500)
    # validador: remove_error y error_code no pueden ir juntos; al menos un cambio

class TradingNote(UserOwned):                  # opción 2 del usuario
    error_code: TradeErrorCode
    text: str = Field(min_length=1, max_length=280)

class RecurrentError(JomModel):
    code: TradeErrorCode
    frequency: int = Field(ge=1)               # en la ventana reciente (§6.4)
    is_recurrent: bool                         # frequency ≥ 3

class TraderProfile(JomModel):
    user_id: uuid.UUID
    precision_index: Score
    learning_factor: float = Field(ge=0.1, le=0.3)
    trades_evaluated: int = Field(ge=0)
    errors: list[RecurrentError]               # frecuencia desc, luego orden del enum
    volume_ratio_min: float                    # umbrales personalizados para sus alertas
    min_confidence: float

class CoachFeedback(JomModel):                 # «salida_feedback_jomai»
    action_id: uuid.UUID
    level: FeedbackLevel
    message: str
    user_note: TradingNote | None              # la nota citada, si la hay
    next_signal_adjustment: str | None

class CoachReport(JomModel):
    evaluations: list[TradeEvaluation]         # orden cronológico de executed_at
    profile: TraderProfile
    feedback: list[CoachFeedback]              # una por evaluación, mismo orden
```

## 6. Diseño del motor (`src/jomai/engines/market/`)

Módulos nuevos: `outcome.py` (§6.1), `coach.py` (§6.2–6.5). Cambio interno en `alerts.py`: se extrae
`assess_patterns(candles, thresholds) -> list[PatternAssessment]` (dataclass interna con primera/última
vela, detección, índice de la vela de confirmación, cumplidas, no cumplidas, confianza y si alerta), que
`generate_trade_alerts` pasa a usar **sin cambiar su comportamiento**. El índice de confirmación es `None`
si esa vela aún no existe; el id de alerta se calcula con la misma función que usa `generate_trade_alerts`,
para que `TradeEvaluation.alert_id` coincida con el de la alerta emitida.

### 6.1 Resultado de una entrada — `outcome.py`

`trade_outcome(candles, entry_index, direction, entry_price) -> TradeOutcome`
- ATR14 de la vela de entrada; objetivo `entrada + 1.5·ATR`, stop `entrada − 1·ATR` (SELL en espejo).
- Se recorren las **5 velas siguientes** a la vela de entrada. Si una vela toca objetivo y stop a la vez,
  cuenta el **stop** (criterio conservador: no se conoce el orden intradía).
- Ninguno en 5 velas → `NEUTRAL`; menos de 5 velas disponibles y ninguno tocado → `PENDING`;
  ATR sin datos → `PENDING`.

### 6.2 Evaluación de una operación — `coach.py`

`evaluate_trades(ctx, item, candles, actions, corrections=()) -> EngineResult[list[TradeEvaluation]]`
(una serie de un símbolo y temporalidad; mismas validaciones que `generate_trade_alerts`). Acciones de
otro símbolo/temporalidad o fuera del rango de velas: se ignoran con warning.

Para cada acción, con umbrales **por defecto**:
1. **Vela de entrada** `e`: la que contiene `executed_at` (`open_time ≤ t < open_time + duración`).
2. **Patrón de contexto**: el patrón no doji con última vela en `[e − 6, e]` más reciente (empate: mayor
   fuerza, luego orden del enum). Solo se usan velas hasta `e` para decidirlo.
3. **Error** (BUY/SELL), con los pesos aprobados:

| Situación | Código | Peso |
|---|---|---|
| no hay patrón de contexto | `ERR_SIN_PATRON` | 0.8 |
| la decisión va contra el sesgo del patrón | `ERR_CONTRA_PATRON` | 1.0 |
| misma dirección y `e ≤` vela de confirmación (entró antes de que cerrara), o la vela de confirmación no confirmó | `ERR_SIN_CONFIRMACION` | 0.75 |
| confirmó pero la confianza < 0.6 (JomAI no alertó) | `ERR_PATRON_DEBIL` | 0.5 |
| hubo alerta y entró más de 2 velas después de la confirmación | `ERR_ENTRADA_TARDIA` | 0.3 |
| hubo alerta y entró en la vela siguiente a la confirmación o hasta 2 después | — | 0 |

   `WAIT` nunca tiene error. `expected_decision` = sesgo del patrón si hubo alerta, si no `WAIT`.
   `candles_after_confirmation` = `e − k` cuando `e > k` (k = vela de confirmación); si no, `None`.
   Una alerta «existía» para la decisión solo si su vela de confirmación **ya había cerrado** (`k < e`):
   la alerta se emite al cierre de `k`. `action.alert_id` es informativo (no cambia la evaluación).
4. **Resultado**: BUY/SELL → `trade_outcome` desde `e` con `price`. WAIT → si hubo alerta en el
   contexto, el resultado de la alerta (entrada = `price_at_signal` en la vela de confirmación) y
   `missed_opportunity = (resultado == SUCCESS)`; si no, `None`.
5. **Atribución**: con error → `USER`; sin error y `FAILURE` → `MARKET`; si no → `NONE`.
   `anomalous_volatility` = ATR14[e] > 1.5 × media del ATR14 de las 20 velas anteriores.
6. **Corrección** (la más reciente por `created_at` para esa acción): `remove_error` → sin error ni
   magnitud; `error_code` → ese código y su peso; `outcome` → ese resultado; se recalcula la atribución y
   `corrected = True`.
   Una corrección cuya acción no está en la serie se ignora con warning.
7. `rules_met/unmet` = confirmaciones del patrón de contexto (vacías si no hay patrón o aún no hay vela
   de confirmación). Id = `stable_id("trade_eval", action.id)`; `created_at = updated_at = ctx.now`.

### 6.3 Perfil — `build_trader_profile(ctx, evaluations, learning_factor=0.15) -> EngineResult[TraderProfile]`

Recorre las evaluaciones en orden de `executed_at` (empate: id). Sin operaciones: precisión 0.5, sin
errores y umbrales por defecto. Precisión inicial **0.5**. Por cada
BUY/SELL: `p = p + f·(puntuación − p)` (4 decimales), con `puntuación = 1` sin error y
`puntuación = (1 − magnitud)·p` con error, es decir `p ← p − f·magnitud·p`. *(Ajuste durante la
implementación: con `puntuación = 1 − magnitud`, un error leve —p. ej. entrada tardía, 0.3— **subía**
la precisión cuando era menor que 0.7, contra el anti-objetivo; lo detectó la prueba
`test_error_never_raises_precision`.)* Las esperas no mueven
la precisión. `learning_factor` fuera de `[0.1, 0.3]` → `ValueError`.

### 6.4 Errores recurrentes y umbrales personalizados

- Frecuencia de cada código en las **últimas 20 operaciones** BUY/SELL (así un error superado deja de
  pesar). Recurrente si frecuencia ≥ 3.
- Umbrales: se parte de `SignalThresholds()`; `ERR_SIN_CONFIRMACION` recurrente → `volume_ratio_min × 1.15`;
  `ERR_SIN_PATRON` o `ERR_PATRON_DEBIL` recurrente → `min_confidence + 0.05` (una sola vez, tope 0.8).
- Helper `thresholds_for(profile) -> SignalThresholds` para pasarlos a `generate_trade_alerts`.

### 6.5 Feedback y punto de entrada

`run_coach(ctx, item, candles, actions, corrections=(), notes=(), learning_factor=0.15)
-> EngineResult[CoachReport]`: evalúa, construye el perfil y genera un `CoachFeedback` por evaluación.
Para el feedback de cada operación se usa la frecuencia del código **hasta esa operación incluida**:

| Caso | Nivel | Mensaje (plantilla, español) |
|---|---|---|
| sin error y `SUCCESS` | POSITIVE | «Bien: seguiste el {patrón} y el precio alcanzó el objetivo.» |
| sin error y `FAILURE` | INFO | «Seguiste la regla del {patrón}; el precio tocó el stop por ruido del mercado{, con volatilidad anómala}. No cuenta en tu contra.» |
| sin error, otro resultado, o espera | INFO | resumen neutro (en una espera con `missed_opportunity`: «La alerta de {patrón} habría alcanzado el objetivo.») |
| error no recurrente | WARNING | texto teórico del código + recomendación |
| error recurrente (≥ 3) | HISTORICAL_WARNING | texto teórico + «Has repetido este error {n} veces en tus últimas operaciones.» + nota del usuario + recomendación |

- Texto teórico por código (con el nombre del patrón en español): sin patrón → «Operaste sin un patrón de
  velas que lo respaldara»; contra patrón → «Operaste en contra del {patrón} ({compra/venta})»; sin
  confirmación → «Detectaste el {patrón}, pero entraste sin esperar el cierre de la vela de
  confirmación»; patrón débil → «El {patrón} se confirmó con poca fuerza (confianza {x}); faltó: {no
  cumplidas}»; entrada tardía → «Entraste {n} velas después de la confirmación».
- **Nota del usuario**: la más reciente (`created_at`) para ese código; se cita como «Tu nota del
  {dd/mm}: «{texto}»» en los avisos (WARNING y HISTORICAL_WARNING) y se devuelve en `user_note`.
- `next_signal_adjustment`: si el código está recurrente y ajusta umbrales: «Exigir volumen +15 % antes
  de notificarte una alerta.» o «Subir la confianza mínima de tus alertas a {x}.»

## 7. Datos simulados, pruebas y demo

- `tests/mocks/factories.py`: `make_coach_candles()` — una serie BTC D1 larga (≥ 100 velas) con varios
  patrones confirmados y no confirmados, uno que falla por ruido con volatilidad anómala; y
  `make_trading_history(user)` con acciones que cubran **todos los códigos de error**, una entrada
  correcta con éxito, una correcta que falla (mercado), una espera con oportunidad perdida, al menos 3
  `ERR_SIN_CONFIRMACION` (recurrente), más una corrección y una nota de ejemplo.
- `tests/engines/test_market_outcome.py`, `test_market_coach.py`: resultado (éxito, fallo, neutral,
  pendiente, objetivo y stop en la misma vela → fallo, SELL en espejo); cada fila de la tabla de errores;
  atribución mercado y volatilidad anómala; espera con oportunidad perdida; corrección (`remove_error`,
  reasignación, resultado) y que el perfil cambie en consecuencia; un error nunca sube la precisión;
  recurrencia y umbrales; ventana de 20; nota citada; determinismo; validaciones.
- `generate_trade_alerts` con `thresholds_for(profile)`: una alerta que antes salía deja de salir cuando
  el volumen exigido sube.
- `scripts/demo_motor4_coach.py`: historial de operaciones, evaluación de cada una, perfil y feedback.
- Docs: `CLAUDE.md`/`README.md` (Paso 5 → 5a ✅ · 5b 🔍), `docs/ARQUITECTURA.md` (coach del Motor 4).

## 8. Decisiones tomadas por Claude (revisables)

- Patrón de contexto: el más reciente en las 6 últimas velas hasta la entrada (con 3, `ERR_ENTRADA_TARDIA`
  —más de 2 velas tras la confirmación— nunca podría darse: el patrón ya habría salido de la ventana).
- Ventana de 5 velas tras la vela de entrada; objetivo y stop en la misma vela cuentan como stop.
- Precisión inicial 0.5; factor 0.15; las esperas no mueven la precisión.
- Recurrencia: ≥ 3 en las últimas 20 operaciones; ajustes +15 % de volumen y +0.05 de confianza (tope 0.8).
- La evaluación usa los umbrales por defecto (no los personalizados) para que «patrón débil» signifique
  lo mismo para todos y no haya dependencia circular con el perfil.
- La corrección más reciente de una acción prevalece; la nota más reciente de un código es la citada.
- El coach no emite señales.
