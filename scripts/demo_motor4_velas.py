"""Demo del Motor 4 — Velas: patrones y alertas confirmadas, con los datos simulados de ``tests/mocks``.

Ejecuta:  python scripts/demo_motor4_velas.py
"""

import random
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

PATTERN_LABELS = {
    "hammer": "Martillo", "bullish_engulfing": "Envolvente alcista",
    "bearish_engulfing": "Envolvente bajista", "doji": "Doji",
    "morning_star": "Estrella de la mañana", "evening_star": "Estrella vespertina",
}
DIRECTION_LABELS = {"buy": "COMPRA", "sell": "VENTA", "neutral": "neutral"}


def title(text: str) -> None:
    print(f"\n{'=' * 72}\n{text}\n{'=' * 72}")


def main() -> None:
    # Importes tras ajustar sys.path para poder ejecutar el script sin instalar el paquete.
    from jomai.core.models import Candle, DailyContext, Timeframe, WatchlistItem
    from jomai.engines.market import detect_patterns, generate_trade_alerts
    from jomai.engines.market.indicators import atr, ema, rsi, sma, volume_ratio
    from tests.mocks import factories as f

    user = f.make_user()
    ctx = DailyContext(user=user, today=date(2026, 12, 1), now=f.local(2026, 12, 1, 8))
    item = WatchlistItem(user_id=user.id, asset=f.make_btc())

    for n, (key, candles) in enumerate(f.make_candle_scenarios().items(), start=1):
        title(f"{n}) Escenario «{key}» — {len(candles)} velas {candles[0].timeframe.value} de "
              f"{item.asset.pair}")
        patterns = detect_patterns(ctx, candles).data
        for d in patterns:
            print(f"  Patrón: {PATTERN_LABELS[d.pattern.value]:<22} "
                  f"{DIRECTION_LABELS[d.bias.value]:<8} fuerza {d.strength:.2f}  "
                  f"({d.candle_times[-1]:%d/%m})")
        if not patterns:
            print("  Sin patrones.")
        alerts = generate_trade_alerts(ctx, item, candles)
        for a in alerts.data:
            print(f"  ⚑ ALERTA {DIRECTION_LABELS[a.direction.value]} · "
                  f"{PATTERN_LABELS[a.pattern.pattern.value]} · confianza {a.confidence:.2f} · "
                  f"precio {a.price_at_signal:,.2f} · {a.status.value}")
            print(f"      cumplidas:    {', '.join(a.confirmations)}")
            print(f"      no cumplidas: {', '.join(a.unmet_confirmations) or '—'}")
        if not alerts.data:
            print("  Sin alerta (falta la vela de confirmación o la confianza no llega a 0,6).")

    title("Rendimiento de los indicadores (Python puro)")
    random.seed(1)
    start, price, candles = datetime(2026, 1, 1, tzinfo=UTC), 100.0, []
    for i in range(10_000):
        close = price * (1 + random.uniform(-0.02, 0.02))
        candles.append(Candle(symbol="SIM", timeframe=Timeframe.H1,
                              open_time=start + timedelta(hours=i), open=price,
                              high=max(price, close) * 1.005, low=min(price, close) * 0.995,
                              close=close, volume=random.uniform(1e3, 5e3)))
        price = close
    closes = [c.close for c in candles]
    t0 = time.perf_counter()
    rsi(closes), ema(closes, 9), ema(closes, 21), sma(closes, 10), sma(closes, 20)
    atr(candles), volume_ratio([c.volume for c in candles])
    print(f"  7 indicadores sobre 10 000 velas: {(time.perf_counter() - t0) * 1000:.1f} ms")


if __name__ == "__main__":
    main()
