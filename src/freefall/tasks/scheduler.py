"""Scheduled routines: run saved routines or plain tasks on a 5-field cron
schedule through the connected Freefall session and its full SafetyGate (public #140).

Schedules are kept in one owner-only JSON file (~/.freefall/schedules.json).
Secrets are rejected on save; scheduled jobs only run in `background` or `dry-run`
mode (never silent `drive`), and every mutating step still passes the safety gate.
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ..decide.local import readings
from ..redact import redact
from ..safety.gate import SENSITIVE_FIELD

try:
    import fcntl
except ImportError:
    fcntl = None

FILE_NAME = "schedules.json"
MAX_SCHEDULES = 32
MAX_NAME_CHARS = 80
MAX_REQUEST_CHARS = 512
MAX_TARGET_CHARS = 256
ALLOWED_MODES = frozenset({"background", "dry-run"})


class ScheduleError(ValueError):
    """An invalid cron expression, schedule entry, or unreadable schedule file."""


def _public_line(value: Any, limit: int) -> bool:
    return (
        isinstance(value, str)
        and 0 < len(value) <= limit
        and bool(value.strip())
        and value.isprintable()
        and redact(value) == value
    )


def _parse_cron_field(field: str, lo: int, hi: int, *, sunday_seven: bool = False) -> frozenset[int]:
    values: set[int] = set()
    for part in field.split(","):
        part = part.strip()
        if not part:
            raise ScheduleError(f"empty cron segment in {field!r}")
        step = 1
        if "/" in part:
            base, step_s = part.split("/", 1)
            if not step_s.isdigit() or int(step_s) <= 0:
                raise ScheduleError(f"invalid cron step {part!r}")
            step = int(step_s)
        else:
            base = part
        if base == "*":
            start, end = lo, hi
        elif "-" in base:
            a, b = base.split("-", 1)
            if not (a.isdigit() and b.isdigit()):
                raise ScheduleError(f"invalid cron range {part!r}")
            start, end = int(a), int(b)
        elif base.isdigit():
            start = end = int(base)
        else:
            raise ScheduleError(f"invalid cron token {part!r}")
        max_allowed = 7 if sunday_seven else hi
        if not (lo <= start <= max_allowed and lo <= end <= max_allowed) or start > end:
            raise ScheduleError(f"cron value out of range {part!r} ({lo}..{max_allowed})")
        for v in range(start, end + 1, step):
            values.add(0 if (sunday_seven and v == 7) else v)
    if not values:
        raise ScheduleError(f"cron field {field!r} matches nothing")
    return frozenset(values)


@dataclass(frozen=True)
class CronSchedule:
    expr: str
    minutes: frozenset[int]
    hours: frozenset[int]
    days: frozenset[int]
    months: frozenset[int]
    weekdays: frozenset[int]  # 0=Sunday .. 6=Saturday
    dom_wild: bool
    dow_wild: bool

    @classmethod
    def parse(cls, expr: str) -> CronSchedule:
        if not isinstance(expr, str):
            raise ScheduleError("cron expression must be a string")
        parts = expr.strip().split()
        if len(parts) != 5:
            raise ScheduleError(f"cron must have 5 fields (min hour dom mon dow), got {expr!r}")
        m, h, dom, mon, dow = parts
        return cls(
            expr=" ".join(parts),
            minutes=_parse_cron_field(m, 0, 59),
            hours=_parse_cron_field(h, 0, 23),
            days=_parse_cron_field(dom, 1, 31),
            months=_parse_cron_field(mon, 1, 12),
            weekdays=_parse_cron_field(dow, 0, 6, sunday_seven=True),
            dom_wild=(dom == "*"),
            dow_wild=(dow == "*"),
        )

    def matches(self, dt: datetime) -> bool:
        if dt.minute not in self.minutes or dt.hour not in self.hours or dt.month not in self.months:
            return False
        # Standard cron weekday: 0=Sunday, 1=Monday .. 6=Saturday.
        cron_dow = (dt.weekday() + 1) % 7
        dom_ok = dt.day in self.days
        dow_ok = cron_dow in self.weekdays
        if not self.dom_wild and not self.dow_wild:
            return dom_ok or dow_ok
        return dom_ok and dow_ok

    def next_after(self, after: datetime) -> datetime:
        """Earliest minute strictly after `after` matching this schedule."""
        cur = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
        limit = cur + timedelta(days=366 * 4)
        while cur <= limit:
            if cur.month not in self.months:
                # Jump to the first day of next month.
                y, m = (cur.year + 1, 1) if cur.month == 12 else (cur.year, cur.month + 1)
                cur = cur.replace(year=y, month=m, day=1, hour=0, minute=0)
                continue
            cron_dow = (cur.weekday() + 1) % 7
            dom_ok = cur.day in self.days
            dow_ok = cron_dow in self.weekdays
            day_ok = (dom_ok or dow_ok) if (not self.dom_wild and not self.dow_wild) else (dom_ok and dow_ok)
            if not day_ok:
                cur = (cur + timedelta(days=1)).replace(hour=0, minute=0)
                continue
            if cur.hour not in self.hours:
                cur = (cur + timedelta(hours=1)).replace(minute=0)
                continue
            if cur.minute in self.minutes:
                return cur
            cur += timedelta(minutes=1)
        raise ScheduleError(f"cron expression {self.expr!r} has no upcoming run within 4 years")

    def most_recent_at_or_before(self, now: datetime, *, window_minutes: int = 120) -> datetime | None:
        """Latest matching minute <= `now` within `window_minutes` (for missed-tick detection)."""
        cur = now.replace(second=0, microsecond=0)
        for _ in range(max(1, window_minutes) + 1):
            if self.matches(cur):
                return cur
            cur -= timedelta(minutes=1)
        return None


def cron_from_interval(minutes: int) -> str:
    if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= 1440:
        raise ScheduleError("interval minutes must be between 1 and 1440")
    if minutes < 60:
        if 60 % minutes == 0:
            return f"*/{minutes} * * * *"
        return f"*/{minutes} * * * *"
    if minutes % 60 == 0:
        hours = minutes // 60
        return "0 0 * * *" if hours == 24 else f"0 */{hours} * * *"
    raise ScheduleError("intervals over 60 minutes must be whole hours (e.g. 60, 120, 360) or use --cron")


@dataclass(frozen=True)
class ScheduledJob:
    name: str
    cron: str
    request: str
    target: str = ""
    routine_name: str = ""
    mode: str = "background"
    enabled: bool = True
    last_run_at: str = ""
    last_status: str = ""

    def validate(self) -> ScheduledJob:
        name = self.name.strip() if isinstance(self.name, str) else ""
        if not _public_line(name, MAX_NAME_CHARS):
            raise ScheduleError(f"schedule name must be 1-{MAX_NAME_CHARS} printable characters with no secrets")
        parsed = CronSchedule.parse(self.cron)
        req = self.request.strip() if isinstance(self.request, str) else ""
        rname = self.routine_name.strip() if isinstance(self.routine_name, str) else ""
        if not req and rname:
            req = f"run {rname}"
        if not _public_line(req, MAX_REQUEST_CHARS):
            raise ScheduleError(f"schedule request must be 1-{MAX_REQUEST_CHARS} printable characters with no secrets")
        if any(SENSITIVE_FIELD.search(r) for r in readings(req)):
            raise ScheduleError("schedule request reads like it holds a secret, so it cannot be saved")
        target = self.target.strip() if isinstance(self.target, str) else ""
        if target and not _public_line(target, MAX_TARGET_CHARS):
            raise ScheduleError(f"schedule target must be printable and at most {MAX_TARGET_CHARS} characters")
        if rname and not _public_line(rname, MAX_NAME_CHARS):
            raise ScheduleError(f"routine_name must be printable and at most {MAX_NAME_CHARS} characters")
        if self.mode not in ALLOWED_MODES:
            raise ScheduleError(f"scheduled mode must be one of {sorted(ALLOWED_MODES)}, got {self.mode!r}")
        if not isinstance(self.enabled, bool):
            raise ScheduleError("enabled must be a boolean")
        return replace(self, name=name, cron=parsed.expr, request=req, target=target, routine_name=rname)

    def task_text(self) -> str:
        return f"run {self.routine_name}" if self.routine_name else self.request

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "cron": self.cron,
            "request": self.request,
            "target": self.target,
            "routine_name": self.routine_name,
            "mode": self.mode,
            "enabled": self.enabled,
            "last_run_at": self.last_run_at,
            "last_status": self.last_status,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScheduledJob:
        if not isinstance(data, dict):
            raise ScheduleError("schedule entry must be an object")
        return cls(
            name=str(data.get("name", "")),
            cron=str(data.get("cron", "")),
            request=str(data.get("request", "")),
            target=str(data.get("target", "")),
            routine_name=str(data.get("routine_name", "")),
            mode=str(data.get("mode", "background")),
            enabled=bool(data.get("enabled", True)),
            last_run_at=str(data.get("last_run_at", "")),
            last_status=str(data.get("last_status", "")),
        ).validate()


def _key(name: str) -> str:
    return " ".join(name.split()).casefold()


class ScheduleStore:
    """Owner-only JSON store for scheduled routines (~/.freefall/schedules.json)."""

    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser()

    @classmethod
    def in_data_dir(cls, data_dir: str | Path) -> ScheduleStore:
        return cls(Path(data_dir).expanduser() / FILE_NAME)

    @contextmanager
    def _locked(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.path.with_suffix(".lock")
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            if fcntl is not None:
                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except OSError:
                    pass
            os.close(fd)

    def _read(self) -> list[ScheduledJob]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as exc:
            raise ScheduleError(f"cannot read {self.path}: {exc}") from exc
        if not isinstance(raw, dict) or not isinstance(raw.get("schedules"), list):
            raise ScheduleError(f"cannot read {self.path}: missing schedules list")
        jobs: list[ScheduledJob] = []
        seen: set[str] = set()
        for entry in raw["schedules"]:
            if len(jobs) >= MAX_SCHEDULES:
                break
            try:
                job = ScheduledJob.from_dict(entry)
            except ScheduleError:
                continue
            k = _key(job.name)
            if k not in seen:
                seen.add(k)
                jobs.append(job)
        return jobs

    def _write(self, jobs: list[ScheduledJob]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"version": 1, "schedules": [j.to_dict() for j in jobs]}, ensure_ascii=False, indent=2)
        fd, tmp_name = tempfile.mkstemp(dir=str(self.path.parent), prefix=self.path.name + ".", suffix=".tmp")
        try:
            os.chmod(tmp_name, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload + "\n")
            os.replace(tmp_name, self.path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def list(self) -> list[ScheduledJob]:
        return self._read()

    def get(self, name: str) -> ScheduledJob | None:
        k = _key(name)
        return next((j for j in self._read() if _key(j.name) == k), None)

    def add(self, job: ScheduledJob) -> ScheduledJob:
        valid = job.validate()
        with self._locked():
            jobs = self._read()
            k = _key(valid.name)
            replaced = False
            out: list[ScheduledJob] = []
            for existing in jobs:
                if _key(existing.name) == k:
                    out.append(valid)
                    replaced = True
                else:
                    out.append(existing)
            if not replaced:
                if len(out) >= MAX_SCHEDULES:
                    raise ScheduleError(f"at most {MAX_SCHEDULES} schedules are allowed")
                out.append(valid)
            self._write(out)
        return valid

    def set_enabled(self, name: str, enabled: bool) -> ScheduledJob:
        k = _key(name)
        with self._locked():
            jobs = self._read()
            found: ScheduledJob | None = None
            out: list[ScheduledJob] = []
            for j in jobs:
                if _key(j.name) == k:
                    found = replace(j, enabled=enabled)
                    out.append(found)
                else:
                    out.append(j)
            if found is None:
                raise ScheduleError(f"no schedule named {name!r}")
            self._write(out)
        return found

    def remove(self, name: str) -> bool:
        k = _key(name)
        with self._locked():
            jobs = self._read()
            out = [j for j in jobs if _key(j.name) != k]
            if len(out) == len(jobs):
                return False
            self._write(out)
        return True

    def record_run(self, name: str, when: datetime, status: str) -> None:
        k = _key(name)
        stamp = when.replace(second=0, microsecond=0).isoformat()
        with self._locked():
            jobs = self._read()
            changed = False
            out: list[ScheduledJob] = []
            for j in jobs:
                if _key(j.name) == k:
                    out.append(replace(j, last_run_at=stamp, last_status=status[:120]))
                    changed = True
                else:
                    out.append(j)
            if changed:
                self._write(out)


class RoutineScheduler:
    """Checks due schedules in the brain server and dispatches them to an idle session."""

    def __init__(
        self,
        cfg,
        hub,
        *,
        store: ScheduleStore | None = None,
        poll_s: float = 15.0,
        now_fn=None,
    ):
        self.cfg = cfg
        self.hub = hub
        self.store = store or ScheduleStore.in_data_dir(cfg.data_dir)
        self.poll_s = poll_s
        self.now_fn = now_fn or datetime.now

    def _is_due(self, job: ScheduledJob, now: datetime) -> datetime | None:
        if not job.enabled:
            return None
        try:
            cron = CronSchedule.parse(job.cron)
        except ScheduleError:
            return None
        slot = cron.most_recent_at_or_before(now, window_minutes=5)
        if slot is None:
            return None
        if job.last_run_at:
            try:
                last = datetime.fromisoformat(job.last_run_at)
                if last.tzinfo is not None and slot.tzinfo is None:
                    last = last.replace(tzinfo=None)
                if last >= slot:
                    return None
            except ValueError:
                pass
        return slot

    async def tick(self) -> list[tuple[str, str]]:
        """Run one scheduler pass. Returns (job_name, status) for due jobs handled."""
        now = self.now_fn()
        results: list[tuple[str, str]] = []
        try:
            jobs = self.store.list()
        except ScheduleError:
            return results
        for job in jobs:
            slot = self._is_due(job, now)
            if slot is None:
                continue
            status = await self.dispatch(job)
            self.store.record_run(job.name, slot, status)
            results.append((job.name, status))
        return results

    async def dispatch(self, job: ScheduledJob) -> str:
        sessions = list(getattr(self.hub, "sessions", ()))
        if not sessions:
            return "skipped:no_session"
        session = sessions[0]
        if getattr(session, "job", None) and not session.job.done():
            return "skipped:busy"
        if getattr(session, "stopping", False):
            return "skipped:stopping"
        try:
            await session.call("run_task", text=job.task_text(), mode=job.mode)
            return "started"
        except Exception as exc:
            return f"error:{redact(str(exc))}"[:120]

    async def run_forever(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                pass
            await asyncio.sleep(self.poll_s)
