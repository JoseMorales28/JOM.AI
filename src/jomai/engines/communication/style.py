"""Etapa 2 del Motor 5: personalidad por contexto y puntajes de naturalidad y claridad.

El perfil se construye con los mensajes que el usuario escribió (su estilo real) y se
afina con cada borrador aprobado o editado (``learning.py``).
Ver ``docs/superpowers/specs/2026-12-02-motor5-mensajeria-design.md`` §6.2–6.3.
"""

import re
from collections import Counter
from dataclasses import dataclass

from jomai.core.models import (
    ConversationContext,
    DailyContext,
    EngineName,
    EngineResult,
    SentMessage,
    StyleProfile,
)

from .._common import stable_id
from .classifier import context_for_contact
from .text import (
    contains_phrase,
    content_words,
    extract_closing,
    extract_greeting,
    first_name,
    formality_of,
    has_emoji,
    normalize,
    parse_time,
    words,
)

X = ConversationContext

BASE_ROBOTIC_PHRASES = (
    "espero que te encuentres bien", "espero que te encuentres muy bien",
    "espero que este mensaje te encuentre bien", "espero que estes bien",
    "espero que estes muy bien", "quedo a tu entera disposicion", "quedo a su entera disposicion",
    "quedo atento a sus comentarios", "quedo atento a tus comentarios", "en conclusion",
    "a la brevedad", "no dudes en contactarme", "te comento que", "respecto a tu consulta",
    "sin otro particular", "es un placer saludarte", "me complace informarte",
)
CONTEXT_BANNED = {
    X.CLOSE: ("por supuesto", "con mucho gusto", "con mucho gusto te ayudo", "estimado",
              "estimada", "cordialmente"),
    X.WORK: ("cordialmente", "atentamente", "por supuesto", "con mucho gusto",
             "me complace"),
    X.FORMAL: (),
}
DEFAULT_AVG_WORDS = 15.0
DEFAULT_FORMALITY = {X.WORK: 0.6, X.CLOSE: 0.2, X.FORMAL: 0.8}
VAGUE_MARKERS = ("a la brevedad", "pronto", "en breve", "te comento", "estamos avanzando",
                 "lo antes posible", "te confirmo luego", "mas adelante", "ya veremos")
DAY_WORDS = ("hoy", "manana", "lunes", "martes", "miercoles", "jueves", "viernes", "sabado",
             "domingo")
DONE_MARKERS = ("ya esta", "ya lo", "ya te", "ya quedo")
LIST_PATTERN = re.compile(r"^\s*([-•*]|\d+\.)\s", re.MULTILINE)
GENERIC_GREETING_WORDS = frozenset({"hola", "buenos", "buenas", "dias", "tardes", "noches",
                                    "estimado", "estimada"})
"""Saludos genéricos: no son léxico propio (pero «epa» sí lo es)."""
TUTEO_WORDS = frozenset({"te", "tu", "ti", "contigo", "tienes", "puedes", "quieres"})
USTED_WORDS = frozenset({"usted", "ustedes", "le", "les"})
REGISTER_FORMAL, REGISTER_INFORMAL = 0.7, 0.3
REGISTER_PENALTY = 0.1
GREETING_HABIT_HIGH, GREETING_HABIT_LOW = 0.5, 0.2
GREETING_HABIT_PENALTY = 0.05
CHARACTERISTIC_MIN = 2
"""Veces que una palabra debe aparecer para considerarse léxico propio del usuario."""

# Pesos de naturalidad
BANNED_PENALTY = 0.4
LENGTH_MAX_PENALTY = 0.25
FORMALITY_WEIGHT = 0.3
EMOJI_PENALTY = 0.15
LIST_PENALTY = 0.2
LEXICON_BONUS, LEXICON_MAX_BONUS = 0.04, 0.12
REPEAT_PENALTY = 0.15
RECENT_WINDOW = 5


@dataclass(frozen=True)
class Naturalness:
    score: float
    banned_hits: tuple[str, ...]
    repeated: bool


def characteristic_words(profile: StyleProfile) -> list[str]:
    """Léxico propio ordenado por frecuencia (desc) y luego alfabético."""
    return sorted((w for w, n in profile.lexicon.items() if n >= CHARACTERISTIC_MIN),
                  key=lambda w: (-profile.lexicon[w], w))


