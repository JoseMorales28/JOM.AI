# JOM.AI

Desarrollo de un asistente personal completo: productividad, salud digital y finanzas, guiado por un
**Núcleo Central de IA** que conecta cinco motores independientes.

- 📄 Plan del proyecto: [`docs/PLAN_DE_PROYECTO.md`](docs/PLAN_DE_PROYECTO.md)
- 🏗️ Arquitectura y esquema de datos: [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md)

## Progreso — Fase 1 (Algoritmos y lógica del backend)

| Paso | Módulo | Estado |
|---|---|---|
| 1 | Estructura del proyecto + modelos de datos unificados | ✅ Aprobado |
| 2 | Motor 1 — Vida diaria (priorización, agenda, comidas) | ✅ Aprobado |
| 3 | Motor 2 — Bienestar digital, sueño y desconexión | ✅ Aprobado |
| 4 | Motor 3 — Finanzas: clasificador multimoneda + reportes en la app | ✅ Aprobado |
| 5 | Motor 4 — Velas: 5a señales y alertas · 5b coach | ✅ Aprobado |
| 6 | Motor 5 — Mensajería Email/WhatsApp: clasificación, estilo por contexto, borradores no robóticos y aprendizaje | ✅ Aprobado |
| 7 | Orquestador Central de IA | ⏭️ Siguiente |

## Puesta en marcha

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

Requiere Python 3.11 o superior.

## Demos

```bash
python scripts/demo_motor1_vida_diaria.py   # Motor 1: tareas priorizadas, plan del día y lista de compras
python scripts/demo_motor2_sueno.py         # Motor 2: evaluación del sueño y bloqueo automático de apps
python scripts/demo_motor3_finanzas.py      # Motor 3: clasificación, resumen multimoneda y los tres reportes de la app
python scripts/demo_motor4_velas.py         # Motor 4: patrones de velas y alertas confirmadas por escenario
python scripts/demo_motor4_coach.py         # Motor 4: coach — evaluación de operaciones, perfil y feedback
python scripts/demo_motor5_mensajeria.py    # Motor 5: bandeja, borradores con doble filtro y aprendizaje por contraste
```
