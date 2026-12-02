# Diseño — Paso 6 · Motor 5: Mensajería (Email y WhatsApp)

Estado: **aprobado por el usuario (2026-12-02)** · Rama: `fase1/paso6-comunicacion`

Base: documento del usuario «Arquitectura y Estructura de Datos — Motor de Mensajería JomAI» (analizador
de contexto e importancia, personalidad por contexto, filtro anti-ambigüedad y anti-robot, aprendizaje
por contraste, flujo de 5 etapas).

## 1. Intención

Que JomAI clasifique cada mensaje entrante y proponga respuestas **que suenen al usuario**, nunca a un
robot: separa **qué** se responde (intención, importancia, datos reales de agenda y tareas) de **cómo**
(estilo del usuario en ese contexto). Aprende de los mensajes que el usuario escribió y de cada borrador
que aprueba o edita, de modo que la siguiente respuesta en ese contexto se parezca más a él.

## 2. Objetivos, no-objetivos y anti-objetivos

**Objetivos:** clasificación (contexto, intención, importancia 1–10, spam/promoción) y `URGENT_MESSAGE`;
perfiles de estilo por contexto construidos desde el historial enviado; redacción por plantillas con
doble filtro (ambigüedad + robot) y registro de descartados; entrega según importancia; aprendizaje por
contraste.

**No-objetivos:** modelos de lenguaje (opción A del usuario: plantillas); conectar Gmail/Graph/WhatsApp
(Fase 2); enviar mensajes; responder adjuntos o audios; idiomas distintos del español.

**Anti-objetivos:** inventar hechos («ya lo terminé», «te confirmo a la brevedad») — si falta un dato se
pregunta; mezclar el estilo familiar con el profesional; frases prefabricadas de IA; enviar sin
aprobación (todo `DraftReply` nace `PENDING`); resultados no deterministas.

## 3. Restricciones

Funciones puras `(ctx, ...) -> EngineResult[T]`, `engine=EngineName.COMMUNICATION`, ids `stable_id`,
`emitted_at = ctx.now`. Puede leer el `DayPlan` del Motor 1 y `Task`s, sin modificarlos.

## 4. Enfoques considerados

| Decisión | Opciones | Elegida |
|---|---|---|
| Redacción | **A) plantillas** · B) plantillas + conector a Claude | **A** (usuario) |
| Arranque del estilo | A) solo aprobaciones/ediciones · **B) + historial de mensajes enviados** | **B** (usuario) |
| Contextos | **3 fijos** (laboral, cercano, formal) · aprendidos dinámicamente | **3 fijos** (documento del usuario) |

## 5. Modelos nuevos (`core/models/communication.py`, solo añadidos)

- `ConversationContext`: `WORK="work"`, `CLOSE="close"`, `FORMAL="formal"`.
- `MessageIntent`: `ACTION_REQUEST`, `DELIVERY_CONFIRMATION`, `SCHEDULING`, `QUICK_QUESTION`,
  `CASUAL_CHAT`, `INFORMATIONAL`.
- `DiscardReason`: `ROBOTIC_TONE`, `STYLE_MISMATCH`, `AMBIGUOUS`, `REPEATED`.
- `DeliveryMode`: `PRIORITY_NOTIFICATION`, `INBOX_BATCH`.
- `SentMessage(UserOwned)`: `channel`, `recipient: Contact`, `body`, `sent_at`, `thread_id`,
  `in_reply_to: uuid | None`, `from_draft_id: uuid | None`.
- `StyleProfile(UserOwned)`: `context`, `avg_words: float`, `formality: Score`, `emoji_rate: Score`,
  `greetings: dict[str,int]`, `closings: dict[str,int]`, `lexicon: dict[str,int]`,
  `banned_phrases: list[str]`, `removal_counts: dict[str,int]`, `validated_samples: int`.
- `MessageAnalysis(JomModel)`: `message_id`, `context`, `intent`, `importance` (1–10),
  `requires_immediate_action`, `missing_info: list[str]`, `deadline: AwareDatetime | None`.
- `DiscardedDraft(JomModel)`: `text`, `reasons: list[DiscardReason]`, `naturalness`, `clarity`.
- `ProcessingRecord(UserOwned)`: `message_id`, `analysis`, `classification`, `discarded`,
  `draft: DraftReply | None`, `naturalness`, `clarity`, `delivery: DeliveryMode | None`,
  `user_question: str | None` (lo que JomAI necesita saber del usuario para responder).
- `LearningUpdate(JomModel)`: `context`, `edited`, `added_words`, `removed_phrases`, `newly_banned`,
  `avg_words_before`, `avg_words_after`.

## 6. Algoritmo (`src/jomai/engines/communication/`)

### 6.1 Clasificación — `classify_message(ctx, message) -> EngineResult[tuple[MessageAnalysis, MessageClassification]]`

