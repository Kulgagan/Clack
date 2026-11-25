"""TurnOrchestrator: STT -> context builder -> Engine -> tag parser -> TTS (BUILD.md 7, 9).

Runs every talk / typed / 3D-part-click turn:
  1. chord down (turn.begin): start STT, roll the conversation back to the L2 mark;
  2. screenshot arrives: downscale it and prefill it (L3) while the user is talking;
  3. chord up (turn.end): finalize STT, add the screen line / strokes / 3D line /
     transcript and generate;
  4. stream the reply through the tag parser and sentence chunker into speech,
     ground + snap visual tags and send overlays tied to sentence indexes;
  5. finish: commit the turn to L2 in idle time, apply memory tags, log the turn
     record and metrics, hand [AGENT] tasks to the agents.
Dictation turns are delegated to dictation/flow.py.

Calls: the talk engine (MLXEngine / OpenAICompatEngine: open_conversation, extend,
    mark, rollback, generate, cancel, fork, complete), prompt.builder, parse.tags,
    tts.chunker.SentenceChunker, tts.player.SpeechPipeline, vision.coords /
    vision.images / vision.snap / vision.ground, dictation.guards (drafts),
    protocol messages, and Brain subsystems: models, memory, scenes, dictation,
    agents, settings, send.
Needs: server.Brain and the shell's turn.* messages (shell/Clack/App/TurnController.swift).
Used by: server.Brain (brain.turns; routes turn messages and audio here),
    memory/summarize.py and agents/loop.py (check for an active turn / last_activity),
    home_api.py (new_chat, ensure_conversation).
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from . import protocol as P
from .llm.engine import ConvHandle, Fragment, GenParams, ImagePart, MarkId, TextPart
from .parse.tags import VISUAL_TAGS, Tag, TagParser, Text, TypeBlock, parse_tag, sanitize_for_speech, strip_tags
from .prompt import builder
from .tts.chunker import SentenceChunker
from .tts.player import SpeechPipeline
from .vision import coords as C
from .vision.images import centered_crop, crop_image, decode_jpeg_b64, make_model_image
from .vision.snap import Element, snap_box, snap_point

if TYPE_CHECKING:
    from .server import Brain

log = logging.getLogger(__name__)

MAX_VISUAL_TAGS = 4
PART_CLICK_SCREENSHOT_MAX_AGE_S = 10.0
NEW_CHAT_PHRASES = {"new chat", "start over", "new conversation", "reset conversation"}


def now_ms() -> float:
    """Monotonic clock in milliseconds (turn metrics). Calls: nothing. Needs: nothing."""
    return time.monotonic() * 1000


@dataclass
class Turn:
    """Everything about one turn: inputs from the shell, screenshot, transcript, tasks, results, metrics.

    Calls: nothing. Needs: the turn.begin message.
    """

    id: str
    mode: str
    begin: P.TurnBegin
    t0: float = field(default_factory=now_ms)
    stt: Any = None
    full_image: Any = None  # PIL, native pixels (F); dropped when the turn ends
    model_image: ImagePart | None = None
    geom: C.TurnGeometry | None = None
    ax: list[Element] = field(default_factory=list)
    ax_raw: list[dict] = field(default_factory=list)
    strokes: list[P.TurnStroke] = field(default_factory=list)
    text: str = ""
    transcript: str = ""
    l3: list = field(default_factory=list)
    prep_task: asyncio.Task | None = None
    shot_task: asyncio.Task | None = None
    gen_task: asyncio.Task | None = None
    ax_event: asyncio.Event = field(default_factory=asyncio.Event)
    speech: SpeechPipeline | None = None
    cancelled: bool = False
    interrupted: bool = False
    finished: bool = False
    metrics: dict[str, Any] = field(default_factory=dict)
    scene_click: tuple[str, str] | None = None  # (scene_id, part_id)
    seen: str = ""
    tags_log: list[dict] = field(default_factory=list)
    card_ids: list[str] = field(default_factory=list)
    scene_id: str | None = None
    full_text: str = ""
    last_point: tuple[float, float] | None = None
    memory_ops: list[tuple[str, str, str]] = field(default_factory=list)
    agent_tasks: list[str] = field(default_factory=list)
    l3_mark: MarkId | None = None  # right after the screenshot; grounding forks from here
    reply_complete: bool = False  # generation ended and speech finished
    screen_text: str = ""  # "[screen] App: ... | Image 1 is WxH | HH:MM", sent after the image

    def mark(self, key: str) -> None:
        """Record a timing metric (ms since chord down) once. Calls: now_ms. Needs: nothing."""
        self.metrics.setdefault(key, round(now_ms() - self.t0, 1))

    @property
    def display_id(self) -> int:
        """Display the turn's screenshot came from. Calls: nothing. Needs: nothing."""
        return self.begin.display.id


