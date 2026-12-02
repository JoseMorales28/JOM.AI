"""Coach de trading (Motor 4, Paso 5b).

Compara cada operación del usuario con lo que dictaba la teoría de velas en ese momento, separa su
error del ruido del mercado, recalcula su perfil desde el historial completo y genera feedback con
sus propias notas. No emite señales: nada de lo que produce afecta a otros motores.
Ver ``docs/superpowers/specs/2026-12-02-motor4-coach-design.md``.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta

from jomai.core.models import (
    Candle,
    CandlePattern,
    DailyContext,
    EngineName,
    EngineResult,
    ErrorAttribution,
    EvaluationCorrection,
    RecurrentError,
    SignalDirection,
    Timeframe,
    TradeDecision,
    TradeErrorCode,
    TradeEvaluation,
    TradeOutcome,
    TraderProfile,
    UserTradeAction,
    WatchlistItem,
)

from .._common import stable_id
from .alerts import PatternAssessment, _validate, alert_id, assess_patterns
from .indicators import atr
from .outcome import trade_outcome
from .rules import SignalThresholds

ERROR_WEIGHTS: dict[TradeErrorCode, float] = {
    TradeErrorCode.NO_PATTERN: 0.8,
    TradeErrorCode.AGAINST_PATTERN: 1.0,
    TradeErrorCode.NO_CONFIRMATION: 0.75,
    TradeErrorCode.WEAK_PATTERN: 0.5,
    TradeErrorCode.LATE_ENTRY: 0.3,
}
CONTEXT_CANDLES = 6
"""El patrón de contexto debe terminar en las 6 velas previas a la entrada (incluida)."""
LATE_AFTER = 2
"""Más de 2 velas tras la confirmación es entrada tardía."""
VOLATILITY_FACTOR = 1.5
VOLATILITY_LOOKBACK = 20
DURATIONS = {
    Timeframe.M15: timedelta(minutes=15), Timeframe.H1: timedelta(hours=1),
    Timeframe.H4: timedelta(hours=4), Timeframe.D1: timedelta(days=1),
    Timeframe.W1: timedelta(weeks=1),
}
INITIAL_PRECISION = 0.5
DEFAULT_LEARNING_FACTOR = 0.15
RECENT_TRADES = 20
RECURRENT_FROM = 3
VOLUME_STRICTNESS = 1.15
CONFIDENCE_STEP = 0.05
CONFIDENCE_CAP = 0.8
_DIRECTION = {TradeDecision.BUY: SignalDirection.BUY, TradeDecision.SELL: SignalDirection.SELL}
_DECISION = {SignalDirection.BUY: TradeDecision.BUY, SignalDirection.SELL: TradeDecision.SELL}
_RANK = {p: i for i, p in enumerate(CandlePattern)}


def _entry_index(candles: list[Candle], moment: datetime) -> int | None:
    for i, c in enumerate(candles):
        if c.open_time <= moment < c.open_time + DURATIONS[c.timeframe]:
            return i
    return None


def _context(assessments: list[PatternAssessment], e: int) -> PatternAssessment | None:
    """Patrón más reciente que termina en ``[e − 6, e]`` (empate: mayor fuerza, orden del enum)."""
    candidates = [a for a in assessments if e - CONTEXT_CANDLES <= a.last <= e]
    if not candidates:
        return None
    return max(candidates, key=lambda a: (a.last, a.detection.strength,
                                          -_RANK[a.detection.pattern]))


def _error(action: UserTradeAction, ctx_a: PatternAssessment | None, e: int
           ) -> TradeErrorCode | None:
    if action.decision == TradeDecision.WAIT:
        return None
    if ctx_a is None:
        return TradeErrorCode.NO_PATTERN
    if ctx_a.detection.bias != _DIRECTION[action.decision]:
        return TradeErrorCode.AGAINST_PATTERN
    k = ctx_a.last + 1
    if e <= k or not ctx_a.confirmed:
        return TradeErrorCode.NO_CONFIRMATION
    if not ctx_a.alerted:
        return TradeErrorCode.WEAK_PATTERN
    if e - k > LATE_AFTER:
        return TradeErrorCode.LATE_ENTRY
    return None


def _anomalous(atr_s: list[float | None], e: int) -> bool:
    previous = [v for v in atr_s[max(0, e - VOLATILITY_LOOKBACK):e] if v is not None]
    return (atr_s[e] is not None and bool(previous)
            and atr_s[e] > VOLATILITY_FACTOR * sum(previous) / len(previous))


def _latest_corrections(corrections: Sequence[EvaluationCorrection]
                        ) -> dict[object, EvaluationCorrection]:
    latest: dict[object, EvaluationCorrection] = {}
    for c in sorted(corrections, key=lambda c: (c.created_at, str(c.id))):
        latest[c.action_id] = c
    return latest


def evaluate_trades(
    ctx: DailyContext, item: WatchlistItem, candles: list[Candle], actions: list[UserTradeAction],
    corrections: Sequence[EvaluationCorrection] = (),
) -> EngineResult[list[TradeEvaluation]]:
    """Evalúa cada operación de una serie (un símbolo y temporalidad) frente a la teoría."""
    _validate(item, candles)
    warnings: list[str] = []
    assessments, _ = assess_patterns(candles)
    atr_s = atr(candles)
    latest = _latest_corrections(corrections)
    evaluations: list[TradeEvaluation] = []

    for action in sorted(actions, key=lambda a: (a.executed_at, str(a.id))):
        if not candles or (action.symbol, action.timeframe) != (candles[0].symbol,
                                                                candles[0].timeframe):
            warnings.append(f"Operación {action.id} ignorada: es de {action.symbol} "
                            f"{action.timeframe.value} y la serie es de otro activo o temporalidad.")
            continue
        e = _entry_index(candles, action.executed_at)
        if e is None:
            warnings.append(f"Operación {action.id} ignorada: su fecha está fuera de las velas.")
            continue

        ctx_a = _context(assessments, e)
        k = ctx_a.last + 1 if ctx_a else None
        alert_existed = bool(ctx_a and ctx_a.alerted and k < e)
        code = _error(action, ctx_a, e)

        missed = False
        if action.decision != TradeDecision.WAIT:
            outcome = trade_outcome(candles, e, _DIRECTION[action.decision], action.price)
        elif alert_existed:
            outcome = trade_outcome(candles, k, ctx_a.detection.bias, candles[k].close)
            missed = outcome == TradeOutcome.SUCCESS
        else:
            outcome = None

        corrected = False
        if (correction := latest.get(action.id)) is not None:
            corrected = True
            if correction.remove_error:
                code = None
            elif correction.error_code is not None:
                code = correction.error_code
            if correction.outcome is not None:
                outcome = correction.outcome

        if code is not None:
            attribution = ErrorAttribution.USER
        elif action.decision != TradeDecision.WAIT and outcome == TradeOutcome.FAILURE:
            attribution = ErrorAttribution.MARKET
        else:
            attribution = ErrorAttribution.NONE

        evaluations.append(TradeEvaluation(
            id=stable_id("trade_eval", action.id), created_at=ctx.now, updated_at=ctx.now,
            user_id=ctx.user.id, action_id=action.id, symbol=action.symbol,
            timeframe=action.timeframe, decision=action.decision,
            pattern=ctx_a.detection if ctx_a else None,
            alert_id=alert_id(ctx.user.id, ctx_a, candles) if ctx_a and ctx_a.alerted else None,
            rules_met=list(ctx_a.met) if ctx_a else [],
            rules_unmet=list(ctx_a.unmet) if ctx_a else [],
            expected_decision=_DECISION[ctx_a.detection.bias] if alert_existed else TradeDecision.WAIT,
            candles_after_confirmation=e - k if ctx_a and e > k else None,
            error_code=code, error_magnitude=ERROR_WEIGHTS[code] if code else 0.0,
            outcome=outcome, attribution=attribution,
            anomalous_volatility=_anomalous(atr_s, e), missed_opportunity=missed,
            corrected=corrected,
        ))

    evaluated = {ev.action_id for ev in evaluations}
    for action_id in latest:
        if action_id not in evaluated:
            warnings.append(f"Corrección ignorada: la operación {action_id} no está evaluada.")
    return EngineResult[list[TradeEvaluation]](engine=EngineName.MARKET, user_id=ctx.user.id,
                                               data=evaluations, warnings=warnings)


# ---------------------------------------------------------------------------
# Perfil, recurrencia y umbrales personalizados
# ---------------------------------------------------------------------------


def _is_trade(ev: TradeEvaluation) -> bool:
    return ev.decision != TradeDecision.WAIT


def _recent_frequency(evaluations: list[TradeEvaluation], upto_index: int
                      ) -> dict[TradeErrorCode, int]:
    """Frecuencia de cada código en las últimas 20 compras/ventas hasta ``upto_index`` incluido."""
    trades = [ev for ev in evaluations[:upto_index + 1] if _is_trade(ev)][-RECENT_TRADES:]
    counts: dict[TradeErrorCode, int] = {}
    for ev in trades:
        if ev.error_code is not None:
            counts[ev.error_code] = counts.get(ev.error_code, 0) + 1
    return counts


def _personalized(recurrent: set[TradeErrorCode]) -> tuple[float, float]:
    base = SignalThresholds()
    volume = base.volume_ratio_min * (VOLUME_STRICTNESS
                                      if TradeErrorCode.NO_CONFIRMATION in recurrent else 1)
    confidence = base.min_confidence
    if recurrent & {TradeErrorCode.NO_PATTERN, TradeErrorCode.WEAK_PATTERN}:
        confidence = min(CONFIDENCE_CAP, confidence + CONFIDENCE_STEP)
    return round(volume, 4), round(confidence, 4)


def build_trader_profile(
    ctx: DailyContext, evaluations: list[TradeEvaluation],
    learning_factor: float = DEFAULT_LEARNING_FACTOR,
) -> EngineResult[TraderProfile]:
    """Perfil recalculado desde el historial, en el orden recibido (cronológico desde
    ``evaluate_trades``). Un error siempre baja (o mantiene) la precisión; las esperas no la mueven."""
    if not 0.1 <= learning_factor <= 0.3:
        raise ValueError("El factor de aprendizaje debe estar entre 0.1 y 0.3.")
    precision = INITIAL_PRECISION
    for ev in evaluations:
        if _is_trade(ev):
            # Sin error la puntuación es 1; con error, la precisión actual reducida por su peso:
            # p ← p − f·peso·p, que siempre baja (con «1 − peso» un error leve la subía).
            score = 1.0 if ev.error_magnitude == 0 else (1 - ev.error_magnitude) * precision
            precision = round(precision + learning_factor * (score - precision), 4)
    counts = _recent_frequency(evaluations, len(evaluations) - 1)
    rank = {c: i for i, c in enumerate(TradeErrorCode)}
    errors = [RecurrentError(code=code, frequency=n, is_recurrent=n >= RECURRENT_FROM)
              for code, n in sorted(counts.items(), key=lambda x: (-x[1], rank[x[0]]))]
    volume, confidence = _personalized({e.code for e in errors if e.is_recurrent})
    profile = TraderProfile(
        user_id=ctx.user.id, precision_index=precision, learning_factor=learning_factor,
        trades_evaluated=sum(1 for ev in evaluations if _is_trade(ev)), errors=errors,
        volume_ratio_min=volume, min_confidence=confidence)
    return EngineResult[TraderProfile](engine=EngineName.MARKET, user_id=ctx.user.id, data=profile)


def thresholds_for(profile: TraderProfile) -> SignalThresholds:
    """Umbrales de alerta personalizados del usuario, para ``generate_trade_alerts``."""
    return SignalThresholds(volume_ratio_min=profile.volume_ratio_min,
                            min_confidence=profile.min_confidence)
