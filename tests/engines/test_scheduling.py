"""Pruebas del Motor 1 — plan del día sin solapamientos."""

from datetime import date, time

from jomai.core.models import (
    ApprovalStatus,
    BlockKind,
    CalendarEvent,
    DayPlan,
    SignalType,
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
