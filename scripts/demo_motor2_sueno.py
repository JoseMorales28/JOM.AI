"""Demo del Motor 2 — Sueño y desconexión, con los datos simulados de ``tests/mocks``.

Ejecuta:  python scripts/demo_motor2_sueno.py
"""

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]


def title(text: str) -> None:
    print(f"\n{'=' * 64}\n{text}\n{'=' * 64}")


def main() -> None:
    # Importes tras ajustar sys.path para poder ejecutar el script sin instalar el paquete.
    from jomai.core.models import DailyContext, SleepQuality
    from jomai.engines.wellbeing import adjust_app_blocks, assess_sleep
    from tests.mocks import factories as f

    user = f.make_user()
    ctx = DailyContext(user=user, today=date(2026, 12, 1), now=f.local(2026, 12, 1, 8))
    sleep = user.sleep

    title(f"1) Evaluación del sueño — {user.name} ({user.regional.timezone})")
    print(f"  Objetivo: {sleep.target_bedtime:%H:%M} → {sleep.target_wake_time:%H:%M} "
          f"({sleep.target_sleep_hours:g} h)")
    result = assess_sleep(ctx, f.make_device_activity(user))
    for a in result.data:
        print(f"\n  Noche del {a.night_of:%d/%m}: {a.estimated_sleep_start:%H:%M} → "
              f"{a.estimated_wake_time:%H:%M}  ({a.estimated_sleep_hours:g} h)")
        print(f"    Déficit: {a.sleep_debt_hours:g} h · acumulado 7 días: "
              f"{a.rolling_debt_7d_hours:g} h")
        print(f"    Alineación circadiana: {a.circadian_alignment:.2f} · pantalla tardía: "
              f"{a.late_screen_minutes:g} min")
        print(f"    Rendimiento: {a.performance_score:.4f} → {a.quality.value}")
    for w in result.warnings:
        print(f"  ⚠ {w}")

    print("\n  Señales para el Orquestador:")
    for s in result.signals:
        print(f"   • {s.type.value} (severidad {s.severity}): {s.payload}")

    latest = result.data[-1]
    scenarios = [
        ("2) Bloqueo automático — déficit (opción A)", ctx, latest),
        ("3) Déficit severo, interruptor B apagado", ctx,
         latest.model_copy(update={"quality": SleepQuality.SEVERE_DEFICIT})),
    ]
    toggled = user.model_copy(update={"disconnect": user.disconnect.model_copy(
        update={"daytime_social_block_on_severe_deficit": True})})
    scenarios.append(("4) Déficit severo, interruptor B encendido",
                      ctx.model_copy(update={"user": toggled}), scenarios[1][2]))

    for heading, c, assessment in scenarios:
        title(heading)
        for rule in adjust_app_blocks(c, assessment, []).data:
            cats = ", ".join(cat.value for cat in rule.blocked_categories)
            print(f"  • {rule.name}: {rule.window.start:%H:%M} → {rule.window.end:%H:%M}  "
                  f"[{cats}]")
            print(f"    caduca: {rule.valid_until:%d/%m %H:%M} · {rule.reason}")


if __name__ == "__main__":
    main()
