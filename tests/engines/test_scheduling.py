"""Pruebas del Motor 1 — plan del día sin solapamientos."""

from datetime import date, time

from jomai.core.models import (
    ApprovalStatus,
    BlockKind,
    CalendarEvent,
    DayPlan,
    SignalType,
    Task,
    TaskCategory,
    TaskStatus,
    TimeRange,
)
from jomai.engines.daily_life import plan_day
from jomai.engines.daily_life.scheduling import day_window
from tests.mocks import factories as f


def assert_no_overlaps(plan: DayPlan) -> None:
    starts = [b.time_range.start for b in plan.blocks]
    assert starts == sorted(starts)
    for i, a in enumerate(plan.blocks):
        for b in plan.blocks[i + 1:]:
            assert not a.time_range.overlaps(b.time_range), (a.title, b.title)


def _block(plan: DayPlan, title: str):
    return next(b for b in plan.blocks if b.title == title)


def _signals(result, kind: SignalType):
    return [s for s in result.signals if s.type == kind]


# --- Ventana del día -------------------------------------------------------


def test_day_window_default(ctx):
    assert day_window(ctx) == TimeRange(start=f.local(2026, 12, 2, 7), end=f.local(2026, 12, 2, 23))


def test_day_window_starts_at_now_rounded(ctx):
    later = ctx.model_copy(update={"now": f.local(2026, 12, 2, 8, 2)})
    assert day_window(later).start == f.local(2026, 12, 2, 8, 5)


def test_day_window_crosses_midnight(ctx, user):
    owl = user.model_copy(update={"sleep": user.sleep.model_copy(update={"target_bedtime": time(1, 0)})})
    window = day_window(ctx.model_copy(update={"user": owl}))
    assert window.end == f.local(2026, 12, 3, 1)


# --- Conflictos de eventos -------------------------------------------------


def test_flexible_event_moved_after_critical(ctx, user):
    meeting = f.make_conflicting_event(user)
    result = plan_day(ctx, [], [*f.make_events(user), meeting])
    plan = result.data

    assert len(plan.proposals) == 1
    proposal = plan.proposals[0]
    assert proposal.event_id == meeting.id
    assert proposal.original == meeting.time_range
    assert proposal.proposed == TimeRange(start=f.local(2026, 12, 2, 11, 15),
                                          end=f.local(2026, 12, 2, 12, 15))
    assert proposal.status == ApprovalStatus.PENDING

    block = _block(plan, "Reunión de equipo")
    assert block.is_proposed and block.time_range == proposal.proposed

    conflicts = _signals(result, SignalType.SCHEDULE_CONFLICT)
    assert len(conflicts) == 1
    assert conflicts[0].severity == 0.4
    assert conflicts[0].payload["proposal_id"] == str(proposal.id)
    assert_no_overlaps(plan)


def test_critical_never_moved(ctx, user):
    dentist = f.make_events(user)[0]
    plan = plan_day(ctx, [], [*f.make_events(user), f.make_conflicting_event(user)]).data
    assert _block(plan, "Cita con el dentista").time_range == dentist.time_range
    assert dentist.id not in {p.event_id for p in plan.proposals}


def test_two_critical_conflict_signal_only(ctx, user):
    dentist = f.make_events(user)[0]
    exam = CalendarEvent(user_id=user.id, title="Examen médico", is_critical=True,
                         time_range=TimeRange(start=f.local(2026, 12, 2, 10, 30),
                                              end=f.local(2026, 12, 2, 11, 30)))
    result = plan_day(ctx, [], [dentist, exam])
    assert result.data.proposals == []
    conflicts = _signals(result, SignalType.SCHEDULE_CONFLICT)
    assert len(conflicts) == 1
    assert conflicts[0].severity == 1.0
    assert set(conflicts[0].related_entity_ids) == {dentist.id, exam.id}


def test_events_outside_day_ignored(ctx, user):
    other_day = CalendarEvent(user_id=user.id, title="Viaje",
                              time_range=TimeRange(start=f.local(2026, 12, 5, 9),
                                                   end=f.local(2026, 12, 5, 10)))
    plan = plan_day(ctx, [], [*f.make_events(user), other_day]).data
    assert "Viaje" not in {b.title for b in plan.blocks}
    assert {b.kind for b in plan.blocks} == {BlockKind.EVENT}
    assert plan.day == date(2026, 12, 2)