Texto normalizado (minúsculas, sin acentos) de asunto + cuerpo.
- **Contexto** por `sender.relationship`: jefe/socio/cliente/colega/trabajo → `WORK`;
  familia/mamá/papá/hermano/amigo/pareja → `CLOSE`; resto o sin relación → `FORMAL`.
- **Spam** (puntaje ≥ 0.6): frases («gana dinero», «haz clic», «has ganado», «premio», «dinero fácil»…)
  +0.4 cada una, remitente sin nombre ni relación +0.2, enlace +0.2. **Promoción**: «oferta»,
  «descuento», «suscripción», «darte de baja», «newsletter»…
- **Intención** (primera que aplique): agenda («nos vemos», «quedamos», «a qué hora», «estás libre»,
  «cuadramos», «reunión»…) → `SCHEDULING`; seguimiento («pudiste», «lo dejamos listo», «cómo vas con»,
  «avance»…) → `DELIVERY_CONFIRMATION`; petición («necesito», «me envías», «puedes», «podrías», «por
  favor»…) → `ACTION_REQUEST`; charla («cómo estás», «qué tal», «cómo va todo»…) → `CASUAL_CHAT`;
  pregunta (`?`) → `QUICK_QUESTION`; si no → `INFORMATIONAL`.
- **Importancia** = base por intención (acción 5, seguimiento 5, agenda 4, pregunta 3, charla 2,
  informativo 2) + 2 si jefe/socio/cliente o VIP + 1.5 si hay plazo («hoy», «antes de las…», hora)
  + 1.5 si «urgente» + 1.5 si tema crítico (dinero, pago, factura, salud, médico, contrato, reunión),
  tope 10; spam/promoción = 1.
- **Plazo** (`deadline`): «antes de las 9am», «a las 17:00», «hoy», «mañana» resueltos contra
  `received_at` en la zona del usuario.
- **Datos faltantes** en `SCHEDULING`: `hora` y/o `lugar` si no aparecen.
- `MessageClassification`: categoría SPAM / PROMOTIONAL / URGENT (≥ 8.5) / ACTION_REQUIRED (acción o
  seguimiento) / PERSONAL (`CLOSE`) / INFORMATIONAL; `priority = PriorityLevel.from_score(imp/10)`;
  `urgency_score = imp/10`; `requires_reply` salvo informativo/spam/promoción; `suggested_reply_by` =
  plazo o, con importancia ≥ 7, recepción + 2 h; `reasons` legibles.
- `URGENT_MESSAGE` si importancia ≥ 8.5 (no spam), severidad imp/10.

### 6.2 Perfil de estilo — `build_style_profiles(ctx, sent) -> EngineResult[list[StyleProfile]]`

Un perfil por contexto (los tres siempre). Por mensaje enviado: nº de palabras, formalidad (0.5 + 0.12
por marcador formal − 0.12 por marcador informal − 0.1 si hay emoji, en [0,1]), emoji sí/no, saludo
(apertura hasta la primera coma/signo si empieza por hola/epa/buenas/buenos días/estimado; el nombre del
destinatario se guarda como `{nombre}`), cierre (última frase si hay ≥ 2 y tiene ≤ 6 palabras), léxico
(palabras no vacías, sin nombres ni números). Promedios y conteos; `validated_samples` = nº de mensajes.
Sin muestras: valores por defecto (palabras 15; formalidad laboral 0.6, cercano 0.2, formal 0.8).
`banned_phrases` = lista base anti-robot + extras por contexto (cercano: «por supuesto», «con mucho
gusto», «estimado»).

### 6.3 Redacción — `draft_reply(ctx, message, analysis, profile, sent, day_plan=None, tasks=())`

1. **Hechos** según la intención:
   - `SCHEDULING`: con hora → libre en la agenda (`day_plan.blocks`, ventana de 1 h) ⇒ aceptar; ocupado
     ⇒ proponer el siguiente hueco libre. Sin hora/lugar ⇒ **pregunta aclaratoria** (propone el
     siguiente hueco libre si hay agenda y pide el lugar).
   - `DELIVERY_CONFIRMATION` / `ACTION_REQUEST`: tarea cuyo título comparte una palabra clave con el
     mensaje; si está colocada en el `DayPlan` (antes del plazo, si lo hay) ⇒ comprometer esa hora; si
     está hecha ⇒ «ya está»; si no hay tarea o no cabe ⇒ **sin borrador** y `user_question` al usuario.
   - `QUICK_QUESTION`: disponibilidad («¿estás libre…?») se responde con la agenda; otra ⇒
     `user_question`.
   - `CASUAL_CHAT`: sin hechos.
   - Informativo, spam y promoción: sin borrador.
2. **Candidatos**: esqueletos de contenido por intención (incluye variantes formales/genéricas) ×
   saludo (el más frecuente del perfil o ninguno) × cierre (el más frecuente o ninguno); la palabra de
   acuerdo («perfecto/dale/listo/va/de una/ok») se sustituye por la más usada del usuario. Orden
   determinista.
