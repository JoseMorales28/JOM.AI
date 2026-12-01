# JOM.AI

Desarrollo de un asistente personal completo: productividad, salud digital y finanzas, guiado por un
**Núcleo Central de IA** que conecta cinco motores independientes.

- 📄 Plan del proyecto: [`docs/PLAN_DE_PROYECTO.md`](docs/PLAN_DE_PROYECTO.md)
- 🏗️ Arquitectura y esquema de datos: [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md)

## Progreso — Fase 1 (Algoritmos y lógica del backend)

| Paso | Módulo | Estado |
|---|---|---|
| 1 | Estructura del proyecto + modelos de datos unificados | ✅ Aprobado |
| 2 | Motor 1 — Vida diaria (priorización, agenda, comidas) | ⏭️ Siguiente |
| 3 | Motor 2 — Bienestar digital, sueño y desconexión | ⏳ |
| 4 | Motor 3 — Finanzas y generador de PDF | ⏳ |
| 5 | Motor 4 — Análisis técnico de velas | ⏳ |
| 6 | Motor 5 — Clasificador y borradores Email/WhatsApp | ⏳ |
| 7 | Orquestador Central de IA | ⏳ |

## Puesta en marcha

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

Requiere Python 3.11 o superior.
