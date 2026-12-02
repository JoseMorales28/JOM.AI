# JOM.AI — Instrucciones para Claude

Asistente personal de productividad, salud digital y finanzas guiado por un Núcleo Central de IA.
Responde siempre en **español**.

## Rol
Actúa como Arquitecto de Software Senior e Ingeniero de IA. Estamos en la **Fase 1 (algoritmos y lógica del
backend)**: todo se prueba con datos simulados antes de construir interfaces.

## Forma de trabajo (obligatoria)
- Trabajamos **un paso a la vez**. No avances al siguiente motor sin la aprobación explícita del usuario.
- Cada paso va en su propia rama `fase1/pasoN-<nombre>` y se entrega como Pull Request. Fusionar el PR = aprobado.
- Cada motor incluye: código en `src/jomai/engines/<motor>/`, pruebas en `tests/engines/`, y un script de demo
  en `scripts/` que se ejecute con los datos de `tests/mocks/factories.py`.
- Actualiza la tabla de progreso del `README.md` al terminar cada paso.

## Plan de pasos
| Paso | Módulo | Estado |
|---|---|---|
| 1 | Estructura + modelos de datos unificados | ✅ Aprobado |
| 2 | Motor 1 — Vida diaria: priorización ponderada de tareas (urgencia, impacto, fecha límite, energía), agenda sin solapamientos, menú semanal → lista de compras consolidada | ✅ Aprobado |
| 3 | Motor 2 — Sueño y desconexión: rendimiento de sueño con telemetría del dispositivo + zona horaria; ajuste automático de bloqueo de apps ante déficit | ✅ Aprobado |
| 4 | Motor 3 — Finanzas: clasificador multimoneda (fijo/variable/recurrente/extraordinario) + reportes en la app (Ejecutivo / Detallado / Comparativo) | ✅ Aprobado |
| 5 | Motor 4 — Velas OHLCV: 5a señales y alertas (Martillo, Envolventes, Doji, Estrellas + RSI y medias móviles, vela de confirmación, pocos falsos positivos) · 5b coach (resultado por ATR, error usuario/mercado, perfil, correcciones y notas del usuario) | ✅ Aprobado |
| 6 | Motor 5 — Email/WhatsApp: contexto e importancia, spam, perfil de estilo por contexto, borradores por plantillas con filtro anti-ambigüedad/anti-robot (aprobación con un toque) y aprendizaje por contraste | ✅ Aprobado |
| 7 | Orquestador Central: reglas transversales sobre las señales de los motores | ⏭️ Siguiente |

## Stack
Python 3.11+, Pydantic v2, pytest. Más adelante FastAPI, SQLite (pruebas) → PostgreSQL.

## Reglas del código
- **Usa siempre los modelos de `src/jomai/core/models/`**; no dupliques esquemas. Si un modelo necesita cambiar,
  explícalo y pide aprobación.
- Cada motor expone funciones puras que reciben `DailyContext` + datos y devuelven `EngineResult[T]`,
  emitiendo `Signal`s para el Orquestador (ver `docs/ARQUITECTURA.md`).
- Fechas siempre con zona horaria (por defecto `America/Caracas`); dinero con `Money` (Decimal).
- Lo que afecta a terceros o al dinero (borradores, alertas de inversión) nace en `ApprovalStatus.PENDING`.
- Ejecuta `pytest` antes de cada commit; no entregues un paso con pruebas fallando.

## Preferencias de trabajo
- El plan evoluciona según las peticiones del usuario: los cambios y algoritmos que él diseña y aprueba son parte del plan, no desviaciones; al analizar el avance, compáralo con el plan vigente, no con el original.
