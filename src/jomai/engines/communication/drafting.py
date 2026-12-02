"""Etapas 3–4 del Motor 5: redacción por plantillas con doble filtro y entrega.

Qué se responde sale de los hechos (agenda del Motor 1, tareas) y nunca se inventa: si falta
un dato del remitente se pregunta; si falta uno del usuario, JomAI le pregunta a él.
Cómo se responde sale del perfil de estilo del contexto. Cada candidato pasa por el filtro
anti-robot (naturalidad ≥ 0.80) y anti-ambigüedad (claridad ≥ 0.70).
Ver ``docs/superpowers/specs/2026-12-02-motor5-mensajeria-design.md`` §6.3.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from jomai.core.models import (
    BlockKind,
    Channel,
    ConversationContext,
    DailyContext,
    DayPlan,
    DeliveryMode,
    DiscardedDraft,
    DiscardReason,
    DraftReply,
    EngineName,
    EngineResult,
    IncomingMessage,
    MessageAnalysis,
    MessageIntent,
    ProcessingRecord,
    SentMessage,
    StyleProfile,
    Task,
    TaskStatus,
    Tone,
)

from .._common import stable_id
from .classifier import PRIORITY_IMPORTANCE, classify_message
from .style import assess_naturalness, clarity, default_profile
from .text import content_words, first_name, normalize, parse_time

X, I = ConversationContext, MessageIntent

NATURALNESS_MIN = 0.80
CLARITY_MIN = 0.70
MAX_DISCARDED = 3
MEETING = timedelta(hours=1)
SLOT_STEP = timedelta(minutes=30)
ACK_WORDS = ("dale", "perfecto", "listo", "va", "ok")
DEFAULT_ACK = {X.WORK: "perfecto", X.CLOSE: "listo", X.FORMAL: "de acuerdo"}
TONE = {X.WORK: Tone.NEUTRAL, X.CLOSE: Tone.FRIENDLY, X.FORMAL: Tone.FORMAL}
BRIEF_AVG_WORDS = 10

# Esqueletos de contenido. Incluyen variantes genéricas o demasiado corteses (las que un
# asistente «por defecto» escribiría): el filtro las descarta si no suenan al usuario.
SKELETONS: dict[str, tuple[str, ...]] = {
    "meet_ok": (
        "{ack}, a las {hora} me queda bien.",
        "Sí, a las {hora} me queda bien.",
        "Por supuesto, con mucho gusto nos reunimos a las {hora}.",
        "Le confirmo mi disponibilidad para reunirnos a las {hora}. Quedo atento a sus comentarios.",
    ),
    "meet_busy": (
        "A las {hora} no puedo, ¿te sirve a las {hora2}?",
        "A las {hora} tengo algo, ¿lo movemos a las {hora2}?",
        "Lamentablemente a esa hora no me es posible, ¿podríamos reunirnos a las {hora2}?",
    ),
    "ask_time_place": (
        "{ack}, ¿a las {hora}? ¿Dónde nos vemos?",
        "{ack}, ¿a qué hora y dónde?",
        "Con mucho gusto, ¿podrías indicarme la hora y el lugar del encuentro?",
    ),
    "ask_time_place_noslot": (
        "{ack}, ¿a qué hora y dónde?",
        "Con mucho gusto, ¿podrías indicarme la hora y el lugar del encuentro?",
    ),
    "ask_time": (
        "¿Te parece a las {hora}?",
        "{ack}, ¿a qué hora te queda bien?",
        "Con gusto, ¿podrías indicarme qué hora te resulta más conveniente?",
    ),
    "ask_place": (
        "{ack}, ¿dónde nos vemos?",
        "Con mucho gusto, ¿podrías indicarme el lugar del encuentro?",
    ),
    "delivery_scheduled": (
        "Sí, hoy a las {hora} reviso {tema} y te paso el avance.",
        "{ack}, hoy a las {hora} reviso {tema} y te paso el avance.",
        "Respecto a tu consulta, te comento que estamos avanzando y te confirmaré a la brevedad.",
    ),
    "action_scheduled": (
        "{ack}, te paso {tema} hoy a las {hora}.",
        "Sí, a las {hora} te envío {tema}.",
        "Con mucho gusto, te haré llegar {tema} lo antes posible. Quedo a tu entera disposición.",
    ),
    "done": (
        "Sí, ya está listo.",
        "{ack}, ya te paso {tema}.",
        "Me complace informarte que {tema} ya se encuentra finalizado.",
    ),
    "casual": (
        "Todo bien por aquí, ¿y tú?",
        "Todo bien por aquí 😄 ¿y tú?",
        "Todo muy bien, gracias por preguntar. Espero que estés muy bien.",
    ),
}
REQUIRED = {
    "meet_ok": "time", "meet_busy": "question", "ask_time_place": "question",
    "ask_time_place_noslot": "question", "ask_time": "question", "ask_place": "question",
    "delivery_scheduled": "commitment", "action_scheduled": "commitment", "done": "commitment",
    "casual": "casual",
}


@dataclass
class DraftOutcome:
    body: str | None = None
    naturalness: float | None = None
    clarity: float | None = None
    discarded: list[DiscardedDraft] = field(default_factory=list)
    user_question: str | None = None


# ---------------------------------------------------------------------------
# Hechos: agenda y tareas
# ---------------------------------------------------------------------------


def fmt_time(moment: time | datetime) -> str:
    return f"{moment.hour}:{moment.minute:02d}"


def _busy(day_plan: DayPlan, start: datetime, end: datetime) -> bool:
    return any(b.time_range.start < end and start < b.time_range.end for b in day_plan.blocks)


def next_free_slot(
    ctx: DailyContext, day_plan: DayPlan | None, after: datetime, context: ConversationContext
) -> datetime | None:
    """Primer hueco de 1 h desde ``after`` (planes personales: fuera del horario laboral)."""
    if day_plan is None:
        return None
    tz = ZoneInfo(ctx.user.regional.timezone)
    after = after.astimezone(tz)
    bedtime = datetime.combine(day_plan.day, ctx.user.sleep.target_bedtime, tzinfo=tz)
    if bedtime <= after:
        bedtime += timedelta(days=1)
    work = ctx.user.work
    work_end = datetime.combine(day_plan.day, work.window.end, tzinfo=tz)
    start = after.replace(second=0, microsecond=0)
    start += timedelta(minutes=(-start.minute) % 30)
    if context == X.CLOSE and day_plan.day.weekday() in work.workdays:
        start = max(start, work_end)
    while start + MEETING <= bedtime:
        if not _busy(day_plan, start, start + MEETING):
            return start
        start += SLOT_STEP
    return None


def matching_task(message_text: str, tasks: Sequence[Task]) -> tuple[Task, list[str]] | None:
    """Tarea que comparte más palabras clave (≥ 4 letras) con el mensaje; devuelve las
    coincidencias de la más específica (larga) a la menos."""
    keywords = {w for w in content_words(message_text) if len(w) >= 4}
    best: tuple[int, str, Task, list[str]] | None = None
    for task in tasks:
        shared = sorted(keywords & set(content_words(task.title)), key=lambda w: (-len(w), w))
        if shared and (best is None or (len(shared), task.title) > (best[0], best[1])):
            best = (len(shared), task.title, task, shared)
    return (best[2], best[3]) if best else None


def topic_phrase(message_text: str, keyword: str) -> str:
    """«lo del algoritmo», «las cifras»… tal como lo dijo el remitente."""
    plain = normalize(message_text)
    match = re.search(rf"\b(lo del|lo de la|lo de|el|la|los|las)\s+{keyword}\w*", plain)
    if match:
        original = re.search(rf"\b{match.group(1)}\s+\w*", message_text, re.IGNORECASE)
        if original and normalize(original.group(0)) == normalize(match.group(0)):
            return original.group(0)
        return match.group(0)
    return "eso"


def _task_block(day_plan: DayPlan | None, task: Task):
    if day_plan is None:
        return None
    return next((b for b in day_plan.blocks
                 if b.kind == BlockKind.TASK and b.ref_id == task.id), None)


# ---------------------------------------------------------------------------
# Composición y filtro
# ---------------------------------------------------------------------------


def preferred_ack(profile: StyleProfile) -> str:
    used = [(profile.lexicon.get(w, 0), w) for w in ACK_WORDS]
    count, word = max(used, key=lambda cw: (cw[0], -ACK_WORDS.index(cw[1])))
    return word if count > 0 else DEFAULT_ACK[profile.context]


def _greeting_options(profile: StyleProfile, name: str | None,
                      to_contact: list[SentMessage]) -> list[str | None]:
    from .text import extract_greeting

    options: list[str | None] = []
    own = [g for m in to_contact if (g := extract_greeting(m.body, name))]
    if own:
        options.append(max(sorted(set(own)), key=own.count))
    generic = [g for g in sorted(profile.greetings, key=lambda g: (-profile.greetings[g], g))
               if "{nombre}" in g or len(g.split()) == 1 or g.startswith("buen")]
    if generic and generic[0] not in options:
        options.append(generic[0])
    options.append(None)
    return [o.replace("{nombre}", name) if o and name else o for o in options
            if not (o and "{nombre}" in o and not name)]


def _closing_options(profile: StyleProfile) -> list[str | None]:
    frequent = [c for c in sorted(profile.closings, key=lambda c: (-profile.closings[c], c))
                if profile.closings[c] >= 2]
    return [*frequent[:1], None]


def _capitalize(text: str) -> str:
    return text[:1].upper() + text[1:]


def compose(greeting: str | None, content: str, closing: str | None) -> str:
    if greeting:
        body = content if content.startswith("¿") else content[:1].lower() + content[1:]
        text = f"{_capitalize(greeting)}, {body}"
    else:
        text = _capitalize(content)
    if closing:
        text = f"{text} {_capitalize(closing)}."
    return text


def _reasons(nat, nat_score: float, cla: float) -> list[DiscardReason]:
    reasons = []
    if nat.banned_hits:
        reasons.append(DiscardReason.ROBOTIC_TONE)
    if nat.repeated:
        reasons.append(DiscardReason.REPEATED)
    if nat_score < NATURALNESS_MIN and not nat.banned_hits and not nat.repeated:
        reasons.append(DiscardReason.STYLE_MISMATCH)
    if cla < CLARITY_MIN:
        reasons.append(DiscardReason.AMBIGUOUS)
    return reasons


def filter_candidates(
    situation: str, slots: dict[str, str], profile: StyleProfile, name: str | None,
    to_contact: list[SentMessage],
) -> DraftOutcome:
    recent = [m.body for m in to_contact]
    scored = []
    order = 0
    for index, skeleton in enumerate(SKELETONS[situation]):
        content = skeleton.format(**slots)
        for greeting in _greeting_options(profile, name, to_contact):
            for closing in _closing_options(profile):
                text = compose(greeting, content, closing)
                nat = assess_naturalness(text, profile, recent)
                cla = clarity(text, REQUIRED[situation])
                scored.append((order, text, nat, cla, index))
                order += 1

    accepted = [s for s in scored if s[2].score >= NATURALNESS_MIN and s[3] >= CLARITY_MIN]
    rejected = [s for s in scored if s not in accepted]
    discarded, seen = [], set()
    for _, text, nat, cla, index in sorted(rejected, key=lambda s: s[0]):
        if index in seen:  # una muestra por plantilla: descartes variados, no variantes
            continue
        seen.add(index)
        discarded.append(DiscardedDraft(text=text, reasons=_reasons(nat, nat.score, cla),
                                        naturalness=nat.score, clarity=cla))
        if len(discarded) == MAX_DISCARDED:
            break
    if not accepted:
        return DraftOutcome(discarded=discarded)
    _, text, nat, cla, _ = max(accepted, key=lambda s: (s[2].score + s[3], -s[0]))
    return DraftOutcome(body=text, naturalness=nat.score, clarity=cla, discarded=discarded)


# ---------------------------------------------------------------------------
# Redacción
# ---------------------------------------------------------------------------


def draft_reply(
    ctx: DailyContext,
    message: IncomingMessage,
    analysis: MessageAnalysis,
    profile: StyleProfile,
    sent: Sequence[SentMessage],
    day_plan: DayPlan | None = None,
    tasks: Sequence[Task] = (),
) -> DraftOutcome:
    """Decide qué responder (hechos) y elige la redacción más natural y clara."""
    tz = ZoneInfo(ctx.user.regional.timezone)
    name = first_name(message.sender.name)
    who = name or message.sender.address
    to_contact = sorted((m for m in sent if m.recipient.address == message.sender.address),
                        key=lambda m: (m.sent_at, str(m.id)))
    ack = preferred_ack(profile)
    text = f"{message.subject or ''} {message.body}"
    intent = analysis.intent
    situation: str | None = None
    slots = {"ack": ack, "hora": "", "hora2": "", "tema": "eso"}

    if intent == I.SCHEDULING:
        asked = parse_time(text)
        if asked is not None:
            start = datetime.combine(ctx.today, asked, tzinfo=tz)
            slots["hora"] = fmt_time(asked)
            if day_plan is None:
                return DraftOutcome(user_question=f"{who} propone vernos a las {fmt_time(asked)}. "
                                                  "No tengo tu agenda de ese día: ¿te queda bien?")
            if not _busy(day_plan, start, start + MEETING):
                situation = "meet_ok"
            else:
                alternative = next_free_slot(ctx, day_plan, start, analysis.context)
                if alternative is None:
                    return DraftOutcome(user_question=f"{who} propone las {fmt_time(asked)} y "
                                                      "tu agenda está llena. ¿Qué le respondo?")
                situation, slots["hora2"] = "meet_busy", fmt_time(alternative)
        else:
            proposal = next_free_slot(ctx, day_plan, ctx.now, analysis.context)
            missing = set(analysis.missing_info)
            if {"hora", "lugar"} <= missing:
                situation = "ask_time_place" if proposal else "ask_time_place_noslot"
            elif "hora" in missing:
                situation = "ask_time"
            else:
                situation = "ask_place"
            if proposal:
                slots["hora"] = fmt_time(proposal)
            elif situation == "ask_time":
                situation = "ask_time_place_noslot"
    elif intent in (I.DELIVERY_CONFIRMATION, I.ACTION_REQUEST):
        found = matching_task(message.body, tasks)
        if found is None:
            return DraftOutcome(user_question=f"{who} pide: «{message.body.strip()}». No encuentro "
                                              "una tarea relacionada: ¿qué le respondo?")
        task, shared = found
        slots["tema"] = next((t for k in shared if (t := topic_phrase(message.body, k)) != "eso"),
                             "eso")
        block = _task_block(day_plan, task)
        if task.status == TaskStatus.DONE:
            situation = "done"
        elif block and (analysis.deadline is None or block.time_range.end <= analysis.deadline):
            situation = ("delivery_scheduled" if intent == I.DELIVERY_CONFIRMATION
                         else "action_scheduled")
            slots["hora"] = fmt_time(block.time_range.start.astimezone(tz))
        else:
            limit = (f" antes de las {fmt_time(analysis.deadline.astimezone(tz))}"
                     if analysis.deadline else "")
            return DraftOutcome(user_question=f"{who} necesita {slots['tema']}{limit} y la tarea "
                                              f"«{task.title}» no está en tu agenda a tiempo. "
                                              "¿Qué le respondo?")
    elif intent == I.CASUAL_CHAT:
        situation = "casual"
    elif intent == I.QUICK_QUESTION:
        return DraftOutcome(user_question=f"{who} pregunta: «{message.body.strip()}». "
                                          "¿Qué le respondo?")
    else:
        return DraftOutcome()

    outcome = filter_candidates(situation, slots, profile, name, to_contact)
    if outcome.body is None:
        outcome.user_question = (f"No encontré una respuesta que suene a ti para {who}. "
                                 "¿Qué le quieres decir?")
    return outcome


def _profile_for(ctx: DailyContext, profiles: Sequence[StyleProfile],
                 context: ConversationContext) -> StyleProfile:
    return next((p for p in profiles if p.context == context), None) or default_profile(ctx, context)


def process_message(
    ctx: DailyContext,
    message: IncomingMessage,
    profiles: Sequence[StyleProfile],
    sent: Sequence[SentMessage],
    day_plan: DayPlan | None = None,
    tasks: Sequence[Task] = (),
) -> EngineResult[ProcessingRecord]:
    """Etapas 1–4: análisis, perfil del contexto, redacción con doble filtro y entrega."""
    classified = classify_message(ctx, message)
    analysis, classification = classified.data
    profile = _profile_for(ctx, profiles, analysis.context)
    outcome = (draft_reply(ctx, message, analysis, profile, sent, day_plan, tasks)
               if classification.requires_reply else DraftOutcome())

    draft = None
    if outcome.body:
        tone = TONE[analysis.context]
        if message.channel == Channel.WHATSAPP and profile.avg_words < BRIEF_AVG_WORDS:
            tone = Tone.BRIEF
        subject = None
        if message.channel == Channel.EMAIL and message.subject:
            subject = message.subject if message.subject.lower().startswith("re:") \
                else f"Re: {message.subject}"
        draft = DraftReply(
            id=stable_id("draft", message.id, outcome.body), created_at=ctx.now,
            updated_at=ctx.now, user_id=ctx.user.id, message_id=message.id,
            channel=message.channel, subject=subject, body=outcome.body, tone=tone,
            generated_by="rules",
        )
    delivery = None
    if draft or outcome.user_question:
        delivery = (DeliveryMode.PRIORITY_NOTIFICATION
                    if analysis.importance >= PRIORITY_IMPORTANCE else DeliveryMode.INBOX_BATCH)
    record = ProcessingRecord(
        id=stable_id("record", message.id), created_at=ctx.now, updated_at=ctx.now,
        user_id=ctx.user.id, message_id=message.id, analysis=analysis,
        classification=classification, discarded=outcome.discarded, draft=draft,
        naturalness=outcome.naturalness, clarity=outcome.clarity, delivery=delivery,
        user_question=outcome.user_question,
    )
    return EngineResult[ProcessingRecord](
        engine=EngineName.COMMUNICATION, user_id=ctx.user.id, data=record,
        signals=classified.signals,
    )


def process_inbox(
    ctx: DailyContext,
    messages: Sequence[IncomingMessage],
    profiles: Sequence[StyleProfile],
    sent: Sequence[SentMessage],
    day_plan: DayPlan | None = None,
    tasks: Sequence[Task] = (),
) -> EngineResult[list[ProcessingRecord]]:
    """Procesa la bandeja y la ordena por importancia (desc) y hora de llegada."""
    results = [process_message(ctx, m, profiles, sent, day_plan, tasks) for m in messages]
    arrival = {m.id: (m.received_at, str(m.id)) for m in messages}
    records = sorted((r.data for r in results),
                     key=lambda r: (-r.analysis.importance, arrival[r.message_id]))
    return EngineResult[list[ProcessingRecord]](
        engine=EngineName.COMMUNICATION, user_id=ctx.user.id, data=records,
        signals=[s for r in results for s in r.signals],
    )
