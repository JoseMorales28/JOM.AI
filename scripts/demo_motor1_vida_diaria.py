"""Demo del Motor 1 — Vida diaria, con los datos simulados de ``tests/mocks``.

Ejecuta:  python scripts/demo_motor1_vida_diaria.py
"""

import sys
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]



def title(text: str) -> None:
    print(f"\n{'=' * 64}\n{text}\n{'=' * 64}")


def main() -> None:
    # Importes tras ajustar sys.path para poder ejecutar el script sin instalar el paquete.
    from jomai.core.models import BlockKind, DailyContext, PriorityLevel
    from jomai.engines.daily_life import build_shopping_list, plan_day, prioritize_tasks
    from tests.mocks import factories as f

    user = f.make_user()
    tz = ZoneInfo(user.regional.timezone)
    ctx = DailyContext(user=user, today=date(2026, 12, 2), now=f.local(2026, 12, 2, 7),
                       energy_level=3)
    tasks = f.make_tasks(user)
    events = [*f.make_events(user), f.make_conflicting_event(user)]

    def hhmm(moment):
        return moment.astimezone(tz).strftime("%H:%M")

    title(f"1) Tareas priorizadas — {user.name}, energía {ctx.energy_level}/5")
    for task in prioritize_tasks(ctx, tasks).data:
        level = PriorityLevel.from_score(task.priority_score)
        print(f"  {task.priority_score:.4f}  {level.value:<8}  {task.title}")

    title(f"2) Plan del día {ctx.today:%d/%m/%Y} ({user.regional.timezone})")
    result = plan_day(ctx, tasks, events)
    plan = result.data
    for block in plan.blocks:
        icon = "📅" if block.kind == BlockKind.EVENT else "✅"
        mark = "  ← propuesta pendiente" if block.is_proposed else ""
        rng = block.time_range
        print(f"  {hhmm(rng.start)}–{hhmm(rng.end)}  {icon} {block.title}{mark}")
    for item in plan.unscheduled:
        print(f"  (sin hueco) {item.title}: {item.reason}")

    print("\n  Propuestas para tu aprobación:")
    for p in plan.proposals:
        print(f"   • [{p.status.value}] mover evento {hhmm(p.original.start)} → "
              f"{hhmm(p.proposed.start)}: {p.reason}")
    print("\n  Señales para el Orquestador:")
    for s in result.signals:
        print(f"   • {s.type.value} (severidad {s.severity}): {s.payload}")

    title("3) Lista de compras de la semana")
    shopping = build_shopping_list(ctx, f.make_weekly_menu(user)).data
    category = None
    for item in shopping.items:
        if item.category != category:
            category = item.category
            print(f"  [{category.value}]")
        print(f"    - {item.name}: {item.quantity} {item.unit.value}  "
              f"({', '.join(item.source_recipes)})")


if __name__ == "__main__":
    main()
