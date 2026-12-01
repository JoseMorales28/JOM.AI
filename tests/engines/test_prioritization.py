"""Pruebas del Motor 1 — priorización ponderada de tareas."""

from datetime import timedelta, timezone

import pytest

from jomai.core.models import EngineName, Task, TaskStatus
from jomai.engines.daily_life import LOW_ENERGY_REASON, PriorityWeights, prioritize_tasks
from tests.mocks import factories as f

EXPECTED = {
    "Entregar informe trimestral": 0.975,
    "Pagar condominio": 0.6205,
    "Leer capítulo de libro": 0.175,
    "Organizar armario": 0.1625,
}


def test_scores_and_order(ctx, user):
    result = prioritize_tasks(ctx, f.make_tasks(user))
    assert {t.title: t.priority_score for t in result.data} == EXPECTED
    assert [t.title for t in result.data] == list(EXPECTED)


def test_deadline_term_bounds(ctx, user):
    base = Task(user_id=user.id, title="X", urgency=3, impact=3, energy_required=3)
    overdue = base.model_copy(update={"title": "vencida", "due_at": ctx.now - timedelta(hours=1)})
    far = base.model_copy(update={"title": "lejana", "due_at": ctx.now + timedelta(hours=200)})
    scores = {t.title: t.priority_score for t in prioritize_tasks(ctx, [overdue, far, base]).data}
    w = PriorityWeights()
    assert scores["vencida"] - scores["lejana"] == pytest.approx(w.deadline)
    assert scores["lejana"] == scores["X"]  # a 200 h el término es 0, como sin fecha


def test_due_at_in_utc_is_equivalent(ctx, user):
    local_task = f.make_tasks(user)[0]
    utc_task = local_task.model_copy(update={"due_at": local_task.due_at.astimezone(timezone.utc)})
    a = prioritize_tasks(ctx, [local_task]).data[0].priority_score
    b = prioritize_tasks(ctx, [utc_task]).data[0].priority_score
    assert a == b


def test_low_energy_mode_defers_non_essential(ctx, user):
    low = ctx.model_copy(update={"low_energy_mode": True})
    result = prioritize_tasks(low, f.make_tasks(user))
    by_title = {t.title: t for t in result.data}
    assert by_title["Entregar informe trimestral"].status == TaskStatus.PENDING
    for title, task in by_title.items():
        if title != "Entregar informe trimestral":
            assert task.status == TaskStatus.DEFERRED
            assert task.deferred_reason == LOW_ENERGY_REASON
            assert task.priority_score is not None


def test_ignores_done_and_cancelled(ctx, user):
    tasks = f.make_tasks(user)
    tasks[2] = tasks[2].model_copy(update={"status": TaskStatus.DONE})
    result = prioritize_tasks(ctx, tasks)
    assert "Leer capítulo de libro" not in {t.title for t in result.data}
    assert len(result.warnings) == 1


def test_inputs_not_mutated(ctx, user):
    tasks = f.make_tasks(user)
    prioritize_tasks(ctx, tasks)
    assert all(t.priority_score is None for t in tasks)


def test_result_envelope(ctx, user):
    result = prioritize_tasks(ctx, f.make_tasks(user))
    assert result.engine == EngineName.DAILY_LIFE
    assert result.user_id == user.id