def assess_naturalness(text: str, profile: StyleProfile, recent: list[str]) -> Naturalness:
    score = 1.0
    banned = tuple(p for p in profile.banned_phrases if contains_phrase(text, p))
    score -= BANNED_PENALTY * len(banned)
    avg = max(profile.avg_words, 1.0)
    score -= min(LENGTH_MAX_PENALTY, LENGTH_MAX_PENALTY * abs(len(words(text)) - avg) / avg)
    score -= FORMALITY_WEIGHT * abs(formality_of(text) - profile.formality)
    if has_emoji(text) and profile.emoji_rate < 0.2:
        score -= EMOJI_PENALTY
    if LIST_PATTERN.search(text):
        score -= LIST_PENALTY
    tokens = set(words(text))
    if (profile.formality >= REGISTER_FORMAL and tokens & TUTEO_WORDS) or (
            profile.formality <= REGISTER_INFORMAL and tokens & USTED_WORDS):
        score -= REGISTER_PENALTY  # tutear donde el usuario trata de usted, o al revés
    if profile.validated_samples:
        habit = sum(profile.greetings.values()) / profile.validated_samples
        greets = extract_greeting(text, None) is not None
        if (habit >= GREETING_HABIT_HIGH and not greets) or (
                habit < GREETING_HABIT_LOW and greets):
            score -= GREETING_HABIT_PENALTY
    used = {w for w in words(text)} & set(characteristic_words(profile))
    score += min(LEXICON_MAX_BONUS, LEXICON_BONUS * len(used))
    repeated = normalize(text) in {normalize(r) for r in recent[-RECENT_WINDOW:]}
    if repeated:
        score -= REPEAT_PENALTY
    return Naturalness(round(min(1.0, max(0.0, score)), 2), banned, repeated)


def naturalness(text: str, profile: StyleProfile, recent: list[str]) -> float:
    return assess_naturalness(text, profile, recent).score


def clarity(text: str, required: str) -> float:
    """¿Responde con el dato concreto que la intención exige?

    ``required``: ``commitment`` (hora/día o «ya está»), ``time``, ``question`` o ``casual``.
    """
    norm = f" {normalize(text)} "
    has_when = parse_time(text) is not None or any(f" {d} " in norm for d in DAY_WORDS)
    score = 0.4
    if required == "casual":
        score = 0.9
    elif required == "question":
        score += 0.5 if "?" in text else 0.0
        score += 0.1 if has_when else 0.0  # proponer una hora concreta aclara más
    elif required == "time":
        score += 0.5 if has_when else 0.0
    elif required == "commitment":
        score += 0.5 if has_when or any(f" {m} " in norm for m in DONE_MARKERS) else 0.0
    score -= 0.3 * sum(1 for m in VAGUE_MARKERS if f" {m} " in norm)
    return round(min(1.0, max(0.0, score)), 2)


def default_profile(ctx: DailyContext, context: ConversationContext) -> StyleProfile:
    return StyleProfile(
        id=stable_id("style", ctx.user.id, context), created_at=ctx.now, updated_at=ctx.now,
        user_id=ctx.user.id, context=context, avg_words=DEFAULT_AVG_WORDS,
        formality=DEFAULT_FORMALITY[context], emoji_rate=0.0,
        banned_phrases=[*BASE_ROBOTIC_PHRASES, *CONTEXT_BANNED[context]],
    )


def build_style_profiles(
    ctx: DailyContext, sent: list[SentMessage]
) -> EngineResult[list[StyleProfile]]:
    """Un perfil por contexto (laboral, cercano, formal) a partir de los mensajes enviados."""
    by_context: dict[ConversationContext, list[SentMessage]] = {c: [] for c in X}
    for message in sorted(sent, key=lambda m: (m.sent_at, str(m.id))):
        by_context[context_for_contact(message.recipient)].append(message)

    profiles: list[StyleProfile] = []
    for context, messages in by_context.items():
        base = default_profile(ctx, context)
        if not messages:
            profiles.append(base)
            continue
        names = {normalize(n) for m in messages if (n := first_name(m.recipient.name))}
        greetings: Counter[str] = Counter()
        closings: Counter[str] = Counter()
        lexicon: Counter[str] = Counter()
        for m in messages:
            g = extract_greeting(m.body, first_name(m.recipient.name))
            c = extract_closing(m.body)
            if g:
                greetings[g] += 1
            if c:
                closings[c] += 1
            # El saludo y el cierre se guardan aparte: no cuentan como léxico propio.
            framing = (set(words(g or "")) & GENERIC_GREETING_WORDS) | set(words(c or ""))
            lexicon.update(content_words(m.body, exclude=names | framing))
        n = len(messages)
        # Lo que el usuario escribe de verdad (≥ 2 veces en este contexto) no es «robótico».
        own = [p for p in base.banned_phrases
               if sum(1 for m in messages if contains_phrase(m.body, p)) >= 2]
        profiles.append(base.model_copy(update={
            "banned_phrases": [p for p in base.banned_phrases if p not in own],
            "avg_words": round(sum(len(words(m.body)) for m in messages) / n, 2),
            "formality": round(sum(formality_of(m.body) for m in messages) / n, 4),
            "emoji_rate": round(sum(1 for m in messages if has_emoji(m.body)) / n, 4),
            "greetings": dict(sorted(greetings.items())),
            "closings": dict(sorted(closings.items())),
            "lexicon": dict(sorted(lexicon.items())),
            "validated_samples": n,
        }))
    return EngineResult[list[StyleProfile]](
        engine=EngineName.COMMUNICATION, user_id=ctx.user.id, data=profiles)