# --- Colocación de tareas y DEADLINE_RISK -----------------------------------


def _full_scenario(ctx, user):
    return plan_day(ctx, f.make_tasks(user), [*f.make_events(user), f.make_conflicting_event(user)])


def _task_range(plan: DayPlan, title: str) -> tuple:
    b = next(b for b in plan.blocks if b.kind == BlockKind.TASK and b.title == title)
    return b.time_range.start, b.time_range.end


def test_full_day_plan(ctx, user):
    plan = _full_scenario(ctx, user).data
    L = f.local
    assert _task_range(plan, "Pagar condominio") == (L(2026, 12, 2, 7), L(2026, 12, 2, 7, 10))
    assert _task_range(plan, "Leer capítulo de libro") == (L(2026, 12, 2, 7, 10), L(2026, 12, 2, 7, 55))
    assert _task_range(plan, "Organizar armario") == (L(2026, 12, 2, 7, 55), L(2026, 12, 2, 8, 55))
    assert _task_range(plan, "Entregar informe trimestral") == (L(2026, 12, 2, 12, 15),
                                                                 L(2026, 12, 2, 14, 15))
    assert plan.unscheduled == []
    assert_no_overlaps(plan)


def test_no_overlaps_property(ctx, user):
    for result in (_full_scenario(ctx, user), plan_day(ctx, f.make_tasks(user), [])):
        assert_no_overlaps(result.data)


def test_work_tasks_inside_work_window(ctx, user):
    plan = _full_scenario(ctx, user).data
    work_start, work_end = f.local(2026, 12, 2, 9), f.local(2026, 12, 2, 17)
    by_title = {t.title: t for t in f.make_tasks(user)}
    for block in plan.blocks:
        if block.kind != BlockKind.TASK:
            continue
        inside = work_start <= block.time_range.start and block.time_range.end <= work_end
        is_work = by_title[block.title].category == TaskCategory.WORK
        assert inside == is_work, block.title


def test_high_energy_prefers_peak_hours(ctx, user):
    peak11 = user.model_copy(update={"peak_energy_hours": [11]})
    c = ctx.model_copy(update={"user": peak11})
    plan = plan_day(c, f.make_tasks(peak11), []).data
    assert _task_range(plan, "Entregar informe trimestral") == (f.local(2026, 12, 2, 11),
                                                                 f.local(2026, 12, 2, 13))


def test_task_must_finish_before_due(ctx, user):
    urgent = Task(user_id=user.id, title="Preparar maleta", estimated_minutes=120,
                  due_at=f.local(2026, 12, 2, 8))
    result = plan_day(ctx, [urgent], [])
    assert [u.reason for u in result.data.unscheduled] == ["no cabe antes de la fecha límite"]
    risks = _signals(result, SignalType.DEADLINE_RISK)
    assert len(risks) == 1 and risks[0].severity == 1.0
    assert risks[0].related_entity_ids == [urgent.id]


def test_task_longer_than_any_gap(ctx, user):
    huge = Task(user_id=user.id, title="Maratón de series", estimated_minutes=20 * 60)
    plan = plan_day(ctx, [huge, *f.make_tasks(user)], f.make_events(user)).data
    assert [(u.title, u.reason) for u in plan.unscheduled] == [
        ("Maratón de series", "no hay hueco suficiente")]
    assert_no_overlaps(plan)


def test_day_already_over(ctx, user):
    late = ctx.model_copy(update={"now": f.local(2026, 12, 2, 23, 30)})
    plan = plan_day(late, f.make_tasks(user), f.make_events(user)).data
    assert [b for b in plan.blocks if b.kind == BlockKind.TASK] == []
    assert len(plan.unscheduled) == 4


