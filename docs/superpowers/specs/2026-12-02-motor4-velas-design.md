# Diseño — Paso 5 · Motor 4: Velas (5a señales y alertas · 5b coach)

Estado: **aprobado por el usuario (2026-12-02)** · Rama 5a: `fase1/paso5-velas-senales`

Base de ideas: documento del usuario «Arquitectura y Estructura de Datos — Algoritmo JomAI Candlesticks»
(capa base inmutable, motor de error dual, ajuste parcial acotado, feedback contextual). El usuario
indicó que es una base para captar la idea, no un contrato literal.

## 1. Intención

El Motor 4 es un **coach de trading**: detecta patrones de velas con reglas fijas, los confirma con
indicadores para emitir pocas alertas y fiables, y (5b) aprende del usuario —qué hizo ante cada
señal, si el error fue suyo o del mercado— para personalizar sus alertas y darle feedback útil. Las
alertas son informativas: nacen `PENDING` y JOM.AI nunca ejecuta órdenes. El usuario opera por su
cuenta.

Se entrega en **dos PR** (decisión del usuario): **5a** señales y alertas (este documento lo detalla);
**5b** coach, correcciones y notas (§9 resume lo ya decidido; tendrá su propio diseño).

## 2. Objetivos, no-objetivos y anti-objetivos (5a)

**Objetivos**
- Indicadores: RSI, SMA y EMA rápidas/lentas, ATR y ratio de volumen, en Python puro.
- Detección de los 6 patrones de `CandlePattern` con reglas fijas y explícitas.
- Alertas `TradeAlert` solo tras **vela de confirmación** y con confianza ≥ umbral; señal `TRADE_ALERT`.
- Umbrales agrupados en un objeto que 5b podrá personalizar por usuario.

**No-objetivos**
- Datos de mercado reales o en tiempo real (Fase 2: Binance, Yahoo Finance…).
- Medir la tasa real de falsos positivos (requiere histórico real; se plantea en 5b o Fase 2).
- Ejecutar órdenes, calcular tamaño de posición o niveles de stop para el usuario.
- El coach (resultado de cada señal, errores, perfil, feedback): 5b.

**Anti-objetivos**
- Alertar sobre un patrón sin esperar a su vela de confirmación.
- Cambiar la definición de un patrón por aprendizaje (la «capa base» es inmutable; solo los umbrales de
  confirmación son personalizables).
- Resultados no deterministas; dependencias nuevas (numpy/pandas/TA-Lib).

## 3. Restricciones

- Funciones puras `(ctx: DailyContext, ...) -> EngineResult[T]`, `engine=EngineName.MARKET`; señales
  con `make_signal` / `stable_id` de `engines/_common.py`.
- Velas en `float` (decisión ya tomada en `models/market.py`); fechas con zona.
- Se asume que todas las velas recibidas están **cerradas** (lo garantiza quien las aporta).

## 4. Enfoques considerados

| Decisión | Opciones | Elegida |
|---|---|---|
| Entrega del Paso 5 | **A) dos PR: 5a señales, 5b coach** · B) un PR · C) coach como motor aparte | **A** (usuario) |
| Resultado de una señal (5b) | **A) objetivo/stop por volatilidad (ATR)** · B) % fijo · C) lo informa el usuario | **A** + apartado de feedback del usuario (usuario) |
| Feedback del usuario (5b) | **1) corregir la evaluación** · **2) notas propias** · 3) valorar el feedback | **1 y 2** (usuario) |
| Indicadores | **Python puro** · numpy/pandas · TA-Lib · otro lenguaje (Rust/C) | **Python puro** (Claude; el usuario permitió otros lenguajes si dan más eficiencia). Medido: 7 indicadores sobre 10 000 velas = 6,4 ms; ~0,2 ms a la escala real (~300 velas). `indicators.py` queda aislado tras funciones simples para migrarlo a numpy o Rust si en Fase 2 una medición lo justifica. |

