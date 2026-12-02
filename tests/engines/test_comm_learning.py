"""Pruebas del Motor 5 — aprendizaje por contraste (borrador sugerido vs texto enviado)."""

from datetime import date

import pytest

from jomai.core.models import ConversationContext, DailyContext, SentMessage
from jomai.engines.communication import build_style_profiles, learn_from_outcome, process_message
from jomai.engines.daily_life import plan_day
from tests.mocks import factories as f


@pytest.fixture
def ctx(user):
    return DailyContext(user=user, today=date(2026, 12, 2), now=f.local(2026, 12, 2, 8, 20))


@pytest.fixture
def world(ctx, user):
    sent = f.make_sent_history(user)
    tasks = f.make_comm_tasks(user)
    profiles = build_style_profiles(ctx, sent).data
    work = next(p for p in profiles if p.context == ConversationContext.WORK)
    inbox = {m.external_id: m for m in f.make_inbox(user)}
    plan = plan_day(ctx, tasks, []).data
    record = process_message(ctx, inbox["wa-107"], profiles, sent, plan, tasks).data
    return {"sent": sent, "tasks": tasks, "profiles": profiles, "work": work, "plan": plan,
            "inbox": inbox, "draft": record.draft}


def _sent(user, draft, body):
    return SentMessage(user_id=user.id, channel=draft.channel, recipient=f.CARLOS, body=body,
                       sent_at=f.local(2026, 12, 2, 8, 30), from_draft_id=draft.id)


def test_approved_without_changes(ctx, user, world):
    draft, work = world["draft"], world["work"]
    profile, update = learn_from_outcome(ctx, work, draft, _sent(user, draft, draft.body)).data
    assert not update.edited and update.removed_phrases == [] and update.added_words == []
    assert profile.validated_samples == work.validated_samples + 1
    assert profile.removal_counts == work.removal_counts


def test_added_words_reinforce_lexicon(ctx, user, world):
    draft, work = world["draft"], world["work"]
    body = draft.body.replace("me queda bien", "me queda bien, chévere")
    profile, update = learn_from_outcome(ctx, work, draft, _sent(user, draft, body)).data
    assert update.edited and update.added_words == ["chevere"]
    assert profile.lexicon["chevere"] == 1


def test_phrase_removed_twice_becomes_banned_and_next_draft_avoids_it(ctx, user, world):
    draft, profile = world["draft"], world["work"]
    assert "Cualquier cosa me avisas" in draft.body
    trimmed = draft.body.replace(" Cualquier cosa me avisas.", "")
    profile, first = learn_from_outcome(ctx, profile, draft, _sent(user, draft, trimmed)).data
    assert first.removed_phrases == ["cualquier cosa me avisas"] and first.newly_banned == []
    profile, second = learn_from_outcome(ctx, profile, draft, _sent(user, draft, trimmed)).data
    assert second.newly_banned == ["cualquier cosa me avisas"]
    assert "cualquier cosa me avisas" in profile.banned_phrases

    profiles = [profile if p.context == profile.context else p for p in world["profiles"]]
    again = process_message(ctx, world["inbox"]["wa-107"], profiles, world["sent"], world["plan"],
                            world["tasks"]).data
    assert again.draft is not None and "cualquier cosa" not in again.draft.body.lower()


def test_shortening_lowers_average_length(ctx, user, world):
    draft, work = world["draft"], world["work"]
    profile, update = learn_from_outcome(ctx, work, draft, _sent(user, draft, "Dale, a las 3.")).data
    assert profile.avg_words < work.avg_words
    assert update.avg_words_after < update.avg_words_before


def test_case_or_spacing_only_is_not_an_edit(ctx, user, world):
    draft, work = world["draft"], world["work"]
    body = "  " + draft.body.upper() + "  "
    profile, update = learn_from_outcome(ctx, work, draft, _sent(user, draft, body)).data
    assert not update.edited and profile.banned_phrases == work.banned_phrases


def test_input_profile_not_mutated(ctx, user, world):
    draft, work = world["draft"], world["work"]
    snapshot = work.model_copy(deep=True)
    learn_from_outcome(ctx, work, draft, _sent(user, draft, "Dale, a las 3."))
    assert work == snapshot


def test_changing_a_fact_does_not_ban_the_phrase(ctx, user, world):
    draft, profile = world["draft"], world["work"]
    changed = draft.body.replace("15:00", "16:00")
    for _ in range(2):
        profile, update = learn_from_outcome(ctx, profile, draft, _sent(user, draft, changed)).data
    assert update.newly_banned == []
    assert not any("15:00" in p or "queda bien" in p for p in profile.banned_phrases)


def test_full_rewrites_do_not_ban_users_own_phrases(ctx, user, world):
    close = next(p for p in world["profiles"] if p.context == ConversationContext.CLOSE)
    mom = world["inbox"]["wa-106"]
    profiles = world["profiles"]
    for body in ("Bien ma, aquí trabajando 😘", "Bien ma, cansado pero bien ❤️",
                 "Bien ma, todo tranquilo 😘"):
        record = process_message(ctx, mom, profiles, world["sent"], world["plan"],
                                 world["tasks"]).data
        assert record.draft is not None, "dejó de redactar"
        out = SentMessage(user_id=user.id, channel=mom.channel, recipient=f.MAMA, body=body,
                          sent_at=f.local(2026, 12, 2, 9), from_draft_id=record.draft.id)
        close, _ = learn_from_outcome(ctx, close, record.draft, out,
                                      history=world["sent"]).data
        profiles = [close if p.context == close.context else p for p in profiles]
    assert "y tu" not in close.banned_phrases
    assert "todo bien por aqui" not in close.banned_phrases


def test_writing_a_banned_phrase_again_unbans_it(ctx, user, world):
    draft, profile = world["draft"], world["work"]
    trimmed = draft.body.replace(" Cualquier cosa me avisas.", "")
    for _ in range(2):
        profile, _ = learn_from_outcome(ctx, profile, draft, _sent(user, draft, trimmed)).data
    assert "cualquier cosa me avisas" in profile.banned_phrases
    profile, _ = learn_from_outcome(ctx, profile, draft, _sent(user, draft, draft.body)).data
    assert "cualquier cosa me avisas" not in profile.banned_phrases


def test_users_own_phrase_needs_twice_the_removals(ctx, user, world):
    draft, profile = world["draft"], world["work"]
    trimmed = draft.body.replace(" Cualquier cosa me avisas.", "")
    bans = []
    for _ in range(4):
        profile, update = learn_from_outcome(ctx, profile, draft, _sent(user, draft, trimmed),
                                             history=world["sent"]).data
        bans.append(update.newly_banned)
    assert bans == [[], [], [], ["cualquier cosa me avisas"]]
