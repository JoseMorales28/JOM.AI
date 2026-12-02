"""Etapa 1 del Motor 5: contexto relacional, intención e índice de importancia (1–10).

Ver ``docs/superpowers/specs/2026-12-02-motor5-mensajeria-design.md`` §6.1.
"""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from jomai.core.models import (
    Contact,
    ConversationContext,
    DailyContext,
    EngineName,
    EngineResult,
    IncomingMessage,
    MessageAnalysis,
    MessageCategory,
    MessageClassification,
    MessageIntent,
    PriorityLevel,
    SignalType,
)

from .._common import make_signal
from .text import contains_phrase, normalize, parse_time

X, I = ConversationContext, MessageIntent

WORK_RELATIONS = frozenset({"jefe", "jefa", "socio", "socia", "cliente", "colega", "trabajo",
                            "companero", "companera", "proveedor"})
CLOSE_RELATIONS = frozenset({"familia", "mama", "papa", "hermano", "hermana", "amigo", "amiga",
                             "pareja", "esposa", "esposo", "hijo", "hija", "primo", "prima",
                             "tio", "tia", "abuela", "abuelo"})
KEY_RELATIONS = frozenset({"jefe", "jefa", "socio", "socia", "cliente"})

SPAM_PHRASES = ("gana dinero", "dinero facil", "haz clic", "has ganado", "premio", "felicidades",
                "ganaste", "inversion garantizada", "click aqui")
PROMO_PHRASES = ("oferta", "descuento", "suscripcion", "darte de baja", "newsletter",
                 "promocion", "solo por hoy", "cupon")
INTENT_PHRASES: tuple[tuple[MessageIntent, tuple[str, ...]], ...] = (
    (I.SCHEDULING, ("nos vemos", "quedamos", "a que hora", "estas libre", "tienes tiempo",
                    "cuadramos", "podemos vernos", "nos reunimos", "te queda bien")),
    (I.DELIVERY_CONFIRMATION, ("pudiste", "lo dejamos listo", "como vas con", "avance",
                               "ya terminaste", "ya revisaste", "como va lo de")),
    (I.ACTION_REQUEST, ("necesito", "me envias", "me mandas", "me pasas", "puedes", "podrias",
                        "podria", "por favor", "me ayudas", "envia", "manda")),
    (I.CASUAL_CHAT, ("como estas", "que tal", "como va todo", "como te va", "que mas",
                     "como amaneciste", "que haces")),
)
BASE_IMPORTANCE = {I.ACTION_REQUEST: 5.0, I.DELIVERY_CONFIRMATION: 5.0, I.SCHEDULING: 4.0,
                   I.QUICK_QUESTION: 3.0, I.CASUAL_CHAT: 2.0, I.INFORMATIONAL: 2.0}
CRITICAL_TOPICS = ("dinero", "pago", "factura", "salud", "medico", "clinica", "contrato",
                   "reunion", "hospital", "deuda", "transferencia")
PLACE_WORDS = ("en casa", "en la oficina", "en el", "en la", "llamada", "zoom", "meet", "por aqui")
SPAM_THRESHOLD = 0.6
URGENT_IMPORTANCE = 8.5
PRIORITY_IMPORTANCE = 7.0
REPLY_WINDOW = timedelta(hours=2)


def context_of(message: IncomingMessage) -> ConversationContext:
    return context_for_contact(message.sender)


def context_for_contact(contact: Contact) -> ConversationContext:
    """Contexto relacional por la relación del contacto (desconocida ⇒ formal)."""
    relation = normalize(contact.relationship or "")
    if relation in WORK_RELATIONS:
        return X.WORK
    if relation in CLOSE_RELATIONS:
        return X.CLOSE
    return X.FORMAL


def spam_score(message: IncomingMessage, text: str) -> float:
    score = 0.4 * sum(1 for p in SPAM_PHRASES if contains_phrase(text, p))
    if not message.sender.name and not message.sender.relationship:
        score += 0.2
    if "http" in text.lower() or "www." in text.lower():
        score += 0.2
    return min(score, 1.0)


def intent_of(text: str) -> MessageIntent:
    for intent, phrases in INTENT_PHRASES:
        if any(contains_phrase(text, p) for p in phrases):
            return intent
    return I.QUICK_QUESTION if "?" in text else I.INFORMATIONAL