def test_deferred_due_soon_raises_risk(ctx, user):
    tasks = f.make_tasks(user)
    tasks[1] = tasks[1].model_copy(update={"due_at": f.local(2026, 12, 3, 13)})  # +30 h
    low = ctx.model_copy(update={"low_energy_mode": True})
    result = plan_day(low, tasks, [])
    risks = {s.related_entity_ids[0]: s.severity for s in _signals(result, SignalType.DEADLINE_RISK)}
    assert risks == {tasks[1].id: 0.7}
    assert tasks[1].id in {u.task_id for u in result.data.unscheduled}


# --- Correcciones de la revisión final ---------------------------------------


def test_past_conflict_ignored(ctx, user):
    noon = ctx.model_copy(update={"now": f.local(2026, 12, 2, 12)})
    meeting = f.make_conflicting_event(user)
    result = plan_day(noon, f.make_tasks(user), [*f.make_events(user), meeting])
    assert result.data.proposals == []
    assert _signals(result, SignalType.SCHEDULE_CONFLICT) == []
    block = _block(result.data, "Reunión de equipo")
    assert block.time_range == meeting.time_range and not block.is_proposed
    assert _task_range(result.data, "Entregar informe trimestral")[0] == f.local(2026, 12, 2, 12)


def test_in_progress_event_not_moved(ctx, user):
    now = ctx.model_copy(update={"now": f.local(2026, 12, 2, 10, 45)})
    meeting = f.make_conflicting_event(user)  # 10:30–11:30, ya empezó
    review = CalendarEvent(user_id=user.id, title="Revisión crítica", is_critical=True,
                           time_range=TimeRange(start=f.local(2026, 12, 2, 11),
                                                end=f.local(2026, 12, 2, 12)))
    result = plan_day(now, [], [meeting, review])
    assert result.data.proposals == []
    conflicts = _signals(result, SignalType.SCHEDULE_CONFLICT)
    assert [s.severity for s in conflicts] == [0.8]


def test_runs_are_reproducible(ctx, user):
    events = [*f.make_events(user), f.make_conflicting_event(user)]
    a = plan_day(ctx, f.make_tasks(user), events)
    b = plan_day(ctx, f.make_tasks(user), events)
    assert a.data.proposals == b.data.proposals
    assert a.signals == b.signals
    assert all(s.emitted_at == ctx.now for s in a.signals)


def test_ties_do_not_depend_on_input_order(ctx, user):
    twins = [Task(user_id=user.id, title="Llamar al banco", estimated_minutes=30) for _ in range(3)]
    forward = plan_day(ctx, twins, []).data.blocks
    backward = plan_day(ctx, list(reversed(twins)), []).data.blocks
    assert [b.ref_id for b in forward] == [b.ref_id for b in backward]


def test_user_deferred_task_due_soon_raises_risk(ctx, user):
    deferred = Task(user_id=user.id, title="Renovar pasaporte", status=TaskStatus.DEFERRED,
                    due_at=f.local(2026, 12, 2, 10))
    result = plan_day(ctx, [deferred], [])
    risks = _signals(result, SignalType.DEADLINE_RISK)
    assert [(s.related_entity_ids, s.severity) for s in risks] == [([deferred.id], 1.0)]
    assert deferred.id in {u.task_id for u in result.data.unscheduled}


def test_task_placed_after_midnight(ctx, user):
    owl = user.model_copy(update={"sleep": user.sleep.model_copy(update={"target_bedtime": time(1, 0)})})
    late = ctx.model_copy(update={"user": owl, "now": f.local(2026, 12, 2, 23, 50)})
    task = Task(user_id=user.id, title="Responder correos", estimated_minutes=30)
    plan = plan_day(late, [task], []).data
    assert _task_range(plan, "Responder correos") == (f.local(2026, 12, 2, 23, 50),
                                                      f.local(2026, 12, 3, 0, 20))


def test_due_at_in_utc_respected_by_plan(ctx, user):
    from datetime import UTC

    urgent = Task(user_id=user.id, title="Preparar maleta", estimated_minutes=120,
                  due_at=f.local(2026, 12, 2, 8).astimezone(UTC))
    plan = plan_day(ctx, [urgent], []).data
    assert [u.reason for u in plan.unscheduled] == ["no cabe antes de la fecha límite"]
