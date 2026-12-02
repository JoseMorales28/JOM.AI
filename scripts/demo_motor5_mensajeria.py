"""Demo del Motor 5 — Mensajería (Email y WhatsApp), con los datos simulados de ``tests/mocks``.

Ejecuta:  python scripts/demo_motor5_mensajeria.py
"""

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

CONTEXTS = {"work": "laboral", "close": "cercano", "formal": "formal"}
DELIVERY = {"priority_notification": "🔔 notificación prioritaria", "inbox_batch": "📥 bandeja"}


def title(text: str) -> None:
    print(f"\n{'=' * 76}\n{text}\n{'=' * 76}")


def main() -> None:
    # Importes tras ajustar sys.path para poder ejecutar el script sin instalar el paquete.
    from jomai.core.models import DailyContext, SentMessage
    from jomai.engines.communication import (
        build_style_profiles,
        learn_from_outcome,
        process_inbox,
        process_message,
    )
    from jomai.engines.communication.style import characteristic_words
    from jomai.engines.daily_life import plan_day
    from tests.mocks import factories as f

    user = f.make_user()
    ctx = DailyContext(user=user, today=date(2026, 12, 2), now=f.local(2026, 12, 2, 8, 20))
    sent, tasks = f.make_sent_history(user), f.make_comm_tasks(user)
    plan = plan_day(ctx, tasks, []).data

    title("1) Tu personalidad por contexto (aprendida de tus mensajes enviados)")
    profiles = build_style_profiles(ctx, sent).data
    for p in profiles:
        greeting = max(p.greetings, key=p.greetings.get) if p.greetings else "—"
        print(f"  {CONTEXTS[p.context]:<8} {p.validated_samples:>2} muestras · "
              f"{p.avg_words:>5.1f} palabras · formalidad {p.formality:.2f} · "
              f"emojis {p.emoji_rate:.0%} · saludo «{greeting}» · "
              f"léxico {characteristic_words(p)[:4]}")

    title("2) Bandeja del miércoles 02/12 procesada (ordenada por importancia)")
    inbox = f.make_inbox(user)
    by_id = {m.id: m for m in inbox}
    result = process_inbox(ctx, inbox, profiles, sent, plan, tasks)
    for r in result.data:
        m, a = by_id[r.message_id], r.analysis
        sender = m.sender.name or m.sender.address
        print(f"\n  [{a.importance:>4}] {sender} ({m.channel.value}) — {CONTEXTS[a.context]}, "
              f"{a.intent.value}, {r.classification.category.value}")
        print(f"         «{m.body}»")
        for d in r.discarded[:2]:
            print(f"     ✗ descartado ({', '.join(x.value for x in d.reasons)}; "
                  f"nat {d.naturalness}, cla {d.clarity}): {d.text}")
        if r.draft:
            print(f"     ✓ borrador (nat {r.naturalness}, cla {r.clarity}) "
                  f"→ {DELIVERY[r.delivery]}: {r.draft.body}")
        if r.user_question:
            print(f"     ? JomAI te pregunta → {DELIVERY[r.delivery]}: {r.user_question}")
    print("\n  Señales para el Orquestador:")
    for s in result.signals:
        print(f"   • {s.type.value} (severidad {s.severity}): {s.payload}")

    title("3) Aprendizaje por contraste: editas varias veces el mismo tipo de borrador")
    work = next(p for p in profiles if p.context.value == "work")
    message = next(m for m in inbox if m.external_id == "wa-107")
    record = process_message(ctx, message, profiles, sent, plan, tasks).data
    print(f"  Sugerido:  {record.draft.body}")
    edited = record.draft.body.replace(" Cualquier cosa me avisas.", "").replace(
        "me queda bien", "me queda bien, chévere")
    # «Cualquier cosa me avisas» es tuya (sale en tu historial): hacen falta 4 eliminaciones.
    for i in (1, 2, 3, 4):
        out = SentMessage(user_id=user.id, channel=message.channel, recipient=message.sender,
                          body=edited, sent_at=f.local(2026, 12, 2, 8, 30 + i),
                          from_draft_id=record.draft.id)
        work, update = learn_from_outcome(ctx, work, record.draft, out, history=sent).data
        print(f"  Edición {i}: «{edited}» → quitaste {update.removed_phrases}, "
              f"añadiste {update.added_words}, prohibidas nuevas {update.newly_banned}")
    profiles = [work if p.context == work.context else p for p in profiles]
    again = process_message(ctx, message, profiles, sent, plan, tasks).data
    print(f"  Siguiente borrador: {again.draft.body}")


if __name__ == "__main__":
    main()
