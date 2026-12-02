"""Pruebas del Motor 5 — análisis de contexto, intención e importancia."""

from datetime import date, time

import pytest

from jomai.core.models import (
    Channel,
    Contact,
    ConversationContext,
    DailyContext,
    EngineName,
    IncomingMessage,
    MessageCategory,
    MessageIntent,
    SignalType,
)
from jomai.engines.communication import classify_message
from jomai.engines.communication.text import parse_time
from tests.mocks import factories as f

X, I = ConversationContext, MessageIntent


@pytest.fixture
def ctx(user):
    return DailyContext(user=user, today=date(2026, 12, 2), now=f.local(2026, 12, 2, 8, 20))


@pytest.fixture
def inbox(user):
    return {m.external_id: m for m in f.make_inbox(user)}


def _run(ctx, message):
    result = classify_message(ctx, message)
    analysis, classification = result.data
    return result, analysis, classification


def test_carlos_from_user_document(ctx, inbox):
    result, a, c = _run(ctx, inbox["wa-104"])
    assert (a.context, a.intent, a.importance) == (X.WORK, I.DELIVERY_CONFIRMATION, 8.5)
    assert a.requires_immediate_action and c.requires_reply
    assert c.category == MessageCategory.URGENT
    [signal] = result.signals
    assert signal.type == SignalType.URGENT_MESSAGE and signal.severity == 0.85
    assert signal.source == EngineName.COMMUNICATION


def test_boss_urgent_with_deadline(ctx, inbox):
    _, a, c = _run(ctx, inbox["gm-201"])
    assert (a.context, a.intent, a.importance) == (X.WORK, I.ACTION_REQUEST, 10)
    assert a.deadline == f.local(2026, 12, 2, 9)
    assert c.suggested_reply_by == a.deadline
    assert c.category == MessageCategory.URGENT and c.priority == "critical"
    assert c.reasons


def test_spam_and_promotion(ctx, inbox):
    result, a, c = _run(ctx, inbox["wa-779"])
    assert c.is_spam and c.category == MessageCategory.SPAM
    assert a.importance == 1 and not c.requires_reply and result.signals == []
    _, a, c = _run(ctx, inbox["gm-203"])
    assert c.category == MessageCategory.PROMOTIONAL and not c.is_spam and not c.requires_reply


def test_ambiguous_meeting_from_friend(ctx, inbox):
    _, a, c = _run(ctx, inbox["wa-105"])
    assert (a.context, a.intent) == (X.CLOSE, I.SCHEDULING)
    assert a.missing_info == ["hora", "lugar"]
    assert c.category == MessageCategory.PERSONAL


def test_mom_casual(ctx, inbox):
    _, a, c = _run(ctx, inbox["wa-106"])
    assert (a.context, a.intent, a.importance) == (X.CLOSE, I.CASUAL_CHAT, 2)
    assert c.category == MessageCategory.PERSONAL and c.requires_reply


def test_work_meeting_with_time_needs_no_place(ctx, inbox):
    _, a, _ = _run(ctx, inbox["wa-107"])
    assert (a.intent, a.missing_info) == (I.SCHEDULING, [])


def test_bank_informational(ctx, inbox):
    _, a, c = _run(ctx, inbox["gm-202"])
    assert (a.context, a.intent) == (X.FORMAL, I.INFORMATIONAL)
    assert c.category == MessageCategory.INFORMATIONAL and not c.requires_reply


def test_unknown_relationship_is_formal(ctx, inbox):
    _, a, c = _run(ctx, inbox["gm-204"])
    assert (a.context, a.intent) == (X.FORMAL, I.ACTION_REQUEST)
    assert c.category == MessageCategory.ACTION_REQUIRED


@pytest.mark.parametrize("body", ["", "👍", "   "])
def test_empty_or_emoji_only(ctx, user, body):
    message = IncomingMessage(user_id=user.id, channel=Channel.WHATSAPP, external_id="x",
                              sender=Contact(name="Luis", address="+58416", relationship="amigo"),
                              body=body, received_at=f.local(2026, 12, 2, 8))
    _, a, c = _run(ctx, message)
    assert a.intent == I.INFORMATIONAL and not c.requires_reply


@pytest.mark.parametrize("text, expected", [
    ("antes de las 9am", time(9)), ("a las 5", time(17)), ("a las 17:30", time(17, 30)),
    ("hoy a las 3pm", time(15)), ("a las 9:30", time(9, 30)), ("sin hora", None),
])
def test_parse_time(text, expected):
    assert parse_time(text) == expected


def test_work_scheduling_is_action_required(ctx, inbox):
    _, _, c = _run(ctx, inbox["wa-108"])
    assert c.category == MessageCategory.ACTION_REQUIRED