class TurnOrchestrator:
    """Owns the talk conversation (L1/L2 marks, history) and runs each turn.

    Calls: see the module docstring. Needs: server.Brain.
    """

    def __init__(self, brain: "Brain") -> None:
        """Start with no conversation; it opens once models are loaded. Calls: nothing. Needs: the Brain."""
        self.b = brain
        self.turn: Turn | None = None
        self.replying: Turn | None = None  # turn currently generating or speaking
        self.conv: ConvHandle | None = None
        self.conv_id = ""
        self.conv_engine = None
        self.conv_image_size: tuple[int, int] | None = None
        self.l1_mark: MarkId | None = None
        self.l2_mark: MarkId | None = None
        self.history: list[builder.HistoryTurn] = []
        self.last_activity = time.monotonic()
        self._conv_lock = asyncio.Lock()
        self._history_task: asyncio.Task | None = None
        self.last_screenshot: tuple[float, ImagePart, C.TurnGeometry, str, str] | None = None
        self.on_turn_done: list[Callable[[Turn], Awaitable[None]]] = []

    # ------------------------------------------------------------ helpers
    async def send(self, msg: P.Msg) -> None:
        """Send a message to the shell. Calls: Brain.send. Needs: nothing."""
        await self.b.send(msg)

    async def status(self, state: str, detail: str | None = None) -> None:
        """Send a status message. Calls: send(Status). Needs: nothing."""
        await self.send(P.Status(state=state, detail=detail))

    @property
    def mm(self):
        """The ModelManager (runtime.py). Calls: nothing. Needs: nothing."""
        return self.b.models

    def settings(self, key: str, default: Any = None) -> Any:
        """Read a setting. Calls: Settings.get. Needs: nothing."""
        return self.b.settings.get(key, default)

    def coord_format(self) -> str:
        """The talk model's coordinate format (norm1000 for the 9B). Calls: ModelManager.spec. Needs: models.toml."""
        return self.mm.spec("talk").resolved_coord_format

    # ------------------------------------------------------- conversation
    async def ensure_conversation(self, display_image_size: tuple[int, int] | None = None, force_new: bool = False) -> None:
        """Open a new conversation if none exists, it went idle, the engine changed, or forced.

        Calls: ModelManager.engine("talk"), _open_conversation.
        Needs: conversation.idle_reset_min setting.
        """
        async with self._conv_lock:
            eng = self.mm.engine("talk")
            idle_min = float(self.settings("conversation.idle_reset_min", 10))
            stale = time.monotonic() - self.last_activity > idle_min * 60
            fmt = self.coord_format()
            size_changed = fmt == "image_px" and display_image_size and display_image_size != self.conv_image_size
            if self.conv is None or force_new or stale or eng is not self.conv_engine or size_changed:
                await self._open_conversation(eng, display_image_size)

    async def _open_conversation(self, eng, image_size: tuple[int, int] | None) -> None:
        """Build L1 from memory and settings, open and prefill it, set the L1/L2 marks.

        Calls: prompt.builder.build_l1, MemoryStore.read / recent_daily,
            engine.open_conversation / mark.
        Needs: the talk engine; agents.enabled and pointing.ax_in_prompt settings.
        """
        if self._history_task and not self._history_task.done():
            self._history_task.cancel()
        mem = self.b.memory
        l1 = builder.build_l1(
            coord_format=self.coord_format(),
            image_size=image_size if self.coord_format() == "image_px" else None,
            profile_md=mem.read("profile"),
            volatile_md=mem.read("volatile"),
            daily=mem.recent_daily(2),
            agents_enabled=bool(self.settings("agents.enabled", False)),
            ax_in_prompt=bool(self.settings("pointing.ax_in_prompt", False)),
        )
        self.conv = await eng.open_conversation([l1])
        self.conv_engine = eng
        self.conv_image_size = image_size
        self.l1_mark = await eng.mark(self.conv)
        self.l2_mark = self.l1_mark
        self.history = []
        self.conv_id = datetime.now().strftime("%H%M%S-") + uuid.uuid4().hex[:6]
        self.last_activity = time.monotonic()
        log.info("new conversation %s", self.conv_id)

    async def new_chat(self) -> None:
        """Start a fresh conversation now ("new chat", Home button, settings that change L1).

        Calls: _open_conversation. Needs: a loaded talk engine.
        """
        eng = self.mm.engine("talk")
        if eng is not None:
            async with self._conv_lock:
                await self._open_conversation(eng, self.conv_image_size)

    async def _commit_history(self, ht: builder.HistoryTurn) -> None:
        """Append the finished turn as text to L2 and move the L2 mark (idle-time prefill).

        Calls: builder.trim_history, engine.rollback / extend / mark.
        Needs: conversation.history_turns setting.
        """
        async with self._conv_lock:
            eng, conv = self.conv_engine, self.conv
            if conv is None:
                return
            before = len(self.history)
            self.history.append(ht)
            self.history = builder.trim_history(self.history, int(self.settings("conversation.history_turns", 20)))
            if len(self.history) <= before:  # oldest turns dropped: rebuild L2 from L1
                await eng.rollback(conv, self.l1_mark)
                msgs = [m for h in self.history for m in h.messages()]
            else:
                await eng.rollback(conv, self.l2_mark)
                msgs = ht.messages()
            await eng.extend(conv, Fragment(messages=msgs))
            self.l2_mark = await eng.mark(conv)

    async def _prepare_for_turn(self, t: Turn) -> None:
        """Wait for the previous history commit, ensure a conversation, roll back to L2.

        Calls: vision.images.model_image_size, ensure_conversation, engine.rollback.
        Needs: the display size and scale from turn.begin.
        """
        if self._history_task and not self._history_task.done():
            try:
                await self._history_task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                log.exception("history commit failed")
        d = t.begin.display
        spec = self.mm.spec("talk")
        from .vision.images import model_image_size

        img_size = model_image_size(int(d.size_pt[0] * d.scale), int(d.size_pt[1] * d.scale), spec.max_image_side, spec.image_multiple)
        await self.ensure_conversation(img_size)
        async with self._conv_lock:
            await self.conv_engine.rollback(self.conv, self.l2_mark)

    # ------------------------------------------------------------- events
    async def on_turn_begin(self, m: P.TurnBegin) -> None:
        """turn.begin: interrupt any reply, start STT with partials, prepare the conversation.

        Calls: interrupt, _abandon, DictationFlow.begin (dictate mode),
            ParakeetSTT.start_session, status, _prepare_for_turn (background).
        Needs: the turn.begin message from the shell.
        """
        await self.interrupt("new_turn", quiet=True)
        if self.turn and not self.turn.finished:
            await self._abandon(self.turn)
        t = Turn(id=m.turn_id, mode=m.mode, begin=m)
        self.turn = t
        self.last_activity = time.monotonic()
        if m.mode == "dictate":
            await self.b.dictation.begin(t)
            return
        if not self.mm.ready.is_set():
            await self.send(P.ErrorMsg(code="models_loading", message="Models are still loading.", turn_id=t.id))
        if m.mode == "talk":
            if self.mm.stt:
                async def partial(text: str, t=t) -> None:
                    """Forward a partial transcript while this turn is current. Calls: send(SttPartial)."""
                    if self.turn is t and not t.finished:
                        await self.send(P.SttPartial(turn_id=t.id, text=text))

                t.stt = self.mm.stt.start_session(on_partial=partial, partial_interval_s=2.0)
            await self.status("listening")
        t.prep_task = asyncio.create_task(self._prepare_for_turn(t))

    async def on_audio(self, data: bytes) -> None:
        """A binary audio frame: feed it to dictation or the talk STT session.

        Calls: DictationFlow.audio or STT session feed. Needs: frames routed by server.py.
        """
        t = self.turn
        if t is None or t.finished:
            return
        if t.mode == "dictate":
            await self.b.dictation.audio(t, data)
            return
        if t.stt is None:
            return
        await t.stt.feed(data)

    async def on_screenshot(self, m: P.TurnScreenshot) -> None:
        """turn.screenshot: ingest it in the background. Calls: _ingest_screenshot. Needs: the open turn."""
        t = self._turn(m.turn_id)
        if t is None:
            return
        t.shot_task = asyncio.create_task(self._ingest_screenshot(t, m))

    async def _ingest_screenshot(self, t: Turn, m: P.TurnScreenshot) -> None:
        """Decode and downscale the screenshot, then prefill it as the start of L3 and mark it.

        Calls: vision.images.decode_jpeg_b64 / make_model_image, ImagePart.from_pil,
            vision.coords.TurnGeometry, Brain.save_debug_capture (debug only),
            prompt.builder.screen_line, engine.extend / mark(keep=True).
        Needs: the talk model spec (max_image_side, image_multiple) and turn.begin's display.
        """
        spec = self.mm.spec("talk")
        full = await asyncio.to_thread(decode_jpeg_b64, m.full.jpeg_b64)
        mimg = await asyncio.to_thread(make_model_image, full, spec.max_image_side, spec.image_multiple)
        t.full_image = full
        t.model_image = ImagePart.from_pil(mimg)
        d = t.begin.display
        t.geom = C.TurnGeometry(
            image=C.Size(mimg.width, mimg.height), full=C.Size(full.width, full.height),
            display=C.Size(d.size_pt[0], d.size_pt[1]), coord_format=spec.resolved_coord_format,
        )
        t.mark("t_screenshot_ready")
        if self.settings("debug.save_captures", False):
            await asyncio.to_thread(self.b.save_debug_capture, t.id, full)
        app, window = t.begin.frontmost_app.name, t.begin.window_title
        self.last_screenshot = (time.monotonic(), t.model_image, t.geom, app, window)
        await t.prep_task
        # The screenshot comes first. Phase 2 measured that any text placed before the
        # image (even the screen line) makes the model's coordinates drift; the screen
        # line and element list go after it, in the final fragment.
        parts: list = [t.model_image]
        t.l3 = parts
        t.screen_text = builder.screen_line(app, window, mimg.width, mimg.height)
        if t.cancelled:
            return
        async with self._conv_lock:
            await self.conv_engine.extend(self.conv, Fragment(open_parts=parts))
            if hasattr(self.conv_engine, "fork"):
                t.l3_mark = await self.conv_engine.mark(self.conv, keep=True)
        t.mark("t_warm_done")

    def _ax_prompt_lines(self, t: Turn) -> str:
        """The optional element list for the prompt (pointing.ax_in_prompt), in model coordinates.

        Calls: vision.coords.display_point_to_model / format_model_number, builder.ax_lines.
        Needs: the turn's AX elements and geometry.
        """
        if not t.ax or t.geom is None:
            return ""
        rows = []
        for e in t.ax:
            if e.role not in ("AXButton", "AXMenuItem", "AXCheckBox", "AXRadioButton", "AXPopUpButton", "AXTab",
                              "AXLink", "AXTextField", "AXMenuBarItem", "AXComboBox", "AXSearchField"):
                continue
            label = e.title or e.description or e.value
            if not label:
                continue
            cx, cy = e.center
            xm, ym = C.display_point_to_model(cx, cy, t.geom)
            f = lambda v: C.format_model_number(v, t.geom.coord_format)  # noqa: E731
            rows.append({"id": e.id, "role_short": e.role.removeprefix("AX").lower(), "title": label, "x": f(xm), "y": f(ym)})
        return builder.ax_lines(rows)

    async def on_ax_snapshot(self, m: P.TurnAXSnapshot) -> None:
        """turn.ax_snapshot: store the elements for snapping. Calls: Element.from_dict. Needs: the open turn."""
        t = self._turn(m.turn_id)
        if t is None:
            return
        t.ax_raw = [e.model_dump() for e in m.elements]
        t.ax = [Element.from_dict(d) for d in t.ax_raw]
        t.ax_event.set()

    async def on_stroke(self, m: P.TurnStroke) -> None:
        """turn.stroke: remember the user's point/circle. Calls: nothing. Needs: the open turn."""
        t = self._turn(m.turn_id)
        if t is not None:
            t.strokes.append(m)

    async def on_text(self, m: P.TurnText) -> None:
        """turn.text: the typed question. Calls: nothing. Needs: the open turn."""
        t = self._turn(m.turn_id)
        if t is not None:
            t.text = m.text

    async def on_turn_end(self, m: P.TurnEnd) -> None:
        """turn.end: finish dictation, abandon on cancel, or start the reply.

        Calls: DictationFlow.end, _abandon, _run_reply (background). Needs: the open turn.
        """
        t = self._turn(m.turn_id)
        if t is None:
            return
        t.mark("t_chord_up")
        if t.mode == "dictate":
            await self.b.dictation.end(t, m.reason)
            return
        if m.reason == "cancelled":
            await self._abandon(t)
            return
        t.gen_task = asyncio.create_task(self._run_reply(t))

    async def on_part_clicked(self, m: P.PartClicked) -> None:
        """ui.part_clicked: answer "what is this part?" for a 3D part. Calls: _run_reply. Needs: the open turn."""
        t = self._turn(m.turn_id)
        if t is None:
            return
        t.scene_click = (m.scene_id, m.part_id)
        t.gen_task = asyncio.create_task(self._run_reply(t))

    def _turn(self, turn_id: str) -> Turn | None:
        """The current turn if it matches the id and is still open. Calls: nothing. Needs: nothing."""
        t = self.turn
        return t if t is not None and t.id == turn_id and not t.finished else None

    # ------------------------------------------------------ cancellation
    async def interrupt(self, reason: str = "escape", quiet: bool = False) -> None:
        """Stop the current reply now: speech, generation, overlays; wait up to 3 s for it to wind down.

        Calls: SpeechPipeline.cancel, AudioPlayer.clear, engine.cancel, send(OverlayClear), status.
        Needs: an interrupt message (Esc / new chord) or a new turn.begin.
        """
        r = self.replying
        if r is None or r.finished:
            return
        if r.reply_complete:  # already said everything; only bookkeeping is left
            if r.gen_task is not None and not r.gen_task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(r.gen_task), 3.0)
                except (asyncio.TimeoutError, Exception):  # noqa: BLE001
                    pass
            return
        r.interrupted = True
        if r.speech:
            r.speech.cancel()
        self.mm.player.clear()
        if self.conv_engine and self.conv:
            await self.conv_engine.cancel(self.conv)
        await self.send(P.OverlayClear(turn_id=r.id))
        # Let the interrupted reply wind down (it stops at the next token) so its
        # history commit is queued before the next turn prepares the conversation.
        if r.gen_task is not None and not r.gen_task.done():
            try:
                await asyncio.wait_for(asyncio.shield(r.gen_task), 3.0)
            except (asyncio.TimeoutError, Exception):  # noqa: BLE001
                pass
        if not quiet:
            await self.status("idle")

    async def _abandon(self, t: Turn) -> None:
        """Cancel quietly: no reply, nothing added to history.

        Calls: STT session cancel / aclose, status. Needs: nothing else.
        """
        t.cancelled = True
        t.finished = True
        if t.stt is not None:
            t.stt.cancel()
            if hasattr(t.stt, "aclose"):
                await t.stt.aclose()
        t.full_image = None
        if self.turn is t:
            await self.status("idle")

    # ----------------------------------------------------------- the reply
    async def _run_reply(self, t: Turn) -> None:
        """Run _reply, reporting errors to the shell and always dropping the screenshot.

        Calls: _reply, send(ErrorMsg), status. Needs: nothing else.
        """
        try:
            await self._reply(t)
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # noqa: BLE001
            log.exception("turn failed")
            await self.send(P.ErrorMsg(code="turn_failed", message=str(exc)[:200], turn_id=t.id))
            await self.status("error", "Something went wrong")
        finally:
            t.full_image = None  # screenshots live only for the turn
            if self.replying is t:  # an error mid-reply must not leave the turn "speaking" forever
                self.replying = None
                t.finished = True

    async def _transcript(self, t: Turn) -> str | None:
        """The user's words: typed text, a synthetic part-click question, or the final STT result.

        Calls: SceneManager.open_scene / part_name, STT finalize, Brain.save_debug_audio (debug).
        Needs: nothing else.
        """
        if t.mode == "type":
            return t.text.strip()
        if t.scene_click is not None:
            scene = self.b.scenes.open_scene(t.scene_click[0])
            part_name = self.b.scenes.part_name(t.scene_click[0], t.scene_click[1]) or t.scene_click[1]
            title = scene.get("title", "the model") if scene else "the model"
            return (f"[user clicked 3D part] {part_name} ({t.scene_click[1]}) in \"{title}\". "
                    "What is this part and what does it do?")
        if t.stt is None:
            return None
        res = await t.stt.finalize()
        t.mark("t_stt_final")
        if self.settings("debug.save_captures", False) and hasattr(t.stt, "full_audio"):
            await asyncio.to_thread(self.b.save_debug_audio, t.id, t.stt.full_audio())
        return "" if res.empty else res.text.strip()

    async def _reply(self, t: Turn) -> None:
        """Decide what the turn is (voice answer, agent request, new chat, empty) and build the final prompt.

        Calls: _transcript, AgentManager.pending_question / answer_by_voice / handle_request,
            new_chat, _say_line, engine.extend, _ax_prompt_lines, _stroke_parts,
            SceneManager.open_scene_line, builder.user_said, _generate.
        Needs: the prepared conversation and (usually) the ingested screenshot.
        """
        # Busy from the moment the user lets go: the cursor's spinner covers transcribing too.
        await self.status("thinking")
        user_text = await self._transcript(t)
        is_stroke = bool(t.strokes)
        agents = self.b.agents
        if agents is not None and user_text and agents.pending_question() and t.mode in ("talk", "type"):
            # Answering a permission prompt or a routine confirmation is not a talk turn.
            if await agents.answer_by_voice(user_text):
                await self.send(P.SttFinal(turn_id=t.id, text=user_text))
                await self._abandon(t)
                return
        if t.mode == "type" and user_text and user_text.lower().startswith(("agent,", "agent:", "agent ")):
            task = user_text.split(None, 1)[1] if " " in user_text else ""
            await self._abandon(t)
            if task.strip():
                await self.b._ensure_agents().handle_request(task.strip(), source="typed")
            return
        if t.mode == "talk" and (not user_text or len(user_text.split()) < 2) and not is_stroke:
            log.info("empty or too short transcript %r, cancelling quietly", user_text)
            await self._abandon(t)
            return
        if t.mode == "type" and not user_text:
            await self._abandon(t)
            return
        t.transcript = user_text or ""
        if t.mode in ("talk",):
            await self.send(P.SttFinal(turn_id=t.id, text=t.transcript))
        if t.transcript.lower().strip(" .!?") in NEW_CHAT_PHRASES:
            await self.new_chat()
            await self._say_line(t, "Okay, starting fresh.")
            return
        if t.prep_task:
            await t.prep_task
        if t.mode == "part_click" and t.model_image is None and self.last_screenshot:
            ts, img, geom, app, win = self.last_screenshot
            if time.monotonic() - ts < PART_CLICK_SCREENSHOT_MAX_AGE_S:
                t.model_image, t.geom = img, geom
                t.l3 = [img]
                t.screen_text = builder.screen_line(app, win, int(geom.image.w), int(geom.image.h))
                async with self._conv_lock:
                    await self.conv_engine.extend(self.conv, Fragment(open_parts=t.l3))
        if t.shot_task is not None:
            try:
                await t.shot_task
            except Exception:  # noqa: BLE001
                log.exception("screenshot ingest failed")
        if not t.l3:
            # no screenshot (capture failed or typed turn without one): text-only turn
            app, window = t.begin.frontmost_app.name, t.begin.window_title
            t.l3 = [TextPart(f"[screen] App: {app or 'unknown'} | Window: {window} | no screenshot available\n")]
            async with self._conv_lock:
                await self.conv_engine.extend(self.conv, Fragment(open_parts=t.l3))
        final: list = []
        if t.screen_text:
            final.append(TextPart("\n" + t.screen_text))
        if self.settings("pointing.ax_in_prompt", False):
            ax_txt = self._ax_prompt_lines(t)
            if ax_txt:
                final.append(TextPart(ax_txt))
        if t.strokes and t.full_image is not None and t.geom is not None:
            crop_parts = await asyncio.to_thread(self._stroke_parts, t)
            if crop_parts:
                async with self._conv_lock:
                    await self.conv_engine.extend(self.conv, Fragment(open_parts=crop_parts))
        scene_txt = self.b.scenes.open_scene_line()
        if scene_txt:
            final.append(TextPart(scene_txt))
        final.append(TextPart(builder.user_said(t.transcript)))
        await self._generate(t, final)

    def _stroke_parts(self, t: Turn) -> list:
        """Text + zoomed crop (image 2) describing the user's last point or circle.

        Calls: vision.coords display_to_full / display_point_to_model,
            vision.images.crop_image, builder.stroke_text, ImagePart.from_pil.
        Needs: the full screenshot, geometry and the stroke from the shell.
        """
        s = t.strokes[-1]
        g = t.geom
        full = t.full_image
        bbox_d = tuple(s.bbox)
        x1f, y1f = C.display_to_full(bbox_d[0], bbox_d[1], g.full, g.display)
        x2f, y2f = C.display_to_full(bbox_d[2], bbox_d[3], g.full, g.display)
        outline = [C.display_to_full(p[0], p[1], g.full, g.display) for p in s.points]
        if s.kind == "point":
            cx, cy = (x1f + x2f) / 2, (y1f + y2f) / 2
            side_f = 384 * g.full.w / max(1.0, g.display.w) / 2  # 384 px crop at model scale
            crop, _ = crop_image(full, (cx - side_f / 2, cy - side_f / 2, cx + side_f / 2, cy + side_f / 2),
                                 pad=0.0, min_side=256, max_side=384, multiple=32)
            pm = C.display_point_to_model((bbox_d[0] + bbox_d[2]) / 2, (bbox_d[1] + bbox_d[3]) / 2, g)
            txt = builder.stroke_text("point", None, pm, g.coord_format)
        else:
            crop, _ = crop_image(full, (x1f, y1f, x2f, y2f), outline_f=outline)
            a = C.display_point_to_model(bbox_d[0], bbox_d[1], g)
            b = C.display_point_to_model(bbox_d[2], bbox_d[3], g)
            txt = builder.stroke_text(s.kind, (a[0], a[1], b[0], b[1]), None, g.coord_format)
        return [TextPart(txt), ImagePart.from_pil(crop)]

    async def _say_line(self, t: Turn, text: str) -> None:
        """Speak a fixed line as a reply (no model call).

        Calls: send(AssistantSentence), _speech. Needs: nothing else.
        """
        self.replying = t
        await self.send(P.AssistantSentence(turn_id=t.id, idx=0, text=text))
        done = asyncio.Event()
        sp = self._speech(t, done)
        sp.say(0, text)
        sp.end()
        try:
            await asyncio.wait_for(done.wait(), 30)
        finally:
            t.finished = True
            if self.replying is t:
                self.replying = None

    def _speech(self, t: Turn, done: asyncio.Event) -> SpeechPipeline:
        """Create the SpeechPipeline for a reply, wiring sentence-start / done / error to the shell.

        Calls: tts.player.SpeechPipeline. Needs: voice.* settings and the loaded TTS / player.
        """
        tts = self.mm.tts if self.settings("voice.tts_enabled", True) else None
        loop = asyncio.get_running_loop()

        def on_start(idx: int) -> None:
            """Sentence idx started playing: mark first audio and send speech.sentence_start. Calls: send, status."""
            if idx == 0:
                t.mark("t_first_audio")
                asyncio.ensure_future(self.status("speaking"))
            asyncio.ensure_future(self.send(P.SpeechSentenceStart(turn_id=t.id, idx=idx)))

        def on_done() -> None:
            """All speech finished: mark it and send speech.done. Calls: _speech_done."""
            t.reply_complete = True
            t.mark("t_done")
            asyncio.ensure_future(self._speech_done(t))
            loop.call_soon(done.set)

        def on_error(message: str) -> None:
            """Audio output failed: tell the shell. Calls: send(ErrorMsg)."""
            asyncio.ensure_future(self.send(P.ErrorMsg(code="audio_output", message=message, turn_id=t.id)))

        sp = SpeechPipeline(tts, self.mm.player if tts else None, on_start, on_done,
                            voice=self.settings("voice.voice"), speed=float(self.settings("voice.speed", 1.0)),
                            on_error=on_error)
        t.speech = sp
        return sp

    async def _speech_done(self, t: Turn) -> None:
        """Send speech.done and go idle unless a newer turn is active. Calls: send, status. Needs: nothing."""
        await self.send(P.SpeechDone(turn_id=t.id))
        if self.turn is t or self.turn is None or self.turn.finished:
            await self.status("idle")

    async def _generate(self, t: Turn, final: list) -> None:
        """Stream the reply: parse tags, chunk sentences into speech, queue overlays per sentence.

        Visual tags are grounded and snapped in background tasks; every overlay waits
        for its sentence (idx) to start. Tags after all text attach to the last sentence.

        Calls: engine.generate, TagParser, SentenceChunker, sanitize_for_speech,
            _speech, _visual, _draft, SceneManager.start / focus_msg, send, _finish.
        Needs: the conversation prepared by _reply and talk sampling from the ModelManager.
        """
        eng, conv = self.conv_engine, self.conv
        self.replying = t
        spec = self.mm.spec("talk")
        params = GenParams.from_sampling(self.mm.sampling("talk"), max_tokens=800)
        parser = TagParser()
        chunker = SentenceChunker()
        done = asyncio.Event()
        speech = self._speech(t, done)
        pending: list[tuple[int, Any]] = []  # (idx, message or task returning messages)
        visual_tasks: list[asyncio.Task] = []
        final_last: list[int | None] = [None]
        n_visual = 0
        chunks_emitted = 0
        last_chunk: list = [None]  # (idx, text) of the most recent chunk

        async def send_msgs(msgs: list[P.Msg]) -> None:
            """Send overlay messages, clamping idx to the last sentence once it is known. Calls: send."""
            for m in msgs:
                if final_last[0] is not None and getattr(m, "idx", None) is not None and m.idx > final_last[0]:
                    m.idx = final_last[0]
                await self.send(m)

        async def release(upto: int) -> None:
            """Send queued items for sentences <= upto (grounding tasks send when ready). Calls: send_msgs."""
            nonlocal pending
            keep = []
            for idx, item in pending:
                if idx > upto:
                    keep.append((idx, item))
                elif isinstance(item, asyncio.Task):
                    if item.done():
                        await send_msgs(item.result() if not item.exception() else [])
                    else:  # still grounding: send as soon as it is ready
                        item.add_done_callback(
                            lambda f: asyncio.ensure_future(send_msgs(f.result() if not f.exception() else [])))
                else:
                    await send_msgs([item])
            pending = keep

        async def emit_chunk(c) -> None:
            """Send a sentence caption, queue it for speech, release its overlays.

            Calls: sanitize_for_speech, send(AssistantSentence), SpeechPipeline.say, release.
            """
            nonlocal chunks_emitted
            text = sanitize_for_speech(c.text)
            if chunks_emitted == 0:
                t.mark("t_first_sentence")
            chunks_emitted += 1
            last_chunk[0] = (c.idx, text)
            await self.send(P.AssistantSentence(turn_id=t.id, idx=c.idx, text=text))
            speech.say(c.idx, text)
            await release(c.idx)

        async def handle(ev) -> None:
            """Handle one parser event: text -> sentences, [TYPE] -> draft, tags -> overlays / cards / memory / 3D / agents.

            Calls: SentenceChunker.push, emit_chunk, _draft, parse_tag, _visual,
                SceneManager.start / focus_msg.
            """
            nonlocal n_visual
            if isinstance(ev, Text):
                for c in chunker.push(ev.text):
                    await emit_chunk(c)
            elif isinstance(ev, TypeBlock):
                await self._draft(t, ev.text)
            elif isinstance(ev, Tag):
                p = parse_tag(ev)
                t.tags_log.append({"name": ev.name, "args": ev.args})
                if p is None:
                    return
                idx = chunker.pending_idx
                # The model often puts the tag right after the sentence that names the
                # thing. If nothing of the next sentence exists yet and the label is in
                # the previous sentence, attach the tag to that sentence instead.
                if (last_chunk[0] is not None and not chunker.buf.strip() and p.label
                        and p.label.lower() in last_chunk[0][1].lower()):
                    idx = last_chunk[0][0]
                if p.name in VISUAL_TAGS:
                    n_visual += 1
                    if n_visual > MAX_VISUAL_TAGS:
                        return
                    task = asyncio.create_task(self._visual(t, p, idx, len(t.tags_log) - 1))
                    visual_tasks.append(task)
                    pending.append((idx, task))
                elif p.name == "CARD":
                    cid = "card_" + uuid.uuid4().hex[:8]
                    t.card_ids.append(cid)
                    anchor = P.Anchor(display_id=t.display_id, x=t.last_point[0], y=t.last_point[1]) if t.last_point else None
                    body = " ".join(p.body.split()[:40])
                    pending.append((idx, P.CardShow(turn_id=t.id, idx=idx, card_id=cid, title=p.title, body=body, anchor=anchor)))
                    self.b.cards[cid] = {"title": p.title, "body": body, "turn_id": t.id, "conv_id": self.conv_id}
                elif p.name == "SEEN":
                    t.seen = p.text
                elif p.name in ("REMEMBER", "FORGET"):
                    t.memory_ops.append((p.name, p.kind, p.text))
                elif p.name == "SCENE3D":
                    t.scene_id = self.b.scenes.start(p.text, t)
                elif p.name == "FOCUS3D":
                    msg = self.b.scenes.focus_msg(p.text)
                    if msg is not None:
                        pending.append((idx, msg))
                elif p.name == "AGENT":
                    t.agent_tasks.append(p.text)

        gen_stats = None
        try:
            async for piece in eng.generate(conv, Fragment(open_parts=final), params):
                t.mark("t_first_token")
                t.full_text += piece
                for ev in parser.feed(piece):
                    await handle(ev)
                if t.interrupted:
                    break
            gen_stats = conv.last_stats
        finally:
            if not t.interrupted:
                for ev in parser.finish():
                    await handle(ev)
                for c in chunker.flush():
                    await emit_chunk(c)
                last = max(0, chunker.next_idx - 1)
                final_last[0] = last  # tags after all text belong to the last sentence
                for _, m in pending:
                    if not isinstance(m, asyncio.Task) and getattr(m, "idx", None) is not None and m.idx > last:
                        m.idx = last
                pending = [(min(i, last), m) for i, m in pending]
                if chunks_emitted == 0 and pending:
                    # tags but no text: give them a silent sentence so they still show
                    await emit_chunk(type("C", (), {"idx": 0, "text": ""})())
                await release(last)
                speech.end()
            t.mark("t_gen_done")
        if not t.interrupted:
            try:
                await asyncio.wait_for(done.wait(), timeout=300)
            except asyncio.TimeoutError:
                pass
        if visual_tasks:
            await asyncio.gather(*visual_tasks, return_exceptions=True)
        await self._finish(t, gen_stats, spec)

    async def _draft(self, t: Turn, text: str) -> None:
        """Send a [TYPE] block as insert.text into the field focused at turn start (newlines kept outside terminals).

        Calls: dictation.guards.finalize / is_terminal, send(InsertText).
        Needs: the focused element / frontmost app bundle id from turn.begin.
        """
        from .dictation.guards import finalize, is_terminal

        bundle = t.begin.focused_element.app_bundle_id or t.begin.frontmost_app.bundle_id
        allow_nl = not is_terminal(bundle)
        txt = finalize(text, allow_newlines=allow_nl)
        await self.send(P.InsertText(turn_id=t.id, text=txt, purpose="draft", allow_newlines=allow_nl and "\n" in txt))

    async def _ground(self, t: Turn, label: str, kind: str):
        """Precise re-ask for a labelled tag on a fork after the screenshot (6 s limit).

        Calls: vision.ground.ground. Needs: t.l3_mark and pointing.ground (default on).
        """
        if not (label and t.l3_mark is not None and self.settings("pointing.ground", True)):
            return None
        from .vision.ground import ground

        try:
            return await asyncio.wait_for(ground(self.conv_engine, self.conv, t.l3_mark, label, kind), 6.0)
        except Exception:  # noqa: BLE001
            log.exception("grounding failed")
            return None

    async def _visual(self, t: Turn, p, idx: int, log_i: int = -1) -> list[P.Msg]:
        """Turn a visual tag into overlay messages: convert, ground (if within 400 pt), snap, optionally zoom-refine.

        Calls: vision.coords model_point_to_display / model_box_to_display, _ground,
            vision.snap.snap_point / snap_box, zoom_refine.
        Needs: the turn's geometry and AX elements; pointing.snap / pointing.zoom_refine settings.
        """
        g = t.geom
        if g is None:
            return []
        disp = (g.display.w, g.display.h)
        snap_on = bool(self.settings("pointing.snap", True))
        out: list[P.Msg] = []
        if p.name in ("POINT", "ARROW"):
            snapped = False
            if p.ax_ref is not None:
                el = next((e for e in t.ax if e.id == p.ax_ref), None)
                if el is None:
                    return []
                (x, y), label, snapped = el.center, p.label or el.title, True
            else:
                x, y = C.model_point_to_display(p.numbers[0], p.numbers[1], g)
                label = p.label
                gp = await self._ground(t, label, "point")
                if gp is not None:
                    gx, gy = C.model_point_to_display(gp[0], gp[1], g)
                    if ((gx - x) ** 2 + (gy - y) ** 2) ** 0.5 <= 400:  # same region as the reply's guess
                        x, y = gx, gy
                        t.metrics["points_grounded"] = t.metrics.get("points_grounded", 0) + 1
                if snap_on and t.ax:
                    r = snap_point((x, y), label, t.ax, disp, debug=self.settings("debug.log_level") == "debug")
                    x, y, snapped = r.x, r.y, r.snapped
                if not snapped and self.settings("pointing.zoom_refine", False):
                    ref = await self.zoom_refine(t, x, y, label)
                    if ref is not None:
                        x, y = ref
            t.metrics["points_total"] = t.metrics.get("points_total", 0) + 1
            t.metrics["points_snapped"] = t.metrics.get("points_snapped", 0) + int(snapped)
            t.tags_log[log_i]["snapped"] = snapped
            if p.name == "POINT":
                t.last_point = (x, y)
                out.append(P.OverlayPoint(turn_id=t.id, idx=idx, display_id=t.display_id, x=x, y=y, label=label, snapped=snapped))
            else:
                out.append(P.OverlayDraw(turn_id=t.id, idx=idx, display_id=t.display_id,
                                         shape=P.Shape(kind="arrow", x=x, y=y), label=label or None))
            return out
        box = C.model_box_to_display(tuple(p.numbers), g)  # type: ignore[arg-type]
        if p.name == "CIRCLE" and p.label:
            gb = await self._ground(t, p.label, "box")
            if gb is not None:
                nb = C.model_box_to_display(tuple(gb), g)  # type: ignore[arg-type]
                if abs((nb[0] + nb[2]) / 2 - (box[0] + box[2]) / 2) + abs((nb[1] + nb[3]) / 2 - (box[1] + box[3]) / 2) <= 500:
                    box = nb
        if p.name == "CIRCLE" and snap_on and t.ax:
            box, _ = snap_box(box, t.ax, disp)
        kind = {"CIRCLE": "circle", "HIGHLIGHT": "highlight", "UNDERLINE": "underline"}[p.name]
        out.append(P.OverlayDraw(turn_id=t.id, idx=idx, display_id=t.display_id,
                                 shape=P.Shape(kind=kind, x1=box[0], y1=box[1], x2=box[2], y2=box[3]),
                                 label=p.label or None))
        return out

    async def zoom_refine(self, t: Turn, xd: float, yd: float, label: str) -> tuple[float, float] | None:
        """BUILD.md 11.3: re-ask on a 512x512 crop around the guess.

        Accepts the refined point only within 200 F pixels of the guess.

        Calls: vision.coords (display_to_full, coord_spec, crop_model_point_to_display),
            vision.images.centered_crop, talk engine complete, parse.tags.
        Needs: the turn's full screenshot and geometry.
        """
        g, full = t.geom, t.full_image
        if g is None or full is None:
            return None
        from .llm.engine import ChatMessage
        from .parse.tags import parse_all

        xf, yf = C.display_to_full(xd, yd, g.full, g.display)
        crop, tf = centered_crop(full, xf, yf, 512)
        fmt = g.coord_format
        spec_txt = C.coord_spec(fmt, crop.width, crop.height).replace("image 1", "this image")
        q = (f"This is a zoomed part of the screen. Point at '{label}'. Coordinates: {spec_txt} "
             "Reply only with [POINT:x,y:label].")
        eng = self.mm.engine("talk")
        try:
            out = await eng.complete([ChatMessage("user", [ImagePart.from_pil(crop), TextPart(q)])],
                                     GenParams(temperature=0.0, top_p=1.0, top_k=0, max_tokens=30, timeout_s=8))
        except Exception:  # noqa: BLE001
            return None
        for ev in parse_all(out):
            if isinstance(ev, Tag) and ev.name == "POINT":
                pt = parse_tag(ev)
                if pt and len(pt.numbers) == 2:
                    nx, ny = C.crop_model_point_to_display(pt.numbers[0], pt.numbers[1], fmt, tf, g.full, g.display)
                    nxf, nyf = C.display_to_full(nx, ny, g.full, g.display)
                    if ((nxf - xf) ** 2 + (nyf - yf) ** 2) ** 0.5 <= 200:
                        return nx, ny
        return None

    # ------------------------------------------------------------ finish
    async def _finish(self, t: Turn, stats, spec) -> None:
        """After the reply: queue the history commit, apply memory tags, log turn + metrics, start agent tasks.

        Calls: strip_tags, builder.HistoryTurn, _commit_history (background),
            MemoryStore.remember / forget / log_screen / log_turn / log_metrics,
            AgentManager.handle_request, on_turn_done hooks.
        Needs: generation stats from the engine.
        """
        t.finished = True
        if self.replying is t:
            self.replying = None
        spoken = strip_tags(t.full_text)
        ht = builder.HistoryTurn(user=self._history_user_text(t), assistant=spoken, seen=t.seen, interrupted=t.interrupted)
        self._history_task = asyncio.create_task(self._commit_history(ht))
        self.last_activity = time.monotonic()
        app, window = t.begin.frontmost_app.name, t.begin.window_title
        for op, kind, text in t.memory_ops:
            try:
                if op == "REMEMBER":
                    self.b.memory.remember(kind, text)
                else:
                    self.b.memory.forget(kind, text)
            except Exception:  # noqa: BLE001
                log.exception("memory op failed")
        if t.seen:
            self.b.memory.log_screen(app, window, t.seen)
        metrics_id = uuid.uuid4().hex[:10]
        rec = {
            "ts": datetime.now().isoformat(timespec="seconds"), "turn_id": t.id, "mode": t.mode, "app": app,
            "window": window, "user": t.transcript,
            "stroke": {"kind": t.strokes[-1].kind, "bbox": t.strokes[-1].bbox} if t.strokes else None,
            "assistant": t.full_text, "spoken": spoken, "seen": t.seen, "tags": t.tags_log,
            "scene_id": t.scene_id, "card_ids": t.card_ids,
            "cards": [{"id": c, **{k: v for k, v in self.b.cards.get(c, {}).items() if k in ("title", "body")}} for c in t.card_ids],
            "interrupted": t.interrupted, "metrics_ref": metrics_id,
        }
        self.b.memory.log_turn(self.conv_id, rec)
        m = {
            "metrics_id": metrics_id, "turn_id": t.id, "mode": t.mode, "profile": self.mm.profile,
            "engine": getattr(self.conv_engine, "name", ""), "model": spec.key, "t_chord_down": 0.0,
            **t.metrics, "interrupted": t.interrupted,
        }
        if stats is not None:
            m.update(prefill_tokens_new=stats.prefill_tokens_new, prefill_tokens_cached=stats.prefill_tokens_cached,
                     image_tokens=stats.image_tokens, gen_tokens=stats.gen_tokens, decode_tps=stats.decode_tps)
        self.b.memory.log_metrics(m)
        self.b.last_metrics = m
        for task in t.agent_tasks:
            try:
                await self.b._ensure_agents().handle_request(task, source="talk")
            except Exception:  # noqa: BLE001
                log.exception("agent request failed")
        for fn in self.on_turn_done:
            try:
                await fn(t)
            except Exception:  # noqa: BLE001
                log.exception("turn-done hook failed")

    def _history_user_text(self, t: Turn) -> str:
        """User text for history, noting a point/circle stroke. Calls: nothing. Needs: nothing."""
        s = t.transcript
        if t.strokes:
            k = t.strokes[-1].kind
            s = f"({'pointed at' if k == 'point' else 'circled'} something on screen) {s}"
        return s

    # ---------------------------------------------------------- utilities
    def day(self) -> date:
        """Today's date. Calls: nothing. Needs: nothing."""
        return date.today()
