"""Motor 5 — Clasificación de mensajes y borradores (Email y WhatsApp)."""

import uuid
from enum import StrEnum

from pydantic import AwareDatetime, Field

from .base import ApprovalStatus, JomModel, PriorityLevel, Score, UserOwned


class Channel(StrEnum):
    EMAIL = "email"
    WHATSAPP = "whatsapp"


class Contact(JomModel):
    name: str | None = None
    address: str = Field(description="Email o número de teléfono E.164.")
    is_vip: bool = False
    relationship: str | None = Field(default=None, description="jefe, familia, cliente...")


class IncomingMessage(UserOwned):
    channel: Channel
    external_id: str = Field(description="Id del mensaje en Gmail/Graph/WhatsApp.")
    thread_id: str | None = None
    sender: Contact
    subject: str | None = None
    body: str
    received_at: AwareDatetime
    attachments_count: int = Field(default=0, ge=0)
    language: str = "es"


class MessageCategory(StrEnum):
    URGENT = "urgent"
    ACTION_REQUIRED = "action_required"
    PERSONAL = "personal"
    INFORMATIONAL = "informational"
    PROMOTIONAL = "promotional"
    SPAM = "spam"


class MessageClassification(JomModel):
    message_id: uuid.UUID
    priority: PriorityLevel
    category: MessageCategory
    urgency_score: Score
    requires_reply: bool
    is_spam: bool = False
    reasons: list[str] = Field(
        default_factory=list, description="Explicación legible de la decisión."
    )
    suggested_reply_by: AwareDatetime | None = None


class Tone(StrEnum):
    FORMAL = "formal"
    NEUTRAL = "neutral"
    FRIENDLY = "friendly"
    BRIEF = "brief"


class DraftReply(UserOwned):
    """Borrador listo para aprobación con un toque. Nunca se envía solo."""

    message_id: uuid.UUID
    channel: Channel
    subject: str | None = None
    body: str = Field(min_length=1)
    tone: Tone = Tone.NEUTRAL
    generated_by: str = Field(default="rules", description="'rules' o 'llm:<modelo>'.")
    status: ApprovalStatus = ApprovalStatus.PENDING
    edited_by_user: bool = False


# ---------------------------------------------------------------------------
# Motor de mensajería: contexto, estilo del usuario y registro de procesamiento
# ---------------------------------------------------------------------------


class ConversationContext(StrEnum):
    """Contexto relacional: cada uno tiene su propio estilo (nunca se mezclan)."""

    WORK = "work"  # jefe, socios, clientes, colegas
    CLOSE = "close"  # familia y amigos
    FORMAL = "formal"  # bancos, servicios, desconocidos


class MessageIntent(StrEnum):
    ACTION_REQUEST = "action_request"
    DELIVERY_CONFIRMATION = "delivery_confirmation"  # seguimiento de una entrega y su plazo
    SCHEDULING = "scheduling"  # coordinar hora/lugar
    QUICK_QUESTION = "quick_question"
    CASUAL_CHAT = "casual_chat"
    INFORMATIONAL = "informational"  # no requiere respuesta


class DiscardReason(StrEnum):
    ROBOTIC_TONE = "robotic_tone"  # frase prefabricada o prohibida
    STYLE_MISMATCH = "style_mismatch"  # longitud/formalidad/emojis ajenos al usuario
    AMBIGUOUS = "ambiguous"  # no responde con un dato concreto
    REPEATED = "repeated"  # idéntico a algo que el usuario ya envió


class DeliveryMode(StrEnum):
    PRIORITY_NOTIFICATION = "priority_notification"  # listo para aprobar con un toque
    INBOX_BATCH = "inbox_batch"  # agrupado en la bandeja unificada


class SentMessage(UserOwned):
    """Mensaje escrito y enviado por el usuario: fuente de su estilo real."""

    channel: Channel
    recipient: Contact
    body: str = Field(min_length=1)
    sent_at: AwareDatetime
    thread_id: str | None = None
    in_reply_to: uuid.UUID | None = None
    from_draft_id: uuid.UUID | None = Field(
        default=None, description="Si salió de un borrador de JomAI (aprobado o editado)."
    )


class StyleProfile(UserOwned):
    """Personalidad del usuario en un contexto (aprende de su historial y sus ediciones)."""

    context: ConversationContext
    avg_words: float = Field(ge=0)
    formality: Score
    emoji_rate: Score
    greetings: dict[str, int] = Field(default_factory=dict)
    closings: dict[str, int] = Field(default_factory=dict)
    lexicon: dict[str, int] = Field(default_factory=dict)
    banned_phrases: list[str] = Field(default_factory=list)
    removal_counts: dict[str, int] = Field(
        default_factory=dict, description="Veces que el usuario borró cada frase sugerida."
    )
    validated_samples: int = Field(default=0, ge=0)


class MessageAnalysis(JomModel):
    """Etapa 1: contexto, intención e importancia (1–10) de un mensaje entrante."""

    message_id: uuid.UUID
    context: ConversationContext
    intent: MessageIntent
    importance: float = Field(ge=1, le=10)
    requires_immediate_action: bool
    missing_info: list[str] = Field(default_factory=list)
    deadline: AwareDatetime | None = None


class DiscardedDraft(JomModel):
    text: str
    reasons: list[DiscardReason]
    naturalness: Score
    clarity: Score


class ProcessingRecord(UserOwned):
    """Registro completo del procesamiento de un mensaje (etapas 1–4)."""

    message_id: uuid.UUID
    analysis: MessageAnalysis
    classification: MessageClassification
    discarded: list[DiscardedDraft] = Field(default_factory=list)
    draft: DraftReply | None = None
    naturalness: Score | None = None
    clarity: Score | None = None
    delivery: DeliveryMode | None = None
    user_question: str | None = Field(
        default=None, description="Lo que JomAI necesita saber del usuario para responder."
    )


class LearningUpdate(JomModel):
    """Etapa 5: lo aprendido al comparar el borrador con lo que el usuario envió."""

    context: ConversationContext
    edited: bool
    added_words: list[str] = Field(default_factory=list)
    removed_phrases: list[str] = Field(default_factory=list)
    newly_banned: list[str] = Field(default_factory=list)
    avg_words_before: float
    avg_words_after: float
