"""Etapa 5 del Motor 5: aprendizaje continuo por contraste.

Compara el borrador sugerido con lo que el usuario realmente envió y ajusta el perfil del
contexto: refuerza su léxico, acerca longitud/formalidad/emojis a lo que escribe y prohíbe
las frases que borra una y otra vez. Así cada respuesta siguiente suena más a él.
Ver ``docs/superpowers/specs/2026-12-02-motor5-mensajeria-design.md`` §6.4.
"""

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
MIN_BANNED_WORDS = 2


def _ema(old: float, new: float, alpha: float) -> float:
    return old + alpha * (new - old)


def _inc(counts: dict[str, int], key: str) -> dict[str, int]:
    return dict(sorted({**counts, key: counts.get(key, 0) + 1}.items()))


def learn_from_outcome(
    ctx: DailyContext, profile: StyleProfile, draft: DraftReply, sent: SentMessage
) -> EngineResult[tuple[StyleProfile, LearningUpdate]]:
    """Devuelve el perfil actualizado (nuevo objeto) y el detalle de lo aprendido."""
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
    if edited:
        exclude = {normalize(name)} if name else set()
        draft_words = set(content_words(draft.body, exclude))
        added = sorted(set(content_words(sent.body, exclude)) - draft_words)
        for word in added:
            lexicon = _inc(lexicon, word)
        final = f" {normalize(sent.body)} "
        for clause in dict.fromkeys(clauses(draft.body)):
            if f" {clause} " in final:
                continue
            if any(ch.isdigit() for ch in clause):
                continue  # cambió un dato (hora, cifra), no rechazó una forma de hablar
            removed.append(clause)
            removal_counts = _inc(removal_counts, clause)
            if (removal_counts[clause] >= BAN_AFTER_REMOVALS
                    and len(clause.split()) >= MIN_BANNED_WORDS and clause not in banned):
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
