"""Routines (BUILD.md 17.5): recurring agent tasks on a cron schedule.

"Every Tuesday and Thursday at 5, summarize my reminders" is turned into
{cron, task, title, when} by a JSON-constrained complete() call, confirmed by
voice, stored in routines.json and scheduled with APScheduler while the app
runs. A missed run catches up once after wake (coalesce + grace time). A
routine pauses after 3 consecutive failures; offline failures do not count.

The model only extracts the days and the time as spoken; code builds the cron
(the 9B wrote wrong cron expressions when asked directly, see phase-6.md).

Calls: the agent engine's complete (llm/engine.py types), apscheduler (CronTrigger,
    AsyncIOScheduler), json_repair, AgentManager.run_job_and_wait, Brain.speak.
Needs: the AgentManager from agents/loop.py (engine access, running jobs) and a
    path for routines.json in the data folder.
Used by: agents/loop.py (creates Routines, asks looks_like_routine / parse_request
    for routine requests), home_api.py (list and actions in Home > Routines).
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from json_repair import repair_json

from ..llm.engine import ChatMessage, GenParams

if TYPE_CHECKING:
    from .loop import AgentManager

log = logging.getLogger(__name__)

ROUTINE_SCHEMA = {
    "type": "object",
    "required": ["days", "time", "task", "title"],
    "properties": {
        "days": {"type": "array", "items": {"type": "string"},
                 "description": "daily, weekdays, weekends, or day names like tuesday"},
        "time": {"type": "string", "description": "the time exactly as the user said it, e.g. 5, 5 pm, 9:30 in the morning"},
        "task": {"type": "string"},
        "title": {"type": "string"},
    },
}
ROUTINE_PROMPT = (
    "Extract a recurring task from the user's request. Reply with JSON only: "
    '{"days": ["<daily | weekdays | weekends | monday ... sunday>"], "time": "<the time exactly as said, or empty>", '
    '"task": "<what to do each time, as an instruction>", "title": "<2 to 5 words>"}. '
    "Do not convert the time; copy the user's words. Never use em dashes."
)
ROUTINE_WORDS = re.compile(r"\b(every|each|daily|weekly|weekdays?|monthly|hourly|every morning|every evening)\b", re.IGNORECASE)
OFFLINE_HINTS = ("network", "offline", "connection", "unreachable", "timed out", "name resolution")
MAX_FAILURES = 3
DAY_NUM = {"sunday": 0, "monday": 1, "tuesday": 2, "wednesday": 3, "thursday": 4, "friday": 5, "saturday": 6}
DAY_NAME = {v: k.capitalize() for k, v in DAY_NUM.items()}


def looks_like_routine(text: str) -> bool:
    """True if a task mentions repetition ("every", "daily", ...). Calls: nothing. Needs: nothing."""
    return bool(ROUTINE_WORDS.search(text))


def validate_cron(expr: str) -> str:
    """Normalize a 5-field cron expression and check APScheduler accepts it.

    Calls: apscheduler CronTrigger.from_crontab. Needs: nothing from other files.
    """
    from apscheduler.triggers.cron import CronTrigger

    expr = " ".join(expr.split())
    if len(expr.split()) != 5:
        raise ValueError(f"cron needs 5 fields: {expr!r}")
    CronTrigger.from_crontab(expr)
    return expr


def parse_time(spoken: str) -> tuple[int, int]:
    """'5' -> 17:00, '5 pm' -> 17:00, '9:30 in the morning' -> 9:30, 'noon' -> 12:00, '' -> 9:00.
    Without am/pm, hours 1 to 6 are read as afternoon or evening.

    Calls: nothing. Needs: the time words extracted by the model.
    """
    t = spoken.lower().strip()
    if not t:
        return 9, 0
    if "noon" in t or "midday" in t:
        return 12, 0
    if "midnight" in t:
        return 0, 0
    m = re.search(r"(\d{1,2})(?:[:.](\d{2}))?", t)
    if not m:
        named = {"morning": 9, "afternoon": 14, "evening": 18, "night": 21}
        for k, v in named.items():
            if k in t:
                return v, 0
        raise ValueError(f"no time in {spoken!r}")
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    pm = re.search(r"\b(pm|p\.m\.|afternoon|evening|tonight|night)\b", t)
    am = re.search(r"\b(am|a\.m\.|morning)\b", t)
    if pm and h < 12:
        h += 12
    elif am and h == 12:
        h = 0
    elif not pm and not am and 1 <= h <= 6:
        h += 12
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        raise ValueError(f"bad time {spoken!r}")
    return h, mi


def parse_days(days: list[str] | str) -> list[int] | None:
    """None means every day.

    Day words (daily, weekdays, weekends, names) -> cron day numbers (Sunday = 0).

    Calls: nothing. Needs: the days extracted by the model.
    """
    items = [days] if isinstance(days, str) else list(days or [])
    out: set[int] = set()
    for d in items:
        d = str(d).lower().strip()
        if d in ("daily", "every day", "everyday", "day", ""):
            return None
        if d in ("weekdays", "weekday"):
            out |= {1, 2, 3, 4, 5}
            continue
        if d in ("weekends", "weekend"):
            out |= {0, 6}
            continue
        match = next((n for name, n in DAY_NUM.items() if name.startswith(d[:3])), None)
        if match is None:
            raise ValueError(f"unknown day {d!r}")
        out.add(match)
    return sorted(out) if out and len(out) < 7 else None


def describe(days: list[int] | None, h: int, mi: int) -> str:
    """Spoken description, e.g. "every Tuesday and Thursday at 5 pm" (used in the confirmation).

    Calls: nothing. Needs: nothing from other files.
    """
    clock = f"{(h % 12) or 12}{':%02d' % mi if mi else ''} {'am' if h < 12 else 'pm'}"
    if days is None:
        return f"every day at {clock}"
    if days == [1, 2, 3, 4, 5]:
        return f"every weekday at {clock}"
    if days == [0, 6]:
        return f"every weekend day at {clock}"
    names = [DAY_NAME[d] for d in days]
    joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return f"every {joined} at {clock}"


def spec_from_fields(fields: dict) -> dict[str, str]:
    """Turn extracted {days, time, task, title} into {cron, task, title, when}.

    Calls: parse_days, parse_time, validate_cron, describe. Needs: nothing else.
    """
    days = parse_days(fields.get("days", []))
    h, mi = parse_time(str(fields.get("time", "")))
    dow = "*" if days is None else ",".join(str(d) for d in days)
    cron = validate_cron(f"{mi} {h} * * {dow}")
    task = str(fields.get("task", "")).strip()
    if not task:
        raise ValueError("empty task")
    return {"cron": cron, "task": task, "title": str(fields.get("title") or task[:40]).strip(),
            "when": describe(days, h, mi)}


def parse_routine_json(text: str) -> dict[str, str]:
    """Parse (and repair) the model's JSON and build the routine spec.

    Calls: json_repair.repair_json, spec_from_fields. Needs: nothing else.
    """
    data = repair_json(text, return_objects=True)
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    return spec_from_fields(data)


@dataclass
class Routine:
    """One stored routine and its run history. Calls: nothing. Needs: nothing."""

    title: str
    task: str
    cron: str
    when: str = ""
    id: str = field(default_factory=lambda: "rt_" + uuid.uuid4().hex[:8])
    paused: bool = False
    failures: int = 0
    last_run: str | None = None
    last_status: str | None = None
    created: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))


class Routines:
    """The routine list: storage in routines.json and scheduling with APScheduler.

    Calls: apscheduler, AgentManager.run_job_and_wait. Needs: the AgentManager.
    """

    def __init__(self, manager: "AgentManager", path: Path) -> None:
        """Load routines from disk; scheduling starts in `start`.

        Calls: load. Needs: the AgentManager and the routines.json path.
        """
        self.m = manager
        self.path = path
        self.items: dict[str, Routine] = {}
        self.scheduler = None
        self.load()

    # ------------------------------------------------------------ storage
    def load(self) -> None:
        """Read routines.json (a bad file is logged and ignored). Calls: json. Needs: nothing."""
        if self.path.exists():
            try:
                for r in json.loads(self.path.read_text()):
                    self.items[r["id"]] = Routine(**r)
            except (json.JSONDecodeError, TypeError, KeyError):
                log.exception("bad routines.json")

    def save(self) -> None:
        """Write routines.json. Calls: json. Needs: nothing."""
        self.path.write_text(json.dumps([asdict(r) for r in self.items.values()], indent=1))

    # ---------------------------------------------------------- scheduling
    def start(self) -> None:
        """Start the scheduler (coalesce missed runs, 12 h grace) and schedule every routine.

        Calls: apscheduler AsyncIOScheduler, _schedule. Needs: a running event loop.
        """
        from apscheduler.schedulers.asyncio import AsyncIOScheduler

        self.scheduler = AsyncIOScheduler(job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 12 * 3600})
        self.scheduler.start()
        for r in self.items.values():
            self._schedule(r)

    def _schedule(self, r: Routine) -> None:
        """(Re)register a routine's cron job, or remove it if paused.

        Calls: apscheduler add_job / remove_job / CronTrigger. Needs: a started scheduler.
        """
        if self.scheduler is None:
            return
        from apscheduler.triggers.cron import CronTrigger

        if self.scheduler.get_job(r.id):
            self.scheduler.remove_job(r.id)
        if not r.paused:
            self.scheduler.add_job(self.run, CronTrigger.from_crontab(r.cron), args=[r.id], id=r.id, replace_existing=True)

    def next_run(self, rid: str) -> str | None:
        """Next scheduled run time (ISO, minutes), or None. Calls: apscheduler get_job. Needs: nothing."""
        if self.scheduler is None:
            return None
        j = self.scheduler.get_job(rid)
        return j.next_run_time.isoformat(timespec="minutes") if j and j.next_run_time else None

    def list(self) -> list[dict[str, Any]]:
        """All routines with their next run (Home > Routines). Calls: next_run. Needs: nothing."""
        return [{**asdict(r), "next_run": self.next_run(r.id)} for r in self.items.values()]

    def add(self, spec: dict[str, str]) -> Routine:
        """Store and schedule a confirmed routine. Calls: save, _schedule. Needs: a spec from parse_request."""
        r = Routine(title=spec["title"], task=spec["task"], cron=spec["cron"], when=spec.get("when", ""))
        self.items[r.id] = r
        self.save()
        self._schedule(r)
        return r

    async def action(self, rid: str, action: str) -> bool:
        """Apply pause / resume / delete / run to a routine.

        Calls: save, _schedule, run, apscheduler remove_job. Needs: an action from home_api.py.
        """
        r = self.items.get(rid)
        if r is None:
            return False
        if action == "pause":
            r.paused = True
        elif action == "resume":
            r.paused, r.failures = False, 0
        elif action == "delete":
            if self.scheduler and self.scheduler.get_job(rid):
                self.scheduler.remove_job(rid)
            del self.items[rid]
            self.save()
            return True
        elif action == "run":
            await self.run(rid)
            return True
        else:
            return False
        self.save()
        self._schedule(r)
        return True

    async def run(self, rid: str) -> None:
        """Run a routine's task as an agent job; count failures and pause after three.

        Calls: AgentManager.run_job_and_wait, Brain.speak, _schedule, save.
        Needs: agents enabled (the AgentManager exists).
        """
        r = self.items.get(rid)
        if r is None:
            return
        r.last_run = datetime.now().isoformat(timespec="seconds")
        job = await self.m.run_job_and_wait(r.task, title=r.title, source=f"routine {r.title}")
        ok = job.state == "done"
        r.last_status = job.state if ok else f"{job.state}: {(job.result or '')[:120]}"
        if ok:
            r.failures = 0
        elif not any(h in (job.result or "").lower() for h in OFFLINE_HINTS):
            r.failures += 1
            if r.failures >= MAX_FAILURES:
                r.paused = True
                self._schedule(r)
                await self.m.b.speak(f"I paused the routine {r.title} after three failures.")
        self.save()

    # -------------------------------------------------------- from speech
    async def parse_request(self, text: str) -> dict[str, str]:
        """Turn a spoken routine request into a spec, with one repair round.

        Calls: the agent engine's complete (with ROUTINE_SCHEMA), parse_routine_json.
        Needs: a loaded agent engine (runtime.ModelManager via the AgentManager).
        """
        eng = self.m.b.models.engine("agent")
        now = datetime.now().strftime("%A %Y-%m-%d %H:%M")
        msgs = [ChatMessage("system", ROUTINE_PROMPT + f" Now is {now}."), ChatMessage("user", text)]
        params = GenParams(temperature=0.2, top_p=0.8, top_k=20, max_tokens=200)
        raw = await eng.complete(msgs, params, json_schema=ROUTINE_SCHEMA)
        try:
            return parse_routine_json(raw)
        except ValueError as exc:
            msgs += [ChatMessage("assistant", raw), ChatMessage("user", f"That was invalid ({exc}). Reply with the corrected JSON only.")]
            return parse_routine_json(await eng.complete(msgs, params, json_schema=ROUTINE_SCHEMA))
