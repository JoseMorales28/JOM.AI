"""Pruebas del Motor 5 — redacción con doble filtro (anti-ambigüedad y anti-robot)."""

from datetime import date

import pytest

from jomai.core.models import (
    ApprovalStatus,
    DailyContext,
    DeliveryMode,
    DiscardReason,
    SentMessage,
)
from jomai.engines.communication import build_style_profiles, process_inbox, process_message
from jomai.engines.communication.style import BASE_ROBOTIC_PHRASES
from jomai.engines.communication.text import contains_phrase
from jomai.engines.daily_life import plan_day
from tests.mocks import factories as f


@pytest.fixture
def ctx(user):
    return DailyContext(user=user, today=date(2026, 12, 2), now=f.local(2026, 12, 2, 8, 20))


@pytest.fixture
def world(ctx, user):
    sent = f.make_sent_history(user)
    tasks = f.make_comm_tasks(user)
    return {
        "sent": sent,
        "tasks": tasks,
        "profiles": build_style_profiles(ctx, sent).data,
        "plan": plan_day(ctx, tasks, []).data,  # algoritmo 9:00–10:30; cifras no cabe antes de 9
        "inbox": {m.external_id: m for m in f.make_inbox(user)},
    }


def _process(ctx, world, ext_id, **overrides):
    args = {"profiles": world["profiles"], "sent": world["sent"], "day_plan": world["plan"],
            "tasks": world["tasks"], **overrides}
    return process_message(ctx, world["inbox"][ext_id], **args).data


def test_carlos_reply_like_user_document(ctx, world):
    record = _process(ctx, world, "wa-104")
    draft = record.draft
    assert draft.body == ("Hola Carlos, dale, hoy a las 9:00 reviso lo del algoritmo y te paso "
                          "el avance.")
    assert draft.status == ApprovalStatus.PENDING and draft.generated_by == "rules"
    assert record.naturalness >= 0.8 and record.clarity >= 0.7
    assert record.delivery == DeliveryMode.PRIORITY_NOTIFICATION
    robotic = [d for d in record.discarded if DiscardReason.ROBOTIC_TONE in d.reasons]
    assert any("a la brevedad" in d.text for d in robotic)


def test_ambiguous_plan_gets_clarifying_question(ctx, world):
    record = _process(ctx, world, "wa-105")
    body = record.draft.body
    assert "?" in body and "17:00" in body and "dónde" in body.lower()
    assert record.delivery == DeliveryMode.INBOX_BATCH


def test_availability_answered_with_agenda(ctx, world):
    free = _process(ctx, world, "wa-107").draft.body
    assert "15:00 me queda bien" in free and free.startswith("Hola Carlos")
    busy = _process(ctx, world, "wa-108").draft.body
    assert "9:30 no puedo" in busy and "10:30" in busy


def test_never_invents_missing_facts(ctx, world):
    ana = _process(ctx, world, "gm-201")
    assert ana.draft is None and "las cifras" in ana.user_question
    assert ana.delivery == DeliveryMode.PRIORITY_NOTIFICATION
    pedro = _process(ctx, world, "gm-204")
    assert pedro.draft is None and "cotización" in pedro.user_question


def test_no_reply_for_spam_promo_informational(ctx, world):
    for ext in ("wa-779", "gm-203", "gm-202"):
        record = _process(ctx, world, ext)
        assert record.draft is None and record.user_question is None and record.delivery is None


def test_close_context_keeps_close_style(ctx, world):
    body = _process(ctx, world, "wa-106").draft.body
    assert "estimad" not in body.lower() and "gracias por preguntar" not in body.lower()


def test_empty_profiles_use_defaults(ctx, world):
    record = _process(ctx, world, "wa-107", profiles=[], sent=[])
    assert record.draft is not None and "15:00" in record.draft.body


def test_does_not_repeat_last_message_to_contact(ctx, world, user):
    first = _process(ctx, world, "wa-107").draft.body
    echo = SentMessage(user_id=user.id, channel=world["inbox"]["wa-107"].channel,
                       recipient=f.CARLOS, body=first, sent_at=f.local(2026, 12, 1, 20))
    second = _process(ctx, world, "wa-107", sent=[*world["sent"], echo]).draft.body
    assert second != first


def test_no_draft_contains_banned_phrases(ctx, world):
    records = process_inbox(ctx, list(world["inbox"].values()), world["profiles"], world["sent"],
                            world["plan"], world["tasks"]).data
    banned = {p for prof in world["profiles"] for p in prof.banned_phrases} | set(
        BASE_ROBOTIC_PHRASES)
    for r in records:
        if r.draft:
            assert not any(contains_phrase(r.draft.body, p) for p in banned), r.draft.body


