"""Pruebas del Motor 2 — ajuste automático del bloqueo de apps."""

from datetime import date, time

import pytest

from jomai.core.models import (
    AppBlockRule,
    AppCategory,
    DailyContext,
    RuleOrigin,
    SleepQuality,
    TimeOfDayWindow,
)
from jomai.engines.wellbeing import (
    DAY_RULE_NAME,
    NIGHT_RULE_NAME,
    adjust_app_blocks,
    assess_sleep,
)
from tests.mocks import factories as f

DISTRACTING = {AppCategory.SOCIAL, AppCategory.ENTERTAINMENT, AppCategory.GAMES, AppCategory.NEWS}


@pytest.fixture
def ctx(user):
    return DailyContext(user=user, today=date(2026, 12, 1), now=f.local(2026, 12, 1, 8))


@pytest.fixture
def assessment(ctx, user):
    return assess_sleep(ctx, f.make_device_activity(user)).data[-1]  # DEFICIT


def _severe(assessment):
    return assessment.model_copy(update={"quality": SleepQuality.SEVERE_DEFICIT})


def _with_toggle(ctx):
    user = ctx.user.model_copy(update={"disconnect": ctx.user.disconnect.model_copy(
        update={"daytime_social_block_on_severe_deficit": True})})
    return ctx.model_copy(update={"user": user})


def test_deficit_creates_night_rule(ctx, assessment):
    [rule] = adjust_app_blocks(ctx, assessment, []).data
    assert rule.name == NIGHT_RULE_NAME
    assert rule.window == TimeOfDayWindow(start=time(22, 30), end=time(7, 0))
    assert rule.days_of_week == [1]
    assert set(rule.blocked_categories) == DISTRACTING
    assert rule.origin == RuleOrigin.AUTO_ADJUSTED and rule.active
    assert rule.valid_until == f.local(2026, 12, 2, 7)
    assert rule.reason


def test_severe_extends_wind_down(ctx, assessment):
    [rule] = adjust_app_blocks(ctx, _severe(assessment), []).data
    assert rule.window == TimeOfDayWindow(start=time(22, 0), end=time(7, 0))


def test_severe_with_toggle_adds_day_rule(ctx, assessment):
    night, day = adjust_app_blocks(_with_toggle(ctx), _severe(assessment), []).data
    assert night.name == NIGHT_RULE_NAME and day.name == DAY_RULE_NAME
    assert day.window == TimeOfDayWindow(start=time(7, 0), end=time(22, 0))
    assert day.blocked_categories == [AppCategory.SOCIAL]
    assert day.valid_until == f.local(2026, 12, 1, 22)
    assert day.origin == RuleOrigin.AUTO_ADJUSTED


def test_toggle_ignored_when_not_severe(ctx, assessment):
    rules = adjust_app_blocks(_with_toggle(ctx), assessment, []).data
    assert [r.name for r in rules] == [NIGHT_RULE_NAME]


@pytest.mark.parametrize("quality", [SleepQuality.OPTIMAL, SleepQuality.ADEQUATE])
def test_rested_returns_nothing(ctx, assessment, quality):
    rested = assessment.model_copy(update={"quality": quality})
    assert adjust_app_blocks(ctx, rested, []).data == []


def test_previous_auto_rules_deactivated_user_rules_untouched(ctx, user, assessment):
    window = TimeOfDayWindow(start=time(23), end=time(6))
    mine = AppBlockRule(user_id=user.id, name="Mi regla", window=window,
                        blocked_categories=[AppCategory.GAMES])
    old_auto = AppBlockRule(user_id=user.id, name=NIGHT_RULE_NAME, window=window,
                            origin=RuleOrigin.AUTO_ADJUSTED, valid_until=f.local(2026, 12, 1, 7))
    rules = adjust_app_blocks(ctx, assessment, [mine, old_auto]).data
    assert mine.id not in {r.id for r in rules}
    deactivated = next(r for r in rules if r.id == old_auto.id)
    assert deactivated.active is False
    assert old_auto.active is True  # la entrada no se muta
    assert rules[-1].name == NIGHT_RULE_NAME and rules[-1].active


def test_rule_ids_deterministic(ctx, assessment):
    a = adjust_app_blocks(ctx, assessment, []).data
    b = adjust_app_blocks(ctx, assessment, []).data
    assert a == b


# --- Correcciones de la revisión final ---------------------------------------


def test_after_midnight_bedtime_uses_next_weekday(ctx, assessment):
    owl = ctx.user.model_copy(update={"sleep": ctx.user.sleep.model_copy(
        update={"target_bedtime": time(1, 0), "target_wake_time": time(8, 0)})})
    [rule] = adjust_app_blocks(ctx.model_copy(update={"user": owl}), assessment, []).data
    assert rule.window == TimeOfDayWindow(start=time(0, 30), end=time(8, 0))
    assert rule.days_of_week == [2]  # la ventana empieza el miércoles 02/12 a las 00:30
    assert rule.valid_until == f.local(2026, 12, 2, 8)


def test_rerun_same_day_is_idempotent(ctx, assessment):
    c = _with_toggle(ctx)
    first = adjust_app_blocks(c, _severe(assessment), []).data
    second = adjust_app_blocks(c, _severe(assessment), first).data
    assert len({r.id for r in second}) == len(second)
    assert second == first


def test_reason_uses_rolling_debt_when_night_had_surplus(ctx, assessment):
    rested_but_indebted = assessment.model_copy(update={
        "quality": SleepQuality.SEVERE_DEFICIT, "sleep_debt_hours": -1.5,
        "rolling_debt_7d_hours": 10.5})
    [rule] = adjust_app_blocks(ctx, rested_but_indebted, []).data
    assert "-1.5" not in rule.reason and "10.5 h" in rule.reason
