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