## 5. Cambio de modelo (5a)

`TradeAlert` gana un campo (aditivo, exportado igual):

```python
unmet_confirmations: list[str] = Field(default_factory=list,
    description="Confirmaciones evaluadas que no se cumplieron, p. ej. ['volumen_alto'].")
```

Es el equivalente de `reglas_incumplidas` del documento del usuario y lo necesitará el coach en 5b.
Ningún otro modelo cambia en 5a.

## 6. Diseño del motor 5a (`src/jomai/engines/market/`)

Módulos: `indicators.py`, `patterns.py`, `alerts.py`, `rules.py` (umbrales).

### 6.1 Indicadores — `indicators.py`

Funciones sobre listas, devuelven una lista alineada con la entrada (`None` mientras no hay datos
suficientes):
- `sma(values, n)`, `ema(values, n)` (semilla = SMA de las primeras `n`; α = 2/(n+1)).
- `rsi(closes, n=14)` con suavizado de Wilder; si no hay pérdidas → 100, sin ganancias → 0.
- `atr(candles, n=14)` de Wilder sobre el rango verdadero.
- `volume_ratio(volumes, n=20)` = volumen / media de los `n` volúmenes **anteriores**; `None` si esa
  media es 0 (p. ej. forex sin volumen).

`IndicatorSnapshot` en el índice i: `rsi` (2 decimales), `sma_fast`=SMA10, `sma_slow`=SMA20,
`ema_fast`=EMA9, `ema_slow`=EMA21, `volume_ratio`.

### 6.2 Patrones — `patterns.py`

`detect_patterns(ctx, candles) -> EngineResult[list[PatternDetection]]`: todos los patrones de la serie,
en orden cronológico (por la última vela del patrón; empate: orden del enum). Reglas fijas (la «capa base
inmutable»). Notación: cuerpo `b`, rango `r`, sombras `us`/`ls`; «doji» = `b ≤ 0.10·r`.

| Patrón | Reglas geométricas | Tendencia previa | Sesgo |
|---|---|---|---|
| DOJI | `r > 0`, `b ≤ 0.10·r` | — | NEUTRAL |
| HAMMER | no doji; `ls ≥ 2·b`; `us ≤ 0.5·b`; `min(open, close) ≥ low + ⅔·r` | bajista | BUY |
| BULLISH_ENGULFING | v1 bajista y no doji; v2 alcista; `v2.open ≤ v1.close` y `v2.close ≥ v1.open`; `b2 > b1` | bajista | BUY |
| BEARISH_ENGULFING | espejo del anterior | alcista | SELL |
| MORNING_STAR | v1 bajista con `b1 ≥ 0.6·r1`; `b2 ≤ 0.3·b1`; v3 alcista con cierre > punto medio del cuerpo de v1 | bajista | BUY |
| EVENING_STAR | espejo del anterior | alcista | SELL |

- **Tendencia previa** (en la vela anterior al patrón, índice `p−1`): bajista si `close[p−1] < SMA10[p−1]`
  y `SMA10[p−1] < SMA10[p−6]`; alcista en espejo. Sin datos suficientes → el patrón no se detecta
  (warning con el recuento). Los huecos (gaps) no se exigen (cripto no los tiene).
- Una vela doji no cuenta también como martillo.
- **Fuerza** `strength = 0.5 + 0.5·q` (4 decimales), con `q ∈ [0, 1]`:
  martillo `q = min(1, (ls/b − 2)/2)`; envolventes `q = min(1, b2/b1 − 1)`; estrellas
  `q = min(1, max(0, (v3.close − medio1)/(b1/2)))` con `medio1` = punto medio del cuerpo de v1 (en la
  estrella vespertina, `(medio1 − v3.close)`); doji `q = 1 − b/(0.10·r)`.
- `candle_times` = `open_time` de las velas del patrón.