3. **Naturalidad** (0–1): 1 − 0.4 por frase prohibida − min(0.25, 0.25·desvío relativo de longitud) −
   0.3·|formalidad − perfil| − 0.15 si hay emoji y el usuario casi no los usa (< 0.2) − 0.2 si es una
   lista + 0.04 por palabra del léxico del usuario (máx. 0.12) − 0.15 si es idéntico a uno de los
   últimos 5 mensajes enviados a ese contacto.
4. **Claridad** (0–1): 0.4 + 0.5 si contiene el dato que la intención exige (hora/día/sí-no; la
   pregunta aclaratoria cuenta si pide exactamente lo que falta; charla parte de 0.9) − 0.3 por
   marcador vago («a la brevedad», «pronto», «en breve», «te comento», «estamos avanzando», «lo antes
   posible»).
5. **Filtro**: aprobado si naturalidad ≥ 0.80 y claridad ≥ 0.70; se elige el de mayor
   (naturalidad + claridad), desempate por orden. Hasta 3 descartados se guardan con motivos
   (`ROBOTIC_TONE` si hay frase prohibida, `STYLE_MISMATCH` si la naturalidad baja por estilo,
   `AMBIGUOUS` por claridad, `REPEATED`). Si ninguno pasa ⇒ sin borrador y `user_question`.
6. **Entrega**: importancia ≥ 7 ⇒ `PRIORITY_NOTIFICATION`; si no ⇒ `INBOX_BATCH`.
   `DraftReply` (`PENDING`, `generated_by="rules"`, tono por contexto, asunto «Re: …» en email).

`process_message(ctx, message, profiles, sent, day_plan=None, tasks=())` y `process_inbox(...)`
(ordenado por importancia desc) encadenan 6.1 y 6.3 y devuelven `ProcessingRecord`s.

### 6.4 Aprendizaje — `learn_from_outcome(ctx, profile, draft, sent) -> EngineResult[tuple[StyleProfile, LearningUpdate]]`

Perfil nuevo (la entrada no se muta). `validated_samples += 1`. Longitud, formalidad y emojis con
media móvil α = max(0.1, 1/(muestras+1)). Saludo y cierre del texto enviado suman 1. Si hubo edición:
palabras añadidas (no vacías) suman al léxico; cada frase del borrador ausente en el texto final suma
en `removal_counts` y con **2** eliminaciones (y ≥ 2 palabras) pasa a `banned_phrases`.

### 6.5 Ajustes tras la revisión final (vinculantes)

- **Día pedido**: «hoy», «mañana» (no «de la mañana»), «pasado mañana» y días de la semana se
  resuelven; si el día ≠ `day_plan.day` (o no hay agenda) ⇒ `user_question`, nunca un borrador. Las
  propuestas de hora y los compromisos con tareas solo usan la agenda **de hoy**.
- **Horas**: «a las 8 de la noche», «antes del mediodía»; «las N» solo tras «a/antes de/para… las».
- **Tareas**: los verbos genéricos (revisar, enviar…) no emparejan; empate ⇒ pregunta al usuario;
  tema no identificable ⇒ pregunta. Un bloque ya pasado no se promete; una entrega se promete a la
  hora de **fin** del bloque.
- **Spam**: un contacto conocido (relación o VIP) no es spam por palabras clave.
- **Estilo**: las frases base anti-robot que el usuario escribe ≥ 2 veces en un contexto no se
  prohíben; saludos y cierres se guardan con acentos; tú/usted según la formalidad del perfil
  (−0.1); hábito de saludar del contexto (−0.05).
- **Aprendizaje** (`learn_from_outcome(..., history=())`): una reescritura total (solapamiento de
  palabras < 0.2) no cuenta como eliminación; frases del historial del usuario exigen 4
  eliminaciones (no 2); se prohíben solo frases de ≥ 3 palabras o ≥ 2 con contenido; escribir una
  frase prohibida la desprohíbe.

## 7. Datos simulados y pruebas

`tests/mocks/factories.py` (funciones nuevas): `make_sent_history(user)` (~25 mensajes a Ana-jefa,
Carlos-socio, mamá, un amigo y el banco), `make_inbox(user)` (~8: el de Carlos del documento, Ana
urgente, «¿Nos vemos más tarde?», charla de mamá, pregunta de disponibilidad, banco, boletín, spam) y
`make_comm_tasks(user)`. Pruebas en `tests/engines/test_comm_*.py`; demo `scripts/demo_motor5_mensajeria.py`.

## 8. Decisiones tomadas por Claude (revisables)

Listas de palabras, pesos de importancia, fórmulas de naturalidad/claridad, umbrales (0.80/0.70, 2
eliminaciones, α mínima 0.1, 1 h de reunión, +2 h para responder), esqueletos de plantillas.
