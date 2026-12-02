# Arquitectura — Fase 1 (Algoritmos y lógica del backend)

## Decisiones de stack

| Tema | Decisión | Motivo |
|---|---|---|
| Lenguaje | **Python 3.11+** | Ecosistema de IA/datos (pandas, numpy, LLMs) y tipado moderno. |
| Modelos de datos | **Pydantic v2** | Un solo esquema validado que comparten motores, API (FastAPI) y pruebas. |
| API | **FastAPI** (pasos posteriores) | Usa los mismos modelos Pydantic sin duplicarlos. |
| Base de datos | **SQLite** en pruebas → **PostgreSQL** en producción | Relacional: usuarios, transacciones y agenda son datos muy estructurados. |
| Pruebas | **pytest** + datos simulados en `tests/mocks/` | Cada motor se valida aislado antes de la interfaz. |

## Estructura de carpetas

```
jom.ai/
├── pyproject.toml
├── docs/
│   ├── PLAN_DE_PROYECTO.md      # visión general y fases
│   └── ARQUITECTURA.md          # este documento
├── src/jomai/
│   ├── core/
│   │   └── models/              # ESQUEMA UNIFICADO (Paso 1)
│   │       ├── base.py          # tipos comunes: Money, TimeRange, Score, Level, enums
│   │       ├── user.py          # User, RegionalSettings, SleepPreferences, EnergyCheckIn
│   │       ├── daily_life.py    # Motor 1: Task, Reminder, CalendarEvent, Recipe, ShoppingList
│   │       ├── wellbeing.py     # Motor 2: DailyDeviceActivity, SleepAssessment, AppBlockRule
│   │       ├── finance.py       # Motor 3: Transaction, Budget, ReportRequest, MonthlySummary
│   │       ├── market.py        # Motor 4: Candle, PatternDetection, TradeAlert
│   │       ├── communication.py # Motor 5: IncomingMessage, MessageClassification, DraftReply
│   │       └── orchestrator.py  # Signal, EngineResult, DailyContext, OrchestratorAction
│   ├── engines/
│   │   ├── daily_life/          # Paso 2
│   │   ├── wellbeing/           # Paso 3
│   │   ├── finance/             # Paso 4
│   │   ├── market/              # Paso 5
│   │   └── communication/       # Paso 6
│   ├── orchestrator/            # Paso 7
│   ├── storage/                 # repositorios SQLite/PostgreSQL
│   └── api/                     # endpoints FastAPI
├── tests/
│   ├── mocks/factories.py       # datos simulados compartidos
│   └── core/test_models.py
└── scripts/                     # demos ejecutables de cada motor
```

## Cómo se comunican los motores

```
                ┌──────────────── DailyContext ────────────────┐
                │ usuario, fecha, energía, último sueño, señales │
                └──────────────────────┬────────────────────────┘
                                       ▼
 ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐
 │ Motor 1 │ │ Motor 2 │ │ Motor 3 │ │ Motor 4 │ │ Motor 5 │
 └────┬────┘ └────┬────┘ └────┬────┘ └────┬────┘ └────┬────┘
      └─── EngineResult[T] = { data, signals[], warnings[] } ───┘
                                       ▼
                         ┌───────────────────────────┐
                         │   Orquestador Central     │
                         │  reglas sobre Signal[]    │
                         └─────────────┬─────────────┘
                                       ▼
                        OrchestratorAction (pendiente de
                        aprobación con "Un Solo Toque")
```

1. Cada motor es una función pura: recibe un `DailyContext` + sus datos y devuelve un `EngineResult[T]`.
2. Lo que puede interesar a otros motores se publica como `Signal` (p. ej. `SLEEP_DEFICIT` con severidad 0..1).
3. El Orquestador no conoce los detalles internos de cada motor; solo lee señales y emite `OrchestratorAction`s
   (reprioritizar tareas, mover un evento flexible, endurecer el bloqueo de apps...).
4. Toda propuesta que afecta a terceros o al dinero (borradores, alertas de inversión) nace en estado `PENDING`
   y solo avanza con la aprobación del usuario.

## Reglas del esquema

- **Fechas siempre con zona horaria.** Se rechazan `datetime` sin zona. Se almacenan en UTC; la zona del usuario
  (`RegionalSettings.timezone`, p. ej. `America/Caracas`) se usa para cálculos regionales como el sueño.
- **Dinero exacto:** `Money(amount: Decimal, currency)`. No se suman monedas distintas (USD vs VES) sin conversión explícita.
- **Escalas comunes:** `Level` = 1..5 para entradas subjetivas (urgencia, impacto, energía); `Score` = 0..1 para salidas
  calculadas (prioridad, confianza, severidad, rendimiento de sueño).
- **Entradas vs. salidas:** cada modelo separa lo que aporta el usuario de lo que calcula el motor
  (p. ej. `Task.priority_score`, `Transaction.category/nature`), y respeta las correcciones manuales (`is_manual_override`).
- **Eventos críticos** (`is_critical=True`) nunca se marcan como flexibles: el Orquestador no puede moverlos.
- **Velas OHLCV** son inmutables y se validan (high/low deben contener open/close).
- **Alertas de inversión** son informativas; JOM.AI no ejecuta órdenes en la Fase 1.

## Mapa de modelos por motor

| Motor | Entradas | Salidas | Señales que emite |
|---|---|---|---|
| 1 Vida diaria | `Task`, `Reminder`, `CalendarEvent`, `WeeklyMenu` | tareas con `priority_score`, `DayPlan` (agenda sin solapes + tareas en huecos + `RescheduleProposal` pendientes), `ShoppingList` | `SCHEDULE_CONFLICT`, `DEADLINE_RISK` |
| 2 Bienestar | `DailyDeviceActivity`, `SleepPreferences`, `RegionalSettings`, `DisconnectPreferences` | `SleepAssessment`, `AppBlockRule` (auto) | `SLEEP_DEFICIT`, `HIGH_SCREEN_TIME`, `LOW_ENERGY` |
| 3 Finanzas | `Transaction`, `Budget`, `ReportRequest`, `ExchangeRate` (BCV, BCV euro, Binance P2P, paralelo) | transacciones clasificadas, `MonthlySummary`, `ExecutiveReport`, `DetailedReport`, `ComparisonReport` (reportes en la app) | `BUDGET_OVERRUN`, `UNUSUAL_EXPENSE` |
| 4 Mercado | `Candle[]`, `WatchlistItem`, `SignalThresholds` (umbrales de confirmación personalizables) | `PatternDetection`, `IndicatorSnapshot`, `TradeAlert` (con `confirmations` y `unmet_confirmations`, nace `PENDING`) | `TRADE_ALERT` |
| 4 Mercado — coach | `UserTradeAction`, `EvaluationCorrection`, `TradingNote`, velas | `CoachReport` (`TradeEvaluation`, `TraderProfile` con umbrales personalizados, `CoachFeedback`) | — (sin señales) |
| 5 Comunicación | `IncomingMessage`, `SentMessage` (historial del usuario), `DayPlan`/`Task` (Motor 1) | `MessageAnalysis`, `MessageClassification`, `StyleProfile` por contexto, `ProcessingRecord` (descartados + `DraftReply` PENDING), `LearningUpdate` | `URGENT_MESSAGE` |
| Orquestador | `Signal[]`, `DailyContext` | `OrchestratorAction` | — |
