# Motor 5 — Mensajería · Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Clasificar mensajes, construir el estilo del usuario por contexto, redactar borradores no robóticos con doble filtro y aprender por contraste.

**Architecture:** `src/jomai/engines/communication/`: `text.py` (normalización, rasgos, horas) → `classifier.py` → `style.py` (perfiles + puntajes) → `drafting.py` (hechos, candidatos, filtro, `process_message/inbox`) → `learning.py`.

**Tech Stack:** Python 3.11+, Pydantic v2, pytest. Sin dependencias nuevas.

**Spec:** `docs/superpowers/specs/2026-12-02-motor5-mensajeria-design.md`

## Global Constraints

- `(ctx, ...) -> EngineResult[T]`, `engine=EngineName.COMMUNICATION`; ids `stable_id`; señales con `make_signal`.
- Todo `DraftReply` nace `PENDING`, `generated_by="rules"`; nunca se inventan hechos.
- Deterministas, entradas no mutadas, textos en español. `pytest -q` verde y `ruff` limpio en archivos nuevos antes de cada commit.

## Review Focus

1. Mensaje de alguien con relación desconocida (sin `relationship`) → contexto `FORMAL`, nunca el estilo familiar. Test en Task 2.
2. Perfil sin muestras (contexto nuevo) → borrador con valores por defecto, sin excepción. Test en Task 4.
3. Hilo en el que el usuario ya respondió lo mismo → el borrador no repite literalmente su último mensaje. Test en Task 4.
4. Edición que solo cambia mayúsculas o espacios → no cuenta como edición ni banea nada. Test en Task 5.
5. Mensaje vacío o solo emoji → clasificado como informativo/charla sin excepción. Test en Task 2.

---

### Task 1: Modelos y datos simulados
**Files:** `core/models/communication.py`, `core/models/__init__.py`, `tests/mocks/factories.py`, `tests/core/test_models.py`.
**Produces:** los modelos de spec §5; fábricas `make_sent_history(user)`, `make_inbox(user)`, `make_comm_tasks(user)`.
- [ ] Test `test_messaging_models`: defaults (`ProcessingRecord.draft is None`, `DraftReply.status == PENDING`), round-trip JSON de `StyleProfile` y `ProcessingRecord`; fábricas construyen.
- [ ] Ver fallar → implementar → `pytest -q` → commit.

### Task 2: Texto y clasificación
**Files:** `engines/communication/text.py`, `classifier.py`, `__init__.py`; `tests/engines/test_comm_classifier.py`.
**Produces:** `normalize`, `words`, `has_emoji`, `formality_of`, `parse_time`, `first_name`; `classify_message(ctx, message) -> EngineResult[tuple[MessageAnalysis, MessageClassification]]`.
- [ ] Tests: Carlos (documento) → `WORK`, `DELIVERY_CONFIRMATION`, importancia 8.5, `URGENT_MESSAGE` 0.85; Ana → importancia 10, `URGENT`, plazo 2026-12-02 09:00 Caracas, `suggested_reply_by` = plazo; spam → `is_spam`, importancia 1, sin respuesta; boletín → `PROMOTIONAL`; «¿Nos vemos más tarde?» de un amigo → `CLOSE`, `SCHEDULING`, faltan `hora` y `lugar`; mamá → `PERSONAL`, `CASUAL_CHAT`; sin relación → `FORMAL` (Focus 1); cuerpo vacío o solo emoji (Focus 5); `parse_time` («9am», «a las 5», «17:30», «5pm»).
- [ ] Ver fallar → implementar → commit.

### Task 3: Perfiles de estilo y puntajes
**Files:** `engines/communication/style.py`; `tests/engines/test_comm_style.py`.
**Produces:** `build_style_profiles(ctx, sent) -> EngineResult[list[StyleProfile]]`, `naturalness(text, profile, recent) -> float`, `clarity(text, required) -> float`, `BASE_ROBOTIC_PHRASES`.
- [ ] Tests: con `make_sent_history` el perfil laboral tiene saludo más frecuente «hola {nombre}», sin emojis, formalidad < cercano… (valores exactos según la fábrica); el cercano usa emojis y léxico «epa/dale/va»; contexto sin muestras → defaults; frase robótica baja la naturalidad > 0.4; texto del propio usuario puntúa ≥ 0.8 en su contexto; marcador vago baja la claridad.
- [ ] Ver fallar → implementar → commit.

### Task 4: Redacción con doble filtro y pipeline
**Files:** `engines/communication/drafting.py`; `tests/engines/test_comm_drafting.py`.
**Produces:** `draft_reply(...)`, `process_message(ctx, message, profiles, sent, day_plan=None, tasks=()) -> EngineResult[ProcessingRecord]`, `process_inbox(...) -> EngineResult[list[ProcessingRecord]]`.
- [ ] Tests (con `plan_day` del Motor 1 sobre `make_comm_tasks`): Carlos → borrador en estilo laboral con la hora de la tarea en la agenda, naturalidad ≥ 0.80, claridad ≥ 0.70, al menos 1 descartado `ROBOTIC_TONE`, `PRIORITY_NOTIFICATION`; «¿Nos vemos más tarde?» → pregunta aclaratoria en estilo cercano que pide el lugar y propone una hora libre; tarea inexistente → sin borrador y `user_question`; disponibilidad → responde con la agenda; spam/boletín → sin borrador; perfil vacío (Focus 2); no repetir el último mensaje (Focus 3); `process_inbox` ordenado por importancia; determinismo; ningún borrador contiene frases prohibidas.
- [ ] Ver fallar → implementar → commit.

### Task 5: Aprendizaje por contraste
**Files:** `engines/communication/learning.py`; `tests/engines/test_comm_learning.py`.
**Produces:** `learn_from_outcome(ctx, profile, draft, sent) -> EngineResult[tuple[StyleProfile, LearningUpdate]]`.
- [ ] Tests: aprobado sin cambios → +1 muestra, `edited=False`; palabras añadidas → léxico; frase borrada 2 veces → prohibida y el siguiente borrador ya no la usa (ciclo completo); acortar baja `avg_words`; solo mayúsculas/espacios (Focus 4); entrada no mutada.
- [ ] Ver fallar → implementar → commit.

### Task 6: Demo y documentación
**Files:** `scripts/demo_motor5_mensajeria.py`, `README.md`, `CLAUDE.md` (5b ✅, Paso 6 🔍), `docs/ARQUITECTURA.md`.
- [ ] Demo: bandeja procesada (análisis, descartados con motivo, borrador, entrega), y un ciclo de aprendizaje mostrando cómo cambia el siguiente borrador tras dos ediciones.
- [ ] Demo sale con 0; `pytest -q` → commit.
