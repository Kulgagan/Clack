"""Routines (BUILD.md 17.5): recurring agent tasks on a cron schedule.

"Every Tuesday and Thursday at 5, summarize my reminders" is turned into
{cron, task, title, when} by a JSON-constrained complete() call, confirmed by
voice, stored in routines.json and scheduled with APScheduler while the app
runs. A missed run catches up once after wake (coalesce + grace time). A
routine pauses after 3 consecutive failures; offline failures do not count.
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
    "required": ["cron", "task", "title", "when"],
    "properties": {
        "cron": {"type": "string", "description": "5-field crontab: minute hour day month weekday"},
        "task": {"type": "string"},
        "title": {"type": "string"},
        "when": {"type": "string", "description": "the schedule in plain words"},
    },
}
ROUTINE_PROMPT = (
    "Turn the user's request into a recurring task. Reply with JSON only: "
    '{"cron": "<minute hour day month weekday>", "task": "<what to do each time, as an instruction>", '
    '"title": "<2 to 5 words>", "when": "<the schedule in plain words>"}. '
    "Weekdays in cron: 0 or 7 Sunday, 1 Monday through 6 Saturday. If no time is given use 9:00. "
    "Times like 'at 5' with no am or pm mean 17:00 for evening tasks and 5:00 only if they say morning. "
    "Never use em dashes."
)
ROUTINE_WORDS = re.compile(r"\b(every|each|daily|weekly|weekdays?|monthly|hourly|every morning|every evening)\b", re.IGNORECASE)
OFFLINE_HINTS = ("network", "offline", "connection", "unreachable", "timed out", "name resolution")
MAX_FAILURES = 3


def looks_like_routine(text: str) -> bool:
    return bool(ROUTINE_WORDS.search(text))


def validate_cron(expr: str) -> str:
    from apscheduler.triggers.cron import CronTrigger

    expr = " ".join(expr.split())
    if len(expr.split()) != 5:
        raise ValueError(f"cron needs 5 fields: {expr!r}")
    CronTrigger.from_crontab(expr)
    return expr


def parse_routine_json(text: str) -> dict[str, str]:
    data = repair_json(text, return_objects=True)
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    out = {k: str(data.get(k, "")).strip() for k in ("cron", "task", "title", "when")}
    out["cron"] = validate_cron(out["cron"])
    if not out["task"]:
        raise ValueError("empty task")
    out["title"] = out["title"] or out["task"][:40]
    out["when"] = (out["when"] or out["cron"]).replace("—", ", ")
    return out


@dataclass
class Routine:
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
    def __init__(self, manager: "AgentManager", path: Path) -> None:
        self.m = manager
        self.path = path
        self.items: dict[str, Routine] = {}
        self.scheduler = None
        self.load()

    # ------------------------------------------------------------ storage
    def load(self) -> None:
        if self.path.exists():
            try:
                for r in json.loads(self.path.read_text()):
                    self.items[r["id"]] = Routine(**r)
            except (json.JSONDecodeError, TypeError, KeyError):
                log.exception("bad routines.json")

    def save(self) -> None:
        self.path.write_text(json.dumps([asdict(r) for r in self.items.values()], indent=1))

    # ---------------------------------------------------------- scheduling
    def start(self) -> None:
        from apscheduler.schedulers.asyncio import AsyncIOScheduler

        self.scheduler = AsyncIOScheduler(job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 12 * 3600})
        self.scheduler.start()
        for r in self.items.values():
            self._schedule(r)

    def _schedule(self, r: Routine) -> None:
        if self.scheduler is None:
            return
        from apscheduler.triggers.cron import CronTrigger

        if self.scheduler.get_job(r.id):
            self.scheduler.remove_job(r.id)
        if not r.paused:
            self.scheduler.add_job(self.run, CronTrigger.from_crontab(r.cron), args=[r.id], id=r.id, replace_existing=True)

    def next_run(self, rid: str) -> str | None:
        if self.scheduler is None:
            return None
        j = self.scheduler.get_job(rid)
        return j.next_run_time.isoformat(timespec="minutes") if j and j.next_run_time else None

    def list(self) -> list[dict[str, Any]]:
        return [{**asdict(r), "next_run": self.next_run(r.id)} for r in self.items.values()]

    def add(self, spec: dict[str, str]) -> Routine:
        r = Routine(title=spec["title"], task=spec["task"], cron=spec["cron"], when=spec.get("when", ""))
        self.items[r.id] = r
        self.save()
        self._schedule(r)
        return r

    async def action(self, rid: str, action: str) -> bool:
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
