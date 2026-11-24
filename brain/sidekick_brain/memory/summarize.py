"""Daily summaries (BUILD.md 16.3): summarize a day's turn records into daily/<date>.md.

Runs in the background when the first turn of a new day arrives or after 30
minutes idle, never during an active turn.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import date
from typing import TYPE_CHECKING

from ..llm.engine import ChatMessage, GenParams

if TYPE_CHECKING:
    from ..server import Brain

log = logging.getLogger(__name__)

IDLE_S = 30 * 60
PROMPT = (
    "Summarize what this person did and talked about with their assistant on {day}, in at most "
    "120 words of plain prose. Mention apps, projects and open questions. No lists, no markdown, "
    "and never use em dashes."
)


def turns_digest(turns: list[dict], max_chars: int = 9000) -> str:
    lines = []
    for t in turns:
        ts = (t.get("ts") or "")[11:16]
        user = (t.get("user") or "").strip()
        reply = (t.get("spoken") or "").strip()
        seen = (t.get("seen") or "").strip()
        lines.append(f"{ts} [{t.get('app', '')}] user: {user} | reply: {reply[:200]} | screen: {seen}")
    text = "\n".join(lines)
    return text[-max_chars:]


class DailySummarizer:
    def __init__(self, brain: "Brain") -> None:
        self.b = brain
        self._day = date.today()
        self._running = False

    def _busy(self) -> bool:
        o = self.b.turns
        return (o.turn is not None and not o.turn.finished) or o.replying is not None

    async def summarize_day(self, day: date) -> str | None:
        turns = self.b.memory.turns_for_day(day)
        if not turns:
            return None
        eng = self.b.models.engine("summary")
        if eng is None:
            return None
        msgs = [
            ChatMessage("system", PROMPT.format(day=day.strftime("%A %B %d"))),
            ChatMessage("user", turns_digest(turns)),
        ]
        params = GenParams.from_sampling(self.b.models.sampling("summary"), max_tokens=220)
        out = await eng.complete(msgs, params)
        text = out.strip().replace("—", ", ")
        words = text.split()
        if len(words) > 120:
            text = " ".join(words[:120])
        self.b.memory.write_daily(day, text)
        log.info("daily summary written for %s", day)
        return text

    async def maybe_run(self, force: bool = False) -> None:
        if self._running or self._busy() or not self.b.models.ready.is_set():
            return
        idle = time.monotonic() - self.b.turns.last_activity
        new_day = date.today() != self._day
        if not (force or new_day or idle >= IDLE_S):
            return
        self._running = True
        try:
            for d in self.b.memory.days_needing_summary():
                if self._busy():
                    break
                try:
                    await self.summarize_day(d)
                except Exception:  # noqa: BLE001
                    log.exception("daily summary failed for %s", d)
            self._day = date.today()
        finally:
            self._running = False

    async def run_forever(self) -> None:
        while True:
            await asyncio.sleep(120)
            try:
                await self.maybe_run()
            except Exception:  # noqa: BLE001
                log.exception("summarizer loop")
