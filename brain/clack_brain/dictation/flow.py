"""Dictation turns: STT -> vocab -> cleanup -> guards -> insert (BUILD.md 15.2).

Handles a Fn+Control dictation turn from start to finish: refuses password
fields, streams live partials to the shell's bubble, transcribes on release,
applies the learned dictionary, cleans up with the 2B, runs the guards and sends
`insert.text`. Also learns vocabulary from the user's later corrections.

Calls: Parakeet session (start_session / feed / finalize), dictation.cleanup.clean_text,
    dictation.guards.choose / words, Dictionary.apply / prompt_words / learn,
    MemoryStore.log_metrics, Brain.send with protocol messages.
Needs: server.Brain (models, settings, dictionary, memory, send) and the Turn
    created by turn.TurnOrchestrator (focused element, frontmost app, metrics).
Used by: server.Brain (routes dictate-mode turns, dictation.inserted and
    dictation.edit_observed messages here).
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING

from .. import protocol as P
from ..llm.engine import ChatMessage
from .cleanup import clean_text, cleanup_system_prompt
from .guards import choose, words

if TYPE_CHECKING:
    from ..server import Brain
    from ..turn import Turn

log = logging.getLogger(__name__)


class DictationFlow:
    """State for dictation turns plus the last 20 results (for insert reports).

    Calls: see the module docstring. Needs: server.Brain.
    """

    def __init__(self, brain: "Brain") -> None:
        """Keep a reference to the Brain. Calls: nothing. Needs: the Brain."""
        self.b = brain
        self.recent: dict[str, dict] = {}
        self._warming: set[asyncio.Task] = set()  # cleanup prompt warm-ups in flight

    async def begin(self, t: "Turn") -> None:
        """Start recording: refuse secure fields, open an STT session with live partials.

        Calls: Brain.send (ErrorMsg, SttPartial, Status), ParakeetSTT.start_session.
        Needs: turn.begin.focused_element (from the shell's FocusedElement.swift) and a
            loaded STT model (runtime.ModelManager).
        """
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
            """Forward a background partial transcript to the shell's live bubble.

            Calls: Brain.send(SttPartial). Needs: the open turn.
            """
            if not t.finished:
                await self.b.send(P.SttPartial(turn_id=t.id, text=text))

        t.stt = stt.start_session(on_partial=partial, partial_interval_s=0.8)
        await self.b.send(P.Status(state="listening"))
        # Warm the cleanup prompt for this app while the user talks, so cleanup only reads the transcript.
        eng = self.b.models.engine("cleanup")
        if self.b.settings.get("dictation.cleanup", True) and hasattr(eng, "prewarm"):
            system = cleanup_system_prompt(self.b.dictionary.prompt_words(100),
                                           t.begin.frontmost_app.name or "a text field")
            task = asyncio.create_task(eng.prewarm(ChatMessage("system", system)))
            self._warming.add(task)
            task.add_done_callback(self._warming.discard)

    async def audio(self, t: "Turn", data: bytes) -> None:
        """Feed a PCM16 audio frame from the shell into the STT session.

        Calls: STT session feed. Needs: binary frames routed by server.py.
        """
        if t.stt is None or t.finished:
            return
        await t.stt.feed(data)

    async def end(self, t: "Turn", reason: str) -> None:
        """Finish the turn: cancel, or show the busy state and transcribe, clean up and insert.

        Calls: STT cancel, Brain.send(Status), _finish.
        Needs: the cleanup engine and sampling (runtime.ModelManager), the
            dictation.cleanup setting, and the frontmost app name from turn.begin.
        """
        if t.stt is None or t.finished:
            return
        if reason == "cancelled":
            t.stt.cancel()
            await t.stt.aclose()
            t.finished = True
            await self.b.send(P.Status(state="idle"))
            return
        # Transcribing and cleaning up: the cursor shows its busy spinner until the text goes in.
        await self.b.send(P.Status(state="thinking"))
        try:
            await self._finish(t)
        except Exception:
            await self.b.send(P.Status(state="idle"))  # never leave the spinner running
            raise

    async def _finish(self, t: "Turn") -> None:
        """Transcribe, apply vocab, clean up, guard, insert, log metrics (the body of end).

        Calls: STT finalize, Brain.save_debug_audio (if debug.save_captures),
            Dictionary.apply / prompt_words, clean_text, guards.choose,
            Brain.send (SttFinal, InsertText, Status), MemoryStore.log_metrics.
        Needs: an open turn with an STT session that was not cancelled.
        """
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
        """Record how the shell inserted the text (AX or paste).

        Calls: nothing. Needs: dictation.inserted from the shell's TextInserter.swift.
        """
        rec = self.recent.get(m.turn_id)
        if rec is not None:
            rec["method"] = m.method


    async def edit_observed(self, m: P.DictationEditObserved) -> None:
        """Learn vocabulary from a correction the user made to inserted text.

        Calls: Dictionary.learn (on a thread). Needs: dictation.edit_observed from the
            shell's EditWatcher.swift (inserted text vs. the field's text now).
        """
        pairs = await asyncio.to_thread(self.b.dictionary.learn, m.inserted, m.now)
        if pairs:
            log.info("learned vocabulary: %s", pairs)
