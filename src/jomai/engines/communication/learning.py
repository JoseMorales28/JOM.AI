"""Etapa 5 del Motor 5: aprendizaje continuo por contraste.

Compara el borrador sugerido con lo que el usuario realmente envió y ajusta el perfil del
contexto: refuerza su léxico, acerca longitud/formalidad/emojis a lo que escribe y prohíbe
las frases que borra una y otra vez. Así cada respuesta siguiente suena más a él.
Ver ``docs/superpowers/specs/2026-12-02-motor5-mensajeria-design.md`` §6.4.
"""

from collections.abc import Sequence

from jomai.core.models import (
    DailyContext,
    DraftReply,
    EngineName,
    EngineResult,
    LearningUpdate,
    SentMessage,
    StyleProfile,
)

from .text import (
    clauses,
    content_words,
    extract_closing,
    extract_greeting,
    first_name,
    formality_of,
    has_emoji,
    normalize,
    words,
)

MIN_ALPHA = 0.1
BAN_AFTER_REMOVALS = 2
MIN_BANNED_WORDS = 3
MIN_BANNED_CONTENT_WORDS = 2
REWRITE_OVERLAP = 0.2
"""Por debajo de este solapamiento de palabras el usuario reescribió todo: no editó."""


def _ema(old: float, new: float, alpha: float) -> float:
    return old + alpha * (new - old)


def _inc(counts: dict[str, int], key: str) -> dict[str, int]:
    return dict(sorted({**counts, key: counts.get(key, 0) + 1}.items()))


def _bannable(clause: str) -> bool:
    return (len(clause.split()) >= MIN_BANNED_WORDS
            or len(content_words(clause)) >= MIN_BANNED_CONTENT_WORDS)


def learn_from_outcome(
    ctx: DailyContext,
    profile: StyleProfile,
    draft: DraftReply,
    sent: SentMessage,
    history: Sequence[SentMessage] = (),
) -> EngineResult[tuple[StyleProfile, LearningUpdate]]:
    """Devuelve el perfil actualizado (nuevo objeto) y el detalle de lo aprendido.

    ``history``: mensajes que el usuario escribió; sus frases nunca se prohíben."""
    edited = normalize(sent.body) != normalize(draft.body)
    alpha = max(MIN_ALPHA, 1 / (profile.validated_samples + 1))
    name = first_name(sent.recipient.name)

    greetings, closings = dict(profile.greetings), dict(profile.closings)
    if greeting := extract_greeting(sent.body, name):
        greetings = _inc(greetings, greeting)
    if closing := extract_closing(sent.body):
        closings = _inc(closings, closing)

    lexicon, removal_counts = dict(profile.lexicon), dict(profile.removal_counts)
    banned = list(profile.banned_phrases)
    added: list[str] = []
    removed: list[str] = []
    newly_banned: list[str] = []
    final = f" {normalize(sent.body)} "
    # Si el usuario vuelve a escribir una frase prohibida, deja de estarlo.
    unbanned = [p for p in banned if f" {normalize(p)} " in final]
    banned = [p for p in banned if p not in unbanned]
    for phrase in unbanned:
        removal_counts.pop(normalize(phrase), None)
    own_texts = [f" {normalize(m.body)} " for m in history]
    if edited:
        exclude = {normalize(name)} if name else set()
        draft_words = set(content_words(draft.body, exclude))
        sent_words = set(content_words(sent.body, exclude))
        added = sorted(sent_words - draft_words)
        for word in added:
            lexicon = _inc(lexicon, word)
        overlap = len(draft_words & sent_words) / max(1, len(draft_words | sent_words))
        rewrite = overlap < REWRITE_OVERLAP
        for clause in [] if rewrite else dict.fromkeys(clauses(draft.body)):
            if f" {clause} " in final:
                continue
            if any(ch.isdigit() for ch in clause):
                continue  # cambió un dato (hora, cifra), no rechazó una forma de hablar
            # Una frase que el usuario escribió él mismo exige el doble de eliminaciones:
            # puede haber dejado de usarla, pero no se descarta a la ligera.
            own = any(f" {clause} " in t for t in own_texts)
            threshold = BAN_AFTER_REMOVALS * (2 if own else 1)
            removed.append(clause)
            removal_counts = _inc(removal_counts, clause)
            if (removal_counts[clause] >= threshold and _bannable(clause)
                    and clause not in banned):
                banned.append(clause)
                newly_banned.append(clause)

    new_profile = profile.model_copy(update={
        "avg_words": round(_ema(profile.avg_words, len(words(sent.body)), alpha), 2),
        "formality": round(_ema(profile.formality, formality_of(sent.body), alpha), 4),
        "emoji_rate": round(_ema(profile.emoji_rate, 1.0 if has_emoji(sent.body) else 0.0,
                                 alpha), 4),
        "greetings": greetings,
        "closings": closings,
        "lexicon": lexicon,
        "removal_counts": removal_counts,
        "banned_phrases": banned,
        "validated_samples": profile.validated_samples + 1,
        "updated_at": ctx.now,
    }, deep=True)
    update = LearningUpdate(
        context=profile.context, edited=edited, added_words=added, removed_phrases=removed,
        newly_banned=newly_banned, avg_words_before=profile.avg_words,
        avg_words_after=new_profile.avg_words,
    )
    return EngineResult[tuple[StyleProfile, LearningUpdate]](
        engine=EngineName.COMMUNICATION, user_id=ctx.user.id, data=(new_profile, update))
