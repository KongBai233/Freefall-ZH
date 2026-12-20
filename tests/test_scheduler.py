"""Tests for cron parsing, schedule storage, and RoutineScheduler dispatch."""

import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest

from freefall.tasks.scheduler import (
    CronSchedule,
    RoutineScheduler,
    ScheduledJob,
    ScheduleError,
    ScheduleStore,
    cron_from_interval,
)


def test_cron_parse_and_next_after():
    c = CronSchedule.parse("30 9 * * 1-5")
    # 2026-12-18 is a Friday; 09:00 -> next is 09:30 same day.
    nxt = c.next_after(datetime(2026, 12, 18, 9, 0))
    assert nxt == datetime(2026, 12, 18, 9, 30)
    # After Friday 09:30 -> jumps over Saturday & Sunday to Monday Dec 21 09:30.
    nxt2 = c.next_after(datetime(2026, 12, 18, 9, 30))
    assert nxt2 == datetime(2026, 12, 21, 9, 30)

    # Sunday matches both 0 and 7.
    sun0 = CronSchedule.parse("0 10 * * 0")
    sun7 = CronSchedule.parse("0 10 * * 7")
    assert sun0.matches(datetime(2026, 12, 20, 10, 0))
    assert sun7.matches(datetime(2026, 12, 20, 10, 0))

    # Step syntax.
    step = CronSchedule.parse("*/15 * * * *")
    assert step.next_after(datetime(2026, 12, 17, 22, 16)) == datetime(2026, 12, 17, 22, 30)

    assert cron_from_interval(30) == "*/30 * * * *"
    assert cron_from_interval(120) == "0 */2 * * *"

    with pytest.raises(ScheduleError):
        CronSchedule.parse("bad cron")
    with pytest.raises(ScheduleError):
        CronSchedule.parse("99 * * * *")


def test_schedule_store_crud_and_safety(tmp_path):
    store = ScheduleStore(tmp_path / "schedules.json")
    job = store.add(ScheduledJob(name="晨间巡检", cron="0 9 * * 1-5", request="检查今日日程", mode="background"))
    assert job.name == "晨间巡检"
    assert len(store.list()) == 1
    assert (store.path.stat().st_mode & 0o777) == 0o600

    # Secret-like requests and silent drive mode are rejected.
    with pytest.raises(ScheduleError):
        store.add(ScheduledJob(name="bad", cron="0 9 * * *", request="type my password into login"))
    with pytest.raises(ScheduleError):
        store.add(ScheduledJob(name="bad2", cron="0 9 * * *", request="check mail", mode="drive"))

    store.set_enabled("晨间巡检", False)
    assert store.get("晨间巡检").enabled is False
    store.set_enabled("晨间巡检", True)
    assert store.get("晨间巡检").enabled is True
    assert store.remove("晨间巡检") is True
    assert store.list() == []


def test_scheduler_tick_dispatches_once_and_respects_busy(tmp_path):
    store = ScheduleStore(tmp_path / "schedules.json")
    store.add(ScheduledJob(name="hourly", cron="0 * * * *", request="整理待办事项", mode="background"))

    called = []

    class FakeSession:
        def __init__(self, busy=False):
            self.stopping = False
            self.job = SimpleNamespace(done=lambda: not busy) if busy else None

        async def call(self, op, **kwargs):
            called.append((op, kwargs))
            return {"task_id": 1}

    now = datetime(2026, 12, 17, 10, 1)
    hub = SimpleNamespace(sessions=[FakeSession(busy=False)])
    cfg = SimpleNamespace(data_dir=str(tmp_path))
    sched = RoutineScheduler(cfg, hub, store=store, now_fn=lambda: now)

    res1 = asyncio.run(sched.tick())
    assert res1 == [("hourly", "started")]
    assert called == [("run_task", {"text": "整理待办事项", "mode": "background"})]

    # Same scheduled minute slot does not fire twice.
    res2 = asyncio.run(sched.tick())
    assert res2 == []

    # Next hour when session is busy: skipped, never interrupts active user task.
    now2 = datetime(2026, 12, 17, 11, 0)
    hub.sessions = [FakeSession(busy=True)]
    sched2 = RoutineScheduler(cfg, hub, store=store, now_fn=lambda: now2)
    res3 = asyncio.run(sched2.tick())
    assert res3 == [("hourly", "skipped:busy")]
