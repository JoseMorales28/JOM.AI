"""Demo del Motor 4 — Coach de trading, con los datos simulados de ``tests/mocks``.

Ejecuta:  python scripts/demo_motor4_coach.py
"""

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

DECISIONS = {"buy": "COMPRA", "sell": "VENTA", "wait": "ESPERA"}
OUTCOMES = {"success": "éxito", "failure": "stop", "neutral": "neutral", "pending": "pendiente"}
ATTRIBUTION = {"user": "error tuyo", "market": "mercado", "none": "—"}
LEVELS = {"positive": "✔", "info": "ℹ", "warning": "⚠", "historical_warning": "⚠⚠"}


def title(text: str) -> None:
    print(f"\n{'=' * 72}\n{text}\n{'=' * 72}")


def main() -> None:
    # Importes tras ajustar sys.path para poder ejecutar el script sin instalar el paquete.
    from jomai.core.models import DailyContext, WatchlistItem
    from jomai.engines.market import run_coach
    from tests.mocks import factories as f

    user = f.make_user()
    ctx = DailyContext(user=user, today=date(2026, 12, 1), now=f.local(2026, 12, 1, 8))
    item = WatchlistItem(user_id=user.id, asset=f.make_btc())
    candles = f.make_coach_candles()
    actions, corrections, notes = f.make_trading_history(user, candles)
    report = run_coach(ctx, item, candles, actions, corrections, notes).data
    by_id = {a.id: a for a in actions}

    title(f"1) Operaciones de {user.name} en {item.asset.pair} ({len(candles)} velas diarias)")
    for ev, fb in zip(report.evaluations, report.feedback, strict=True):
        action = by_id[ev.action_id]
        price = f"{action.price:,.2f}" if action.price else "—"
        code = ev.error_code.value if ev.error_code else "sin error"
        outcome = OUTCOMES[ev.outcome.value] if ev.outcome else "—"
        flags = "".join([" · volatilidad anómala" if ev.anomalous_volatility else "",
                         " · oportunidad perdida" if ev.missed_opportunity else "",
                         " · corregida por el usuario" if ev.corrected else ""])
        print(f"\n  {action.executed_at:%d/%m} {DECISIONS[ev.decision.value]:<7} {price:>12}  "
              f"{code} ({ev.error_magnitude:g}) · resultado: {outcome} · "
              f"{ATTRIBUTION[ev.attribution.value]}{flags}")
        print(f"    {LEVELS[fb.level.value]} {fb.message}")
        if fb.next_signal_adjustment:
            print(f"    → Ajuste: {fb.next_signal_adjustment}")

    p = report.profile
    title("2) Perfil del trader (recalculado desde todo el historial)")
    print(f"  Precisión: {p.precision_index:.4f} · operaciones evaluadas: {p.trades_evaluated} · "
          f"factor de aprendizaje: {p.learning_factor}")
    for err in p.errors:
        mark = "RECURRENTE" if err.is_recurrent else ""
        print(f"    - {err.code.value:<22} {err.frequency} vez/veces  {mark}")
    print(f"  Umbrales personalizados de tus alertas: volumen ≥ {p.volume_ratio_min:g}× · "
          f"confianza mínima {p.min_confidence:g}")


if __name__ == "__main__":
    main()