def test_inbox_sorted_by_importance_and_deterministic(ctx, world):
    args = (ctx, list(world["inbox"].values()), world["profiles"], world["sent"], world["plan"],
            world["tasks"])
    a, b = process_inbox(*args), process_inbox(*args)
    importances = [r.analysis.importance for r in a.data]
    assert importances == sorted(importances, reverse=True)
    assert a.data == b.data and a.signals == b.signals


# --- Correcciones de la revisión final ---------------------------------------


def _incoming(user, body, contact=None, channel=None):
    from jomai.core.models import Channel, IncomingMessage

    return IncomingMessage(user_id=user.id, channel=channel or Channel.WHATSAPP,
                           external_id="t", sender=contact or f.CARLOS, body=body,
                           received_at=f.local(2026, 12, 2, 8, 15))


def _proc(ctx, world, message, **overrides):
    args = {"profiles": world["profiles"], "sent": world["sent"], "day_plan": world["plan"],
            "tasks": world["tasks"], **overrides}
    return process_message(ctx, message, **args).data


@pytest.mark.parametrize("body", ["¿Nos vemos mañana a las 9:30?", "¿Nos vemos mañana a las 4pm?",
                                  "¿Podemos vernos el viernes a las 9:30?"])
def test_other_day_without_its_agenda_asks_user(ctx, world, user, body):
    record = _proc(ctx, world, _incoming(user, body))
    assert record.draft is None and record.user_question


def test_tomorrow_without_time_does_not_propose_today_slot(ctx, world, user):
    record = _proc(ctx, world, _incoming(user, "¿Nos vemos mañana?", contact=f.LUIS))
    assert record.draft is None or "17:00" not in record.draft.body


def test_plan_of_another_day_is_not_today(ctx, world, user):
    tomorrow = world["plan"].model_copy(update={"day": date(2026, 12, 3)})
    record = _proc(ctx, world, world["inbox"]["wa-104"], day_plan=tomorrow)
    assert record.draft is None and record.user_question


def test_generic_verb_does_not_match_task(ctx, world, user):
    from jomai.core.models import Task, TaskCategory

    tasks = [Task(user_id=user.id, title="Revisar facturas de proveedores",
                  category=TaskCategory.WORK, estimated_minutes=60)]
    plan = plan_day(ctx, tasks, []).data
    record = _proc(ctx, world, _incoming(user, "Oye, ¿pudiste revisar lo del contrato?"),
                   tasks=tasks, day_plan=plan)
    assert record.draft is None and record.user_question


def test_ambiguous_tasks_ask_user(ctx, world, user):
    from jomai.core.models import Task, TaskStatus

    done = Task(user_id=user.id, title="Revisar el algoritmo de velas", status=TaskStatus.DONE)
    record = _proc(ctx, world, world["inbox"]["wa-104"], tasks=[*world["tasks"], done])
    assert record.draft is None and "algoritmo" in record.user_question


def test_past_block_is_not_promised(ctx, world):
    later = ctx.model_copy(update={"now": f.local(2026, 12, 2, 15)})
    record = _proc(later, world, world["inbox"]["wa-104"])
    assert record.draft is None and record.user_question


def test_action_promises_block_end_and_formal_usted(ctx, world, user):
    from jomai.core.models import Channel, Contact, Task, TaskCategory

    tasks = [Task(user_id=user.id, title="Enviar cotización del servicio",
                  category=TaskCategory.WORK, estimated_minutes=60, urgency=5, impact=5)]
    plan = plan_day(ctx, tasks, []).data  # 9:00–10:00
    pedro = Contact(name="Pedro Gómez", address="pedro@cliente.example")
    message = _incoming(user, "Buenos días, ¿me podría enviar la cotización del servicio?",
                        contact=pedro, channel=Channel.EMAIL)
    body = _proc(ctx, world, message, tasks=tasks, day_plan=plan).draft.body
    assert "10:00" in body and "9:00" not in body
    assert "días" in body and "te paso" not in body


def test_inbox_signals_follow_record_order(ctx, world):
    inbox = list(world["inbox"].values())
    args = (world["profiles"], world["sent"], world["plan"], world["tasks"])
    a = process_inbox(ctx, inbox, *args).signals
    b = process_inbox(ctx, list(reversed(inbox)), *args).signals
    assert a == b
