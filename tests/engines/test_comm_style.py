"""Pruebas del Motor 5 — perfiles de estilo por contexto y puntajes de calidad."""

from datetime import date

import pytest

from jomai.core.models import ConversationContext, DailyContext
from jomai.engines.communication import build_style_profiles
from jomai.engines.communication.style import clarity, naturalness
from tests.mocks import factories as f

X = ConversationContext


@pytest.fixture
def ctx(user):
    return DailyContext(user=user, today=date(2026, 12, 2), now=f.local(2026, 12, 2, 8, 20))


@pytest.fixture
def profiles(ctx, user):
    return {p.context: p for p in build_style_profiles(ctx, f.make_sent_history(user)).data}


def test_work_profile_from_history(profiles):
    work = profiles[X.WORK]
    assert work.validated_samples == 10
    assert max(work.greetings, key=work.greetings.get) == "hola {nombre}"
    assert work.greetings["hola {nombre}"] == 8
    assert work.closings["cualquier cosa me avisas"] == 6
    assert work.emoji_rate == 0
    assert {"dale", "perfecto", "revisamos", "concreto"} <= set(work.lexicon)
    assert "en conclusion" in work.banned_phrases


def test_close_profile_uses_emojis_and_slang(profiles):
    close = profiles[X.CLOSE]
    assert close.emoji_rate == 0.9
    assert close.lexicon["listo"] == 4 and close.lexicon["epa"] == 4
    assert close.formality < profiles[X.WORK].formality < profiles[X.FORMAL].formality
    assert "por supuesto" in close.banned_phrases
    assert close.avg_words < profiles[X.WORK].avg_words


def test_defaults_without_samples(ctx):
    profiles = {p.context: p for p in build_style_profiles(ctx, []).data}
    assert set(profiles) == set(X)
    assert all(p.validated_samples == 0 and p.avg_words == 15 for p in profiles.values())
    assert [profiles[c].formality for c in (X.WORK, X.CLOSE, X.FORMAL)] == [0.6, 0.2, 0.8]


def test_robotic_phrases_are_penalized(profiles):
    robotic = ("Hola Carlos, espero que estés muy bien. Respecto a tu consulta sobre el algoritmo, "
               "te comento que estamos avanzando y te confirmaré a la brevedad.")
    assert naturalness(robotic, profiles[X.WORK], []) < 0.4


def test_users_own_text_scores_high(profiles):
    own = "Hola Carlos, dale. Revisamos el modelo de datos hoy en la tarde. Cualquier cosa me avisas."
    assert naturalness(own, profiles[X.WORK], []) >= 0.8
    assert naturalness(own, profiles[X.WORK], [own]) < naturalness(own, profiles[X.WORK], [])


def test_emoji_out_of_place(profiles):
    plain = "Hola Ana, dale. Hoy a las 10 te paso las cifras."
    assert naturalness(plain + " 😄", profiles[X.WORK], []) < naturalness(plain, profiles[X.WORK], [])


def test_clarity():
    assert clarity("Hoy a las 15:00 lo reviso y te paso el avance.", "commitment") >= 0.9
    assert clarity("Te confirmo a la brevedad.", "commitment") < 0.4
    assert clarity("¿A qué hora y dónde?", "question") >= 0.9
    assert clarity("Todo bien por aquí", "casual") == 0.9


def test_lexicon_excludes_greeting_and_closing_words(profiles):
    from jomai.engines.communication.style import characteristic_words

    words = characteristic_words(profiles[X.WORK])
    assert not {"hola", "cualquier", "cosa", "avisas"} & set(words)
    assert {"dale", "perfecto"} <= set(words)


def test_overly_courteous_is_robotic_at_work(profiles):
    text = "Por supuesto, con mucho gusto nos reunimos a las 15:00."
    assert naturalness(text, profiles[X.WORK], []) < 0.8


def test_users_own_habitual_phrase_is_not_banned(ctx, user):
    from datetime import timedelta

    from jomai.core.models import Channel, Contact, SentMessage

    client = Contact(name="Laura", address="laura@cliente.example", relationship="cliente")
    sent = [SentMessage(user_id=user.id, channel=Channel.EMAIL, recipient=client,
                        body=f"Hola Laura, te envío la versión {i}. Quedo atento a tus comentarios.",
                        sent_at=f.local(2026, 11, 1, 9) + timedelta(days=i)) for i in range(4)]
    work = next(p for p in build_style_profiles(ctx, sent).data if p.context == X.WORK)
    assert "quedo atento a tus comentarios" not in work.banned_phrases
