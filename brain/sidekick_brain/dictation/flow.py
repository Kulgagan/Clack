"""Dictation turns: STT -> vocab -> cleanup -> guards -> insert (BUILD.md 15.2)."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING

from .. import protocol as P
from .cleanup import clean_text
from .guards import choose, words

if TYPE_CHECKING:
    from ..server import Brain
    from ..turn import Turn

log = logging.getLogger(__name__)


class DictationFlow:
    def __init__(self, brain: "Brain") -> None:
        self.b = brain
        self.recent: dict[str, dict] = {}

    async def begin(self, t: "Turn") -> None:
        fe = t.begin.focused_element
        if fe.is_secure:
            await self.b.send(P.ErrorMsg(code="secure_field", message="Not in password fields", turn_id=t.id))
            t.finished = True
            return
        stt = self.b.models.stt
        if stt is None:
            await self.b.send(P.ErrorMsg(code="models_loading", message="Speech model is still loading.", turn_id=t.id))
            t.finished = True
            return
        async def partial(text: str) -> None:
            if not t.finished:
                await self.b.send(P.SttPartial(turn_id=t.id, text=text))

        t.stt = stt.start_session(on_partial=partial, partial_interval_s=0.8)
        await self.b.send(P.Status(state="listening"))

    async def audio(self, t: "Turn", data: bytes) -> None:
        if t.stt is None or t.finished:
            return
        await t.stt.feed(data)

    async def end(self, t: "Turn", reason: str) -> None:
        if t.stt is None or t.finished:
            return
        if reason == "cancelled":
            t.stt.cancel()
            await t.stt.aclose()
            t.finished = True
            await self.b.send(P.Status(state="idle"))
            return
        t0 = time.monotonic()
        res = await t.stt.finalize()
        t.mark("t_stt_final")
        t.finished = True
        if self.b.settings.get("debug.save_captures", False):
            await asyncio.to_thread(self.b.save_debug_audio, t.id, t.stt.full_audio())
        if res.empty or not res.text.strip():
            await self.b.send(P.Status(state="idle"))
            await self.b.send(P.SttFinal(turn_id=t.id, text=""))
            return
        raw = self.b.dictionary.apply(res.text.strip())
        await self.b.send(P.SttFinal(turn_id=t.id, text=raw))
        cleaned = None
        reason_used = "disabled"
        if self.b.settings.get("dictation.cleanup", True) and len(words(raw)) >= 4:
            eng = self.b.models.engine("cleanup")
            if eng is not None:
                t1 = time.monotonic()
                cleaned = await clean_text(
                    eng, raw, vocab=self.b.dictionary.prompt_words(100),
                    app_name=t.begin.frontmost_app.name or "a text field",
                    sampling=self.b.models.sampling("cleanup"),
                )
                t.metrics["cleanup_ms"] = round((time.monotonic() - t1) * 1000, 1)
        text, used, reason_used = choose(raw, cleaned)
        t.mark("t_insert_sent")
        await self.b.send(P.InsertText(turn_id=t.id, text=text, purpose="dictation"))
        await self.b.send(P.Status(state="idle"))
        self.recent[t.id] = {"raw": raw, "cleaned": cleaned, "text": text, "used_cleanup": used, "reason": reason_used}
        while len(self.recent) > 20:
            self.recent.pop(next(iter(self.recent)))
        self.b.memory.log_metrics({
            "turn_id": t.id, "mode": "dictate", "profile": self.b.models.profile, **t.metrics,
            "finalize_to_insert_ms": round((time.monotonic() - t0) * 1000, 1), "used_cleanup": used,
            "guard": reason_used, "words": len(words(text)),
        })

    async def inserted(self, m: P.DictationInserted) -> None:
        rec = self.recent.get(m.turn_id)
        if rec is not None:
            rec["method"] = m.method

    async def edit_observed(self, m: P.DictationEditObserved) -> None:
        pairs = await asyncio.to_thread(self.b.dictionary.learn, m.inserted, m.now)
        if pairs:
            log.info("learned vocabulary: %s", pairs)
