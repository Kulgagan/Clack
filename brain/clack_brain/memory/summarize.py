"""Daily summaries (BUILD.md 16.3): summarize a day's turn records into daily/<date>.md.

Runs in the background when the first turn of a new day arrives or after 30
minutes idle, never during an active turn.

Calls: llm.engine.ChatMessage / GenParams, the summary engine's complete,
    MemoryStore (turns_for_day, days_needing_summary, write_daily).
Needs: server.Brain (models, memory, and turns: the TurnOrchestrator's current
    turn, reply and last_activity).
Used by: server.Brain (creates it and runs run_forever as a background task).
    The last two summaries are read back into L1 by memory/store.py and prompt/builder.py.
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
    """One line per turn (time, app, user, reply, screen), keeping the last max_chars.

    Calls: nothing. Needs: turn records as written by memory/store.py.
    """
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
    """Background job that writes missing daily summaries.

    Calls: MemoryStore, the summary engine. Needs: server.Brain.
    """

    def __init__(self, brain: "Brain") -> None:
        """Remember today's date. Calls: nothing. Needs: the Brain."""
        self.b = brain
        self._day = date.today()
        self._running = False

    def _busy(self) -> bool:
        """True while a talk turn or reply is in progress (summaries must wait).

        Calls: nothing. Needs: Brain.turns (turn.TurnOrchestrator).
        """
        o = self.b.turns
        return (o.turn is not None and not o.turn.finished) or o.replying is not None

    async def summarize_day(self, day: date) -> str | None:
        """Summarize one day in at most 120 words and write daily/<date>.md.

        Calls: MemoryStore.turns_for_day / write_daily, turns_digest,
            GenParams.from_sampling, engine.complete on the summary role.
        Needs: a loaded summary engine (the 9B on Balanced).
        """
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
        """Summarize every past day lacking a summary if it is a new day or 30 min idle.

        Calls: _busy, MemoryStore.days_needing_summary, summarize_day.
        Needs: models ready (ModelManager.ready) and TurnOrchestrator.last_activity.
        """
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
        """Check every 2 minutes whether a summary run is due.

        Calls: maybe_run. Needs: nothing else.
        """
        while True:
            await asyncio.sleep(120)
            try:
                await self.maybe_run()
            except Exception:  # noqa: BLE001
                log.exception("summarizer loop")