### 6.3 Alertas — `alerts.py`

`generate_trade_alerts(ctx, item: WatchlistItem, candles, *, latest_only=True, thresholds=None)
-> EngineResult[list[TradeAlert]]`

- Validación (→ `ValueError`): velas del mismo `symbol` y `timeframe`, `open_time` estrictamente
  creciente, `symbol == item.asset.symbol`.
- `item.alerts_enabled == False` → lista vacía, sin señales, warning.
- Candidatos: patrones BUY/SELL (el DOJI nunca alerta solo). Cada candidato se evalúa en la vela
  siguiente a su última vela (**vela de confirmación**); si aún no existe, no hay alerta.
- Confirmaciones (BUY; SELL en espejo):

| Código | Regla | Obligatoria |
|---|---|---|
| `vela_confirmacion` | la vela siguiente es alcista y cierra por encima del cierre de la última vela del patrón | **sí** |
| `rsi_sobreventa` / `rsi_sobrecompra` | RSI mínimo de las velas del patrón ≤ 35 (SELL: máximo ≥ 65) | no |
| `volumen_alto` | ratio de volumen máximo en patrón + confirmación ≥ `volume_ratio_min` (1.5) | no |
| `cierre_sobre_ema_rapida` / `cierre_bajo_ema_rapida` | cierre de la confirmación > EMA9 (SELL: <) | no |
| `zona_soporte` / `zona_resistencia` | mínimo del patrón ≤ mínimo de las 20 velas previas + 0.5·ATR14 (SELL: máximo ≥ máximo previo − 0.5·ATR14) | no |

  Un indicador sin datos (`None`) cuenta como no cumplido. El ATR del soporte/resistencia es el de la
  última vela del patrón; «20 velas previas» = las 20 anteriores a la primera vela del patrón.
- Si varios patrones de la misma dirección se confirman en la misma vela (p. ej. martillo y envolvente
  alcista), se emite **una sola alerta**: la de mayor confianza (empate: orden del enum).
- Si el `timeframe` de las velas no está en `item.timeframes`, se analiza igual con un warning.
- `confidence = 0.4·strength + 0.6·(cumplidas_opcionales / 4)` (4 decimales). Se alerta solo si
  `vela_confirmacion` se cumple y `confidence ≥ min_confidence` (0.6).
- `TradeAlert`: `asset=item.asset`, `direction` = sesgo, `pattern`, `indicators` = snapshot en la vela de
  confirmación, `confirmations` (cumplidas, con `vela_confirmacion` primero) y `unmet_confirmations`
  (en el orden de la tabla), `price_at_signal` = cierre de la confirmación, `status=PENDING`,
  `user_id=ctx.user.id`, id determinista (`stable_id` de usuario, símbolo, timeframe, patrón y tiempo de
  la confirmación), `created_at = updated_at = ctx.now`.
- `latest_only=True`: solo las alertas cuya vela de confirmación es la **última** vela recibida (uso
  normal en cada cierre de vela), y emite una señal `TRADE_ALERT` por alerta (severidad = confianza;
  `related_entity_ids=[alert.id]`; payload con símbolo, timeframe, dirección, patrón, precio y confianza).
  `latest_only=False`: todas las alertas de la serie (histórico, lo usará 5b), **sin** señales.

### 6.4 Umbrales — `rules.py`

`@dataclass(frozen=True) class SignalThresholds` con `rsi_oversold=35`, `rsi_overbought=65`,
`volume_ratio_min=1.5`, `support_atr_factor=0.5`, `min_confidence=0.6`. Es interno del motor (no es un
modelo de datos); 5b lo derivará del perfil del usuario (p. ej. «exigir volumen +15 %» →
`volume_ratio_min × 1.15`). Las reglas geométricas de §6.2 **no** están aquí: no son personalizables.

## 7. Datos simulados, pruebas y demo