def deadline_of(text: str, received: datetime, tz: ZoneInfo) -> datetime | None:
    norm = normalize(text)
    local = received.astimezone(tz)
    day = local.date() + timedelta(days=1 if " manana" in f" {norm}" else 0)
    moment = parse_time(text)
    if moment is not None:
        deadline = datetime.combine(day, moment, tzinfo=tz)
        return deadline if deadline > local else deadline + timedelta(days=1)
    if " hoy" in f" {norm}" or " manana" in f" {norm}":
        return datetime.combine(day, time(23, 59), tzinfo=tz)
    return None


def _category(analysis: MessageAnalysis, spam: bool, promo: bool) -> MessageCategory:
    if spam:
        return MessageCategory.SPAM
    if promo:
        return MessageCategory.PROMOTIONAL
    if analysis.importance >= URGENT_IMPORTANCE:
        return MessageCategory.URGENT
    if analysis.intent in (I.ACTION_REQUEST, I.DELIVERY_CONFIRMATION):
        return MessageCategory.ACTION_REQUIRED
    if analysis.context == X.CLOSE and analysis.intent != I.INFORMATIONAL:
        return MessageCategory.PERSONAL
    return MessageCategory.INFORMATIONAL


def classify_message(
    ctx: DailyContext, message: IncomingMessage
) -> EngineResult[tuple[MessageAnalysis, MessageClassification]]:
    """Analiza un mensaje entrante: contexto, intención, importancia, plazo y datos faltantes."""
    tz = ZoneInfo(ctx.user.regional.timezone)
    text = f"{message.subject or ''}\n{message.body}".strip()
    context = context_of(message)
    reasons: list[str] = []

    spam = spam_score(message, text) >= SPAM_THRESHOLD
    promo = not spam and any(contains_phrase(text, p) for p in PROMO_PHRASES)
    intent = I.INFORMATIONAL if (spam or promo) else intent_of(text)
    deadline = None if (spam or promo) else deadline_of(text, message.received_at, tz)

    if spam or promo:
        importance = 1.0
        reasons.append("Spam detectado." if spam else "Mensaje promocional.")
    else:
        importance = BASE_IMPORTANCE[intent]
        relation = normalize(message.sender.relationship or "")
        if relation in KEY_RELATIONS or message.sender.is_vip:
            importance += 2
            reasons.append(f"Remitente clave ({message.sender.relationship or 'VIP'}).")
        if deadline is not None:
            importance += 1.5
            reasons.append(f"Tiene plazo: {deadline.astimezone(tz):%d/%m %H:%M}.")
        if contains_phrase(text, "urgente"):
            importance += 1.5
            reasons.append("Marcado como urgente.")
        if any(contains_phrase(text, t) for t in CRITICAL_TOPICS):
            importance += 1.5
            reasons.append("Tema crítico (dinero, salud, trabajo o compromisos).")
        importance = min(importance, 10.0)
    reasons.insert(0, f"Contexto {context.value}, intención {intent.value}.")

    missing: list[str] = []
    if intent == I.SCHEDULING:
        if parse_time(text) is None:
            missing.append("hora")
        if context == X.CLOSE and not any(contains_phrase(text, p) for p in PLACE_WORDS):
            missing.append("lugar")

    analysis = MessageAnalysis(
        message_id=message.id, context=context, intent=intent, importance=importance,
        requires_immediate_action=importance >= PRIORITY_IMPORTANCE, missing_info=missing,
        deadline=deadline,
    )
    requires_reply = not (spam or promo) and intent != I.INFORMATIONAL
    reply_by = deadline or (
        message.received_at + REPLY_WINDOW
        if requires_reply and importance >= PRIORITY_IMPORTANCE else None
    )
    classification = MessageClassification(
        message_id=message.id,
        priority=PriorityLevel.from_score(importance / 10),
        category=_category(analysis, spam, promo),
        urgency_score=round(importance / 10, 4),
        requires_reply=requires_reply,
        is_spam=spam,
        reasons=reasons,
        suggested_reply_by=reply_by,
    )
    signals = []
    if not (spam or promo) and importance >= URGENT_IMPORTANCE:
        signals.append(make_signal(
            ctx, EngineName.COMMUNICATION, SignalType.URGENT_MESSAGE, round(importance / 10, 4),
            [message.id],
            {"channel": message.channel.value, "sender": message.sender.name or
             message.sender.address, "intent": intent.value, "importance": importance},
        ))
    return EngineResult[tuple[MessageAnalysis, MessageClassification]](
        engine=EngineName.COMMUNICATION, user_id=ctx.user.id, data=(analysis, classification),
        signals=signals,
    )