- `tests/mocks/factories.py`: `make_candles` no cambia (29 velas bajistas + martillo final **sin**
  confirmación). Nueva `make_candle_scenarios() -> dict[str, list[Candle]]` (BTC, D1, ≥ 30 velas,
  deterministas) con estos resultados esperados con los umbrales por defecto:
  - `hammer_confirmed`: tendencia bajista, martillo con volumen alto y vela de confirmación → 1 alerta BUY.
  - `hammer_unconfirmed` = `make_candles()` → patrón detectado, 0 alertas.
  - `hammer_weak`: martillo confirmado pero sin volumen, sin soporte y RSI neutro → 0 alertas (confianza < 0.6).
  - `bearish_engulfing`: tendencia alcista + envolvente bajista + confirmación → 1 alerta SELL.
  - `morning_star` / `evening_star`: 1 alerta BUY / SELL cada uno.
  - `doji`: doji detectado, 0 alertas.
  - `hammer_in_uptrend`: vela con forma de martillo tras subida → no se detecta como HAMMER.
- `tests/engines/test_market_indicators.py`, `test_market_patterns.py`, `test_market_alerts.py`.
  Indicadores contra valores calculados a mano en series cortas; un caso por patrón y por confirmación;
  determinismo (mismos ids y señales); `latest_only` frente a histórico; validaciones (`ValueError`),
  `alerts_enabled=False`, velas sin volumen.
- `scripts/demo_motor4_velas.py`: indicadores, patrones y alertas de cada escenario.
- Docs: `CLAUDE.md` y `README.md` (Paso 4 → ✅ Aprobado; Paso 5 → «🔍 5a en revisión · 5b ⏳»),
  `docs/ARQUITECTURA.md` (salidas del Motor 4 y el nuevo campo).

## 8. Decisiones tomadas por Claude (revisables)

- Parámetros: RSI 14, ATR 14, SMA 10/20, EMA 9/21, volumen sobre 20 velas.
- Umbrales: doji ≤ 10 % del rango; martillo 2× cuerpo; RSI 35/65; volumen 1.5×; soporte 0.5·ATR;
  confianza mínima 0.6 y pesos 0.4 fuerza / 0.6 confirmaciones (las 4 opcionales pesan igual).
- La vela de confirmación es obligatoria (el documento del usuario: «comprar tras confirmación»).
- La tendencia previa es regla del patrón (sin ella no hay patrón), no confirmación opcional.
- El doji solo informa (indecisión); no genera alertas.
- Las señales `TRADE_ALERT` solo se emiten en modo «última vela», para no repetir alertas viejas.
- Una sola alerta por dirección y vela de confirmación (la de mayor confianza).

## 9. Lo ya decidido para 5b (se detallará en su propio diseño)

- **Resultado de cada señal:** desde la vela de confirmación, ventana de 5 velas; éxito si el precio
  alcanza `entrada + 1.5·ATR` antes que `entrada − 1·ATR` (SELL en espejo).
- **Error dual:** error del usuario (actuó contra la teoría: entrar antes del cierre, sin confirmación…)
  frente a fluctuación del mercado (siguió la teoría y falló por ruido, sin penalizarle).
- **Perfil:** índice de precisión con ajuste acotado `nuevo = anterior + f·(puntuación − anterior)`,
  `f ∈ [0.1, 0.3]`; puntuación = 1 − magnitud del error (corrige la incoherencia del documento, donde
  un error subía la precisión). Errores recurrentes con código y frecuencia; umbrales personalizados
  (`SignalThresholds`) para alertas más exigentes.
- **Feedback del usuario:** (1) corregir la evaluación (su versión prevalece y el perfil se recalcula);
  (2) notas propias por código de error, que JomAI cita cuando el error se repite.
- Modelos nuevos (acciones del usuario, evaluaciones, perfil, correcciones, notas): se propondrán en el
  diseño de 5b para su aprobación.
