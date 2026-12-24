"""TurnOrchestrator: STT -> context builder -> Engine -> tag parser -> TTS (BUILD.md 7, 9).

Runs every talk / typed / 3D-part-click turn:
  1. chord down (turn.begin): start STT, roll the conversation back to the L2 mark;
  2. screenshot arrives: downscale it and prefill it (L3) while the user is talking;
  3. chord up (turn.end): finalize STT, add the screen line / strokes / 3D line /
     transcript and generate;
  4. stream the reply through the tag parser and sentence chunker into speech,
     turn visual tags into overlays tied to sentence indexes (pointing.py); [LOOKUP]
     (actions.py) stops the reply, reads the calendar or reminders and goes on with the
     result; an order is done instead: what macOS can do itself ("remind me at 5") directly
     (direct.py), the rest on the screen by the act loop (act.py), and so is one the talk model only claims to do;
  5. finish: commit the turn to L2 in idle time, apply memory tags, log the turn
     record and metrics.
Dictation turns are delegated to dictation/flow.py.

Calls: the talk engine (MLXEngine: open_conversation, extend,
    mark, rollback, generate, cancel, prefill_ahead), prompt.builder, parse.tags,
    tts.chunker.SentenceChunker, tts.player.SpeechPipeline, pointing.Pointing (visual tags),
    actions.TurnActions (opening, calendar), direct (what macOS can do itself), act.ActLoop (doing things on the screen), intent (what is claimed),
    vision.coords / vision.images / vision.snap (Element), dictation.guards (drafts),
    protocol messages, and Brain subsystems: models, memory, scenes, diagrams, dictation,
    settings, send.
Needs: server.Brain and the shell's turn.* messages (shell/Clack/App/TurnController.swift).
Used by: server.Brain (brain.turns; routes turn messages and audio here),
    memory/summarize.py (busy / last_activity),
    home_api.py (new_chat, ensure_conversation), pointing.py (settings, conversation, send).
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from . import act, direct, intent, routines
from . import actions as A
from . import protocol as P
from .llm.engine import ChatMessage, ConvHandle, Fragment, GenerationCancelled, GenParams, ImagePart, MarkId, TextPart
from .parse.tags import (LABEL_TAGS, VISUAL_TAGS, InlineLabels, Tag, TagParser, Text, TypeBlock, parse_all,
                         parse_tag, sanitize_for_speech, strip_tags)
from .pointing import SCREEN_TALK, Pointing, named_element, words_key
from .prompt import builder
from .screen_context import ScreenContext
from .settings import app_support_dir
from .tasks import spawn
from .tts.chunker import SentenceChunker
from .tts.player import SpeechPipeline
from .vision import coords as C
from .vision.images import circle_crop, crop_image, decode_jpeg_b64, make_model_image, model_image_size
from .vision.snap import Element

if TYPE_CHECKING:
    from .server import Brain

log = logging.getLogger(__name__)

MAX_VISUAL_TAGS = 8  # the prompt asks for 4, or 8 when explaining something on screen
PART_CLICK_SCREENSHOT_MAX_AGE_S = 10.0
OCR_ID_BASE = 1_000_000  # ids for on-screen text elements, clear of the shell's AX ids
ANNOUNCES_DIAGRAM = re.compile(r"\b(diagram|map|chart|flowchart|sketch|picture)\b", re.IGNORECASE)
# The user circled or pointed at something, or said "this diagram" / "this network", and did not ask for a
# drawing: they want it shown on screen.
# The model still drew a new [DIAGRAM] then (conversation logs, 2026-11-25: "can you show me on this
# neural network how it works?" got one), so such a diagram is dropped and its [FOCUS] steps point at
# the same names on the screenshot.
ASKED_DEICTIC = re.compile(r"\b(?:this|these|here)\b", re.IGNORECASE)  # "what is this?", "explain these"
ASKS_FOR_DIAGRAM = re.compile(  # "draw it", "explain it in a diagram", "an even more complex diagram"; not "this diagram"
    r"\b(?:draw|sketch|visuali[sz]e)\b|\b(?:a|an|another|your own)\b(?:\s+[\w-]+){0,3}?\s+(?:diagrams?|charts?|flow ?charts?|maps?|drawings?)\b",
    re.IGNORECASE)
REFERS_TO_VISUAL = re.compile(  # "walk me through this diagram", "this neural network": the one on screen
    r"\b(?:this|that|these)\s+(?:[\w-]+\s+)?(?:diagrams?|charts?|graphs?|figures?|pictures?|images?|illustrations?"
    r"|schematics?|flow ?charts?|maps?|plots?|drawings?|networks?)\b", re.IGNORECASE)
DIAGRAM_ANNOUNCEMENT = re.compile(  # "Here's a quick diagram.", "Let me draw a simpler diagram to show how it flows."
    r"^(?:(?:okay|ok|sure|so|alright)[,.!]? )?(?:"
    r"here(?:'s|’s| is) (?:a|an|the) (?:(?:quick|simple|simpler|little|small|rough) )?(?:diagram|map|sketch|flowchart|chart)"
    r"(?: (?:of (?:it|this|that|the (?:process|flow|idea))|(?:of|showing|to show) how\b[^.!?]*))?"
    r"|(?:let me|i'll|i will|i can) (?:draw|make|sketch|put together|pull up)\b[^.!?]*\b(?:diagram|map|sketch|flowchart|chart)\b[^.!?]*"
    r")[.!]?$", re.IGNORECASE)
CORRECTION_S = 120.0  # "no, the other one" this soon after a task is about that task
UNDO_S = 600.0  # "undo that" means the last direct action for this long
ASK_ANSWER_S = 90.0  # how long after a task ended with a question the next words can be its answer
SPEECH_DONE_IDX = 1 << 30  # Turn.spoken_idx once the whole reply has been spoken
PEEK_MS = (1200, 2600)  # of speech: when to look at the words so far (_read_ahead). Four or five words by the first
NEW_CHAT_PHRASES = {"new chat", "start over", "new conversation", "reset conversation"}
# Dropping old turns re-reads all of L2 (every remaining turn) from the end of L1. When turns have to go,
# drop this share of the limits more, so the next few turns only append (fixes.md entry 20).
HISTORY_TRIM_HEADROOM = 0.25


def sentence_for_tag(pending_idx: int, last: tuple[int, str] | None, unspoken: str,
                     name: str, label: str, pointed: set[int]) -> int:
    """Which sentence a tag belongs to: the one being written, or sometimes the one just finished.

    The model often puts a tag right after the sentence that names the thing, so if nothing of the
    next sentence exists yet and the label is in the previous sentence, the tag goes with that one.
    Not for a POINT when the previous sentence already has a point, though: in a walkthrough a
    sentence often names the next part ("...and on to the compressor."), and moving the next point
    back would make the cursor skip the part the sentence is about.

    Calls: nothing. Needs: the chunker's pending index and buffer, the last emitted (idx, text),
        and the sentences that already have a POINT.
    """
    if last is None or unspoken.strip() or not label or label.lower() not in last[1].lower():
        return pending_idx
    if name in ("POINT", "FOCUS") and last[0] in pointed:
        return pending_idx
    return last[0]


def task_msgs(task: asyncio.Future) -> list:
    """The overlay messages a finished visual task returned; none if it failed or was cancelled (an
    interrupt cancels grounding). Calls: nothing. Needs: a done task."""
    if task.cancelled() or task.exception() is not None:
        return []
    return task.result()


async def _no_pieces():
    """An empty reply stream (a step with nothing to generate). Calls: nothing."""
    return
    yield  # noqa: unreachable; makes this an async generator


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
    strokes: list[P.TurnStroke] = field(default_factory=list)
    text: str = ""
    transcript: str = ""
    l3: list = field(default_factory=list)
    prep_task: asyncio.Task | None = None
    shot_task: asyncio.Task | None = None
    gen_task: asyncio.Task | None = None
    screen_words: list[Element] = field(default_factory=list)  # OCR lines from turn.screen_text (snapping)
    speech: SpeechPipeline | None = None
    cancelled: bool = False
    interrupted: bool = False
    finished: bool = False
    metrics: dict[str, Any] = field(default_factory=dict)
    scene_click: tuple[str, str] | None = None  # (scene_id, part_id); a diagram's id and box for box clicks
    diagram_id: str | None = None  # the diagram this reply drew ([DIAGRAM])
    seen: str = ""
    tags_log: list[dict] = field(default_factory=list)
    scene_id: str | None = None
    full_text: str = ""
    said: list[str] = field(default_factory=list)  # the sentences as spoken (tags out, inline labels in)
    spoken_idx: int = -1  # the sentence playing now (speech.sentence_start); huge once speech is done
    sentence_events: dict[int, asyncio.Event] = field(default_factory=dict)
    last_point: tuple[float, float] | None = None
    memory_ops: list[tuple[str, str, str]] = field(default_factory=list)
    l3_mark: MarkId | None = None  # right after the screenshot; grounding forks from here
    reply_complete: bool = False  # generation ended and speech finished
    screen_text: str = ""  # "[screen] App: ... | Image 1 is WxH | HH:MM", sent after the image
    speech_done: asyncio.Event | None = None  # set when the reply's speech ends, or by interrupt()
    model_work: list[asyncio.Task] = field(default_factory=list)  # grounding / zoom tasks, cancelled on interrupt
    crop_for: int = 0  # how many strokes there were when the crop now in the conversation was read (0: none)
    crop_lock: asyncio.Lock = field(default_factory=asyncio.Lock)  # one crop read at a time (_read_stroke_crop)
    crop_task: asyncio.Task | None = None  # reading the latest stroke's crop while the user talks
    prefilling: bool = False  # this turn's screenshot / crop / screen line is being read now (_abandon cancels it)
    actions: A.TurnActions | None = None  # opening an app, reading the calendar; actions.enabled
    act: act.ActLoop | None = None  # doing what they asked, step by step
    act_run: asyncio.Task | None = None  # the act loop running, cancelled on interrupt
    screen_changed: bool = False  # the reply opened an app: the screenshot is out of date, point by name only
    anchors: list[Element] = field(default_factory=list)  # calendar / reminder items on the opened app's screen
    hold: asyncio.Event | None = None  # the screenshot read is paused until this is set (_route, _read_ahead; let_go sets it)
    peeks: int = 0  # how often the words so far were looked at while they were spoken (_read_ahead)
    peek_task: asyncio.Task | None = None
    ahead: tuple[ScreenContext, str] | None = None  # the screen as text, read by the act loop's model already
    goal: str = ""  # what to do, when it is not the whole transcript (_route)
    direct: direct.Op | None = None  # something macOS can do itself (_direct)
    skip_screen: bool = False  # answered from the calendar or reminders: the screenshot is not read (or no further)

    def started(self, idx: int) -> asyncio.Event:
        """An event set once sentence idx has started playing (or speech has ended).
        Calls: nothing. Needs: sentence_started from the speech callbacks."""
        ev = self.sentence_events.get(idx)
        if ev is None:
            ev = self.sentence_events[idx] = asyncio.Event()
            if idx <= self.spoken_idx:
                ev.set()
        return ev

    def sentence_started(self, idx: int) -> None:
        """Sentence idx began (sentences start in order, so every earlier one has too). Calls: nothing."""
        self.spoken_idx = max(self.spoken_idx, idx)
        for k, ev in self.sentence_events.items():
            if k <= idx:
                ev.set()

    def let_go(self) -> None:
        """The screenshot's reading goes on, or ends if it is not needed (skip_screen, cancelled). Every way out of a turn comes here:
        a reading that stays paused would hold the conversation, and the next turn with it. Calls: nothing."""
        if self.hold is not None:
            self.hold.set()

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
        self.pointing = Pointing(self)
        self.act_conv: ConvHandle | None = None  # the act loop's own short conversation (act.PROMPT)
        self.act_base: MarkId | None = None  # its end of the system prompt: every task starts here
        self.act_engine = None
        self._act_lock = asyncio.Lock()
        self.routines: routines.Routines | None = None  # what worked before, read at the first task
        self.last_task: tuple[float, str] | None = None  # (when, goal) of the last thing done, for "no, not that one"
        self.asked: tuple[float, str, str] | None = None  # (when, goal, question) of a task that ended with a question
        self.which: tuple[float, direct.Done] | None = None  # (when, question) of a direct action that fits several things
        self.undo: tuple[float, P.DirectUndo] | None = None  # (when, how) to take the last direct action back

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

    @property
    def busy(self) -> bool:
        """True while a turn is open or a reply is generating or speaking (background work waits).
        Calls: nothing. Needs: nothing; used by memory/summarize.py."""
        return (self.turn is not None and not self.turn.finished) or self.replying is not None

    def coord_format(self) -> str:
        """The talk model's coordinate format (norm1000 for the 9B). Calls: ModelManager.spec. Needs: models.toml."""
        return self.mm.spec("talk").resolved_coord_format

    # ------------------------------------------------------- conversation
    async def ensure_conversation(self, display_image_size: tuple[int, int] | None = None, force_new: bool = False) -> None:
        """Open a new conversation if none exists, it went idle, the engine changed, or forced.

        Calls: ModelManager.engine("talk"), _open_conversation.
        Needs: conversation.idle_reset_min setting; does nothing until the talk engine is loaded.
        """
        async with self._conv_lock:
            eng = self.mm.engine("talk")
            if eng is None:  # models still loading (or switching profile)
                return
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
        Needs: the talk engine; the pointing.ax_in_prompt settings.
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
            ax_in_prompt=bool(self.settings("pointing.ax_in_prompt", False)),
            models_3d=bool(self.settings("visuals.models_3d", False)),
        )
        self.conv = await eng.open_conversation([l1], stable_prefix=builder.stable_prefix(l1.text()))
        self.conv_engine = eng
        self.conv_image_size = image_size
        self.l1_mark = await eng.mark(self.conv)
        self.l2_mark = self.l1_mark
        self.history = []
        self.conv_id = datetime.now().strftime("%H%M%S-") + uuid.uuid4().hex[:6]
        self.last_activity = time.monotonic()
        log.info("new conversation %s", self.conv_id)

    async def ensure_act(self) -> None:
        """Open the act loop's conversation if it is not open: about 700 tokens, read once (server.Brain does it
        after start), so an order only has to read the goal and the screen.
        Calls: engine.open_conversation / mark. Needs: a loaded talk engine."""
        async with self._act_lock:
            eng = self.mm.engine("talk")
            if eng is None or (self.act_conv is not None and self.act_engine is eng):
                return
            self.act_conv = await eng.open_conversation([ChatMessage("system", act.PROMPT)], keep=False, on_disk="act")
            self.act_base = await eng.mark(self.act_conv)
            self.act_engine = eng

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
            self.history = builder.trim_history(self.history, int(self.settings("conversation.history_turns", 20)),
                                                headroom=HISTORY_TRIM_HEADROOM)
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
        img_size = model_image_size(int(d.size_pt[0] * d.scale), int(d.size_pt[1] * d.scale), spec.max_image_side, spec.image_multiple)
        await self.ensure_conversation(img_size)
        if self.conv is None or self.conv_engine is not self.mm.engine("talk"):
            # no talk engine: on_turn_begin refuses turns while loading; this covers a profile switch mid-turn
            raise RuntimeError("Models are still loading.")
        async with self._conv_lock:
            await self.conv_engine.rollback(self.conv, self.l2_mark)

    # ------------------------------------------------------------- events
    async def on_turn_begin(self, m: P.TurnBegin) -> None:
        """turn.begin: interrupt any reply, start STT with partials, prepare the conversation.

        Calls: interrupt, _abandon, DictationFlow.begin (dictate mode),
            ModelManager.rest_small_model (background), ParakeetSTT.start_session, status, _prepare_for_turn (background).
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
            # Nothing can answer yet, so the turn ends here. It used to go on and fail on the missing
            # conversation, and that raw AttributeError replaced this message in the error bubble.
            await self.send(P.ErrorMsg(code="models_loading", message="Clack is still starting. Try again in a moment.", turn_id=t.id))
            t.cancelled = t.finished = True
            return
        spawn(self.mm.rest_small_model())
        if m.mode == "talk":
            if self.mm.stt:
                # No live partials for talk turns: the shell only shows them while dictating, and each
                # re-transcription took the GPU from the screenshot prefill running at the same time
                # (about 0.2 s every 2 s of speech), which delayed the reply. Dictation keeps them.
                t.stt = self.mm.stt.start_session(on_partial=None)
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
        if (t.peeks < len(PEEK_MS) and t.gen_task is None and hasattr(t.stt, "peek") and t.stt.vad.speech_ms >= PEEK_MS[t.peeks]
                and (t.peek_task is None or t.peek_task.done()) and self.settings("actions.enabled", True)):
            t.peeks += 1
            t.peek_task = asyncio.create_task(self._read_ahead(t))

    async def _read_ahead(self, t: Turn) -> None:
        """While they are still speaking: do the words so far begin an order? Then the picture is not needed, and the model reads the
        screen as text instead, so that on release only the goal is new to it. Reading the screen was most of the wait before the first
        action. A wrong guess costs a question some of its head start and nothing else: nothing is done before the key is released.

        Calls: STT peek, intent.is_order / first_step, direct.parse, ensure_act, ShellRequests.ask, engine.prefill_ahead.
        Needs: the talk engine and a connected shell. bench/act_eval.py: the first 4 words say it for 158 of 160 orders, and for none of
        70 questions."""
        try:
            words = await t.stt.peek()
            if t.finished or t.gen_task is not None or len(words.split()) < 3 or not intent.is_order(words):
                return
            t.peeks = len(PEEK_MS)
            t.metrics["order_heard_early"] = True
            t.hold = t.hold or asyncio.Event()
            if t.prefilling and self.conv_engine is not None and self.conv is not None:
                await self.conv_engine.cancel(self.conv)
            if direct.parse(words, front=t.begin.frontmost_app.name) is not None or intent.first_step(words, t.begin.window_title) is not None:
                return  # done without a model, or on another app's screen
            await self.ensure_act()
            res = await self.b.requests.ask(P.ActionRequest(request_id=f"ahead_{uuid.uuid4().hex[:8]}", kind="controls", display_id=t.display_id,
                                                            with_text=True, with_menus=True), timeout=5)
            if not res.ok or t.finished or self.act_engine is None or not hasattr(self.act_engine, "prefill_ahead"):
                return
            screen = ScreenContext()
            screen.look(res)
            text = screen.scene()
            await self.act_engine.rollback(self.act_conv, self.act_base)
            await self.act_engine.prefill_ahead(self.act_conv, [TextPart(text)], after_mark=True)
            t.ahead = (screen, text)
            t.mark("t_screen_read_ahead")
        except Exception:  # noqa: BLE001  (a head start only: without it the turn goes on as usual)
            log.exception("reading the screen ahead failed")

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
        if t.skip_screen:
            return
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
            if t.cancelled or t.skip_screen:  # dropped while waiting: the conversation may already be the next turn's
                return
            if t.hold is not None:  # an order was heard before the reading began
                await t.hold.wait()
                if t.cancelled or t.skip_screen:
                    return
            t.prefilling = True
            try:
                await self.conv_engine.extend(self.conv, Fragment(open_parts=parts))
                if t.hold is not None:  # paused while deciding whether this is a question: read the rest if it is
                    await t.hold.wait()
                    if not t.cancelled and not t.skip_screen:
                        await self.conv_engine.extend(self.conv, Fragment())
                if t.cancelled or t.skip_screen:  # _abandon or _reply stopped the read; nothing of it is used
                    return
                if hasattr(self.conv_engine, "fork"):
                    t.l3_mark = await self.conv_engine.mark(self.conv, keep=True)
                t.mark("t_warm_done")
                # The screen line comes next in the final prompt (_reply), so read it now while the user is
                # still talking (about 30 tokens, 0.2 s on the 9B). Skipped when a stroke crop will go first.
                if not t.strokes and not t.cancelled and hasattr(self.conv_engine, "prefill_ahead"):
                    await self.conv_engine.prefill_ahead(self.conv, [TextPart("\n" + t.screen_text)])
            finally:
                t.prefilling = False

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
        if t is None or t.screen_changed:  # an app opened since: keep its elements
            return
        t.ax = [Element.from_dict(e.model_dump()) for e in m.elements]

    async def on_screen_text(self, m: P.TurnScreenText) -> None:
        """turn.screen_text: keep the text read off the screenshot as static-text elements, so points on
        diagrams, PDFs and images snap to the words they name. Calls: Element. Needs: the open turn.
        """
        t = self._turn(m.turn_id)
        if t is None or t.screen_changed:  # an app opened since: keep its screen text
            return
        t.screen_words = [Element(id=OCR_ID_BASE + i, role="AXStaticText", frame=tuple(it.frame), title=it.text)  # type: ignore[arg-type]
                         for i, it in enumerate(m.items) if it.text.strip() and len(it.frame) == 4]

    async def on_stroke(self, m: P.TurnStroke) -> None:
        """turn.stroke: remember the user's point/circle, and start reading its crop (image 2) now.

        The shell sends a stroke 0.32 s after the mouse stops, usually while the user is still talking.
        Its crop used to be read only after release, which put 2 to 5 s of prefill between the end of
        speech and the first word of every circled turn (median 4.8 s after the transcript and the
        screenshot were ready, against 0.45 s without a circle; metrics, 2026-11-25).

        Calls: _read_stroke_crop (background). Needs: the open turn.
        """
        t = self._turn(m.turn_id)
        if t is not None:
            t.strokes.append(m)
            if t.mode == "talk":
                t.crop_task = asyncio.create_task(self._read_stroke_crop(t))

    async def _read_stroke_crop(self, t: Turn) -> None:
        """Put the latest stroke's text and crop right after the screenshot and prefill them, then the
        screen line that follows in the final prompt. A crop read for an earlier stroke is replaced. Waits
        for the screenshot's own prefill (the crop goes after it). No-op if the crop is already in.

        Calls: _stroke_parts, engine.rollback / extend / prefill_ahead. Needs: the screenshot ingested
            and marked (t.l3_mark; engines without fork read the crop at release instead).
        """
        async with t.crop_lock:
            if t.shot_task is not None:
                try:
                    await t.shot_task
                except Exception:  # noqa: BLE001
                    return
            n = len(t.strokes)
            if (n == 0 or n == t.crop_for or t.cancelled or t.full_image is None or t.geom is None
                    or t.l3_mark is None):
                return
            parts = await asyncio.to_thread(self._stroke_parts, t)
            if not parts:
                return
            async with self._conv_lock:
                if t.cancelled or t.finished or t.skip_screen:
                    return
                t.prefilling = True
                try:
                    if t.crop_for:  # an earlier stroke's crop is in: back to just after the screenshot
                        await self.conv_engine.rollback(self.conv, t.l3_mark)
                    await self.conv_engine.extend(self.conv, Fragment(open_parts=parts))
                    t.crop_for = n
                    t.mark("t_crop_done")
                    if (t.screen_text and isinstance(parts[-1], ImagePart) and hasattr(self.conv_engine, "prefill_ahead")
                            and not t.cancelled):
                        await self.conv_engine.prefill_ahead(self.conv, [TextPart("\n" + t.screen_text)])
                finally:
                    t.prefilling = False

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

        Before the reply starts (keys let go, transcript or screenshot not ready yet, the spinner showing)
        nothing is "replying" yet: that turn is dropped instead, and _reply stops at its next step.

        Calls: _abandon, SpeechPipeline.cancel, AudioPlayer.clear, engine.cancel, send(OverlayClear), status.
        Needs: an interrupt message (Esc / new chord) or a new turn.begin.
        """
        t = self.turn
        if (t is not None and t is not self.replying and not t.finished
                and t.gen_task is not None and not t.gen_task.done()):
            await self._abandon(t)  # let go, still thinking; sends idle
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
        # A cancelled speech pipeline never reports done, so wake the reply here; and stop its grounding
        # and zoom work, whose points would be cleared anyway. Without this a reply interrupted while
        # speaking held the next turn for the full 3 s below, and committed its history minutes later.
        if r.speech_done is not None:
            r.speech_done.set()
        for task in r.model_work:
            task.cancel()
        self.mm.player.clear()
        if self.conv_engine and self.conv:
            await self.conv_engine.cancel(self.conv)
        if r.act_run is not None and not r.act_run.done():  # clicking or typing for them: no further step
            if self.act_engine is not None and self.act_conv is not None:
                await self.act_engine.cancel(self.act_conv)
            r.act_run.cancel()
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

    async def drop(self) -> None:
        """A turn that was still being spoken when the connection broke will never end: close it. Calls: _abandon."""
        if self.turn is not None and not self.turn.finished:
            await self._abandon(self.turn)

    async def on_drive_killed(self, reason: str) -> None:
        """drive.killed: the user moved the mouse or pressed Esc while Clack was doing something. Stop, and say so.
        Calls: interrupt, Brain.speak. Needs: the reply's ActLoop."""
        r = self.replying
        if r is None or r.act is None:
            return
        r.act.driving = False  # the shell has already turned drive mode off
        await self.interrupt("drive_killed", quiet=True)
        await self.status("idle")
        await self.b.speak("Okay, you've got it.")

    async def _abandon(self, t: Turn) -> None:
        """Cancel quietly: no reply, nothing added to history. A screenshot, crop or screen line of this
        turn still being read is stopped (at the next chunk), so the next turn does not wait for it.

        Calls: engine.cancel, STT session cancel / aclose, status. Needs: nothing else.
        """
        t.cancelled = True
        t.finished = True
        t.let_go()
        if t.actions is not None:
            t.actions.cancel()
        if t.prefilling and self.conv_engine is not None and self.conv is not None:
            await self.conv_engine.cancel(self.conv)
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
            await self.send(P.ErrorMsg(code="turn_failed", message=self._why(exc), turn_id=t.id))
            await self.status("error", "Something went wrong")
        finally:
            t.let_go()
            t.full_image = None  # screenshots live only for the turn
            if self.replying is t:  # an error mid-reply must not leave the turn "speaking" forever
                self.replying = None
            # nor an error before the reply leave it open: `busy` stayed true until the next turn, holding
            # back daily summaries and agent work
            t.finished = True

    @staticmethod
    def _why(exc: Exception) -> str:
        """An error as a sentence: what happened and what to do. The exception itself is for the log. Calls: nothing."""
        s = str(exc).lower()
        if "still loading" in s:
            return "Clack's models are still loading. Try again in a moment."
        if isinstance(exc, MemoryError) or "metal" in s or "allocat" in s or "insufficient memory" in s:
            return "Your Mac is short of memory, so Clack couldn't answer. Close some apps and ask again."
        if isinstance(exc, OSError) and getattr(exc, "errno", None) == 28:
            return "Your disk is full, so Clack couldn't finish that. Free up some space and ask again."
        return "Something went wrong inside Clack, so I couldn't answer. Please ask again."

    async def _transcript(self, t: Turn) -> str | None:
        """The user's words: typed text, a synthetic part-click question, or the final STT result.

        Calls: SceneManager.open_scene / part_name, STT finalize, Brain.save_debug_audio (debug).
        Needs: nothing else.
        """
        if t.mode == "type":
            return t.text.strip()
        if t.scene_click is not None and self.b.diagrams.owns(t.scene_click[0]):
            sid, box = t.scene_click
            name = self.b.diagrams.box_name(sid, box) or box
            return (f"[user clicked a box in your diagram] {name} in \"{self.b.diagrams.title(sid)}\". "
                    "What is this step and how does it connect to the rest?")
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
        """Decide what the turn is (voice answer, new chat, empty) and build the final prompt.

        Calls: _transcript, new_chat, _say_line, engine.extend, _ax_prompt_lines, _stroke_parts,
            SceneManager.open_scene_line, builder.user_said, _generate.
        Needs: the prepared conversation and (usually) the ingested screenshot.

        Esc or a new chord while this waits drops the turn (interrupt -> _abandon sets t.cancelled), so it
        stops after every wait: before, the reply was generated and spoken anyway.
        """
        if t.cancelled:
            return
        # Busy from the moment the user lets go: the cursor's spinner covers transcribing too.
        await self.status("thinking")
        user_text = await self._transcript(t)
        if t.cancelled:
            return
        is_stroke = bool(t.strokes)
        if t.mode == "talk" and (not user_text or len(user_text.split()) < 2) and not is_stroke:
            log.info("empty or too short transcript (%d characters), cancelling quietly", len(user_text or ""))
            await self._abandon(t)
            return
        if t.mode == "type" and not user_text:
            await self._abandon(t)
            return
        t.transcript = user_text or ""
        if t.mode in ("talk", "type") and self.settings("actions.enabled", True):
            # Read what the question asks for now (calendar, reminders: milliseconds, no model), so it is
            # there when the reply asks for it with [LOOKUP].
            t.actions = A.TurnActions(self, t)
            if intent.called_off(t.transcript):
                t.skip_screen = True
            else:
                goal = self._answer_to_question(t.transcript)
                t.direct = None if goal else await self._direct_op(t)
                if t.cancelled:
                    return
                if t.direct is not None:
                    t.actions.doing = True
                elif goal:  # they answered what the last task ended with: go on with it
                    t.transcript, t.actions.doing = goal, True
                else:
                    t.actions.plan(t.transcript)
                    if not t.actions.without_model:
                        await self._route(t)
                        if t.cancelled:
                            return
            if t.actions.without_model or t.actions.doing or t.skip_screen:
                # The answer comes from the data, or from reading the screen as text (act.py): stop reading the
                # screenshot (it can take seconds more after a short question) and leave it out. Also when the
                # mouse moved while they talked: that stroke has nothing to do with "what do I have today?".
                t.skip_screen = True
                t.metrics["screen_skipped"] = True
                if t.prefilling and self.conv_engine is not None and self.conv is not None:
                    await self.conv_engine.cancel(self.conv)
        t.let_go()
        if t.mode in ("talk",):
            await self.send(P.SttFinal(turn_id=t.id, text=t.transcript))
        if t.actions is not None and intent.called_off(t.transcript):
            await self._say_line(t, "Okay.")
            return
        if t.transcript.lower().strip(" .!?") in NEW_CHAT_PHRASES:
            await self.new_chat()
            if t.cancelled:
                return
            await self._say_line(t, "Okay, starting fresh.")
            return
        if t.direct is not None:
            await self._direct(t)
            return
        if t.actions is not None and t.actions.doing:
            await self._act(t)
            return
        if t.prep_task:
            await t.prep_task
        if t.cancelled:
            return
        if t.mode == "part_click" and t.model_image is None and self.last_screenshot:
            ts, img, geom, app, win = self.last_screenshot
            if time.monotonic() - ts < PART_CLICK_SCREENSHOT_MAX_AGE_S:
                t.model_image, t.geom = img, geom
                t.l3 = [img]
                t.screen_text = builder.screen_line(app, win, int(geom.image.w), int(geom.image.h))
                async with self._conv_lock:
                    if t.cancelled:
                        return
                    await self.conv_engine.extend(self.conv, Fragment(open_parts=t.l3))
        if t.shot_task is not None:
            try:
                await t.shot_task
            except Exception:  # noqa: BLE001
                log.exception("screenshot ingest failed")
        if t.cancelled:
            return
        if t.skip_screen:
            async with self._conv_lock:  # back to the history: this turn's message is only the words
                await self.conv_engine.rollback(self.conv, self.l2_mark)
            t.l3 = []
            await self._generate(t, [TextPart(builder.user_said(t.transcript))])
            return
        if not t.l3:
            # no screenshot (capture failed or typed turn without one): text-only turn
            app, window = t.begin.frontmost_app.name, t.begin.window_title
            t.l3 = [TextPart(f"[screen] App: {app or 'unknown'} | Window: {window} | no screenshot available\n")]
            async with self._conv_lock:
                if t.cancelled:
                    return
                await self.conv_engine.extend(self.conv, Fragment(open_parts=t.l3))
        final: list = []
        if t.screen_text:
            final.append(TextPart("\n" + t.screen_text))
        if self.settings("pointing.ax_in_prompt", False):
            ax_txt = self._ax_prompt_lines(t)
            if ax_txt:
                final.append(TextPart(ax_txt))
        if t.strokes and t.full_image is not None and t.geom is not None:
            if t.l3_mark is not None:
                # usually read while the user was talking (on_stroke); this only waits for it, or reads
                # a stroke that came in at release
                await self._read_stroke_crop(t)
            else:
                crop_parts = await asyncio.to_thread(self._stroke_parts, t)
                if crop_parts:
                    async with self._conv_lock:
                        if t.cancelled:
                            return
                        await self.conv_engine.extend(self.conv, Fragment(open_parts=crop_parts))
        if t.cancelled:  # the last wait is over; from _generate on, interrupt() stops the reply itself
            return
        scene_txt = self.b.scenes.open_scene_line()
        if scene_txt:
            final.append(TextPart(scene_txt))
        diagram_txt = self.b.diagrams.open_line()
        if diagram_txt:
            final.append(TextPart(diagram_txt))
        final.append(TextPart(builder.user_said(t.transcript)))
        await self._generate(t, final)

    def _stroke_parts(self, t: Turn) -> list:
        """Text + zoomed crop (image 2) describing the user's last point or circle. A big circle gets the
        text only (vision.images.circle_crop: the crop would be no sharper than image 1).

        Calls: vision.coords display_to_full / display_point_to_model,
            vision.images.crop_image / circle_crop, builder.stroke_text, ImagePart.from_pil.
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
            crop = circle_crop(full, (x1f, y1f, x2f, y2f), g.image.w, outline_f=outline)
            a = C.display_point_to_model(bbox_d[0], bbox_d[1], g)
            b = C.display_point_to_model(bbox_d[2], bbox_d[3], g)
            txt = builder.stroke_text(s.kind, (a[0], a[1], b[0], b[1]), None, g.coord_format, with_crop=crop is not None)
            t.metrics["stroke_crop"] = crop is not None
            if crop is None:  # a big circle: image 1 already shows it as sharply as a crop would
                return [TextPart(txt)]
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
        except asyncio.TimeoutError:  # the line is on the screen; that its sound never ended is no error to show, as after other replies
            pass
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
                synth = sp.synth_times.get(0)
                if synth is not None:  # where the time between the first sentence and its audio goes
                    t.metrics["t_tts0_asked"] = round(synth[0] * 1000 - t.t0, 1)
                    t.metrics["t_tts0_done"] = round(synth[1] * 1000 - t.t0, 1)
                spawn(self.status("speaking"))
            t.sentence_started(idx)
            marks, dur = sp.timings.get(idx, (None, None))
            spawn(self.send(P.SpeechSentenceStart(turn_id=t.id, idx=idx, word_ms=marks, duration_ms=dur)))

        def on_done() -> None:
            """All speech finished: mark it and send speech.done. Calls: _speech_done."""
            t.reply_complete = True
            t.mark("t_done")
            t.sentence_started(SPEECH_DONE_IDX)
            spawn(self._speech_done(t))
            loop.call_soon(done.set)

        def on_error(message: str) -> None:
            """Audio output failed: tell the shell. Calls: send(ErrorMsg)."""
            spawn(self.send(P.ErrorMsg(code="audio_output", message=message, turn_id=t.id)))

        sp = SpeechPipeline(tts, self.mm.player if tts else None, on_start, on_done,
                            voice=self.settings("voice.voice"), speed=float(self.settings("voice.speed", 1.0)),
                            on_error=on_error)
        t.speech = sp
        t.speech_done = done
        return sp

    async def _speech_done(self, t: Turn) -> None:
        """Send speech.done and go idle unless a newer turn is active. Calls: send, status. Needs: nothing."""
        await self.send(P.SpeechDone(turn_id=t.id))
        if self.turn is t or self.turn is None or self.turn.finished:
            await self.status("idle")

    async def _route(self, t: Turn) -> None:
        """Do it, or talk about it? Sets t.actions.doing, and the goal (t.goal) when it is to be done.
        Calls: intent.route / corrected / order_part. Needs: the talk model for unclear words."""
        engine = getattr(self.mm, "engine", None)
        if t.hold is None and not intent.quick_route(t.transcript) and t.prefilling and self.conv_engine is not None and self.conv is not None:
            # The model decides in 0.3 s, but each of its steps would wait for a 0.7 s piece of the screenshot
            # still being read. The read stops where it is and goes on from there if this is a question.
            t.hold = asyncio.Event()
            await self.conv_engine.cancel(self.conv)
        try:
            t.actions.doing = await intent.route(t.transcript, engine("talk") if engine else None) == "do"
            t.skip_screen = t.actions.doing
        finally:
            t.let_go()
        if t.actions.doing:
            before = self.last_task[1] if self.last_task and time.monotonic() - self.last_task[0] < CORRECTION_S else ""
            t.goal = intent.corrected(t.transcript, before) or intent.order_part(t.transcript)
        log.info("route: %s", "do" if t.actions.doing else "talk")

    def _answer_to_question(self, text: str) -> str:
        """The goal to go on with when a task ended with a question ("Which account?") and this answers it, else "".
        A new question or order of its own is not an answer. Calls: intent. Needs: self.asked (_act)."""
        asked, self.asked = self.asked, None
        if asked is None or time.monotonic() - asked[0] > ASK_ANSWER_S or intent.is_question(text) or A.intent(text) is not None:
            return ""
        if len(text.split()) > 4 and intent.is_order(text):
            return ""
        return f"{asked[1]} (you asked: {asked[2]} They said: {text})"

    async def _direct_op(self, t: Turn) -> direct.Op | None:
        """What macOS can do itself, from the words: the answer to "which one?", "undo that", or a new command. The model is only asked to
        copy fields out of words that name such a command and do not come apart. Calls: direct.choose / parse / unclear / fill."""
        which, self.which = self.which, None
        if which is not None and time.monotonic() - which[0] < ASK_ANSWER_S:
            n = direct.choose(t.transcript, which[1].choices)
            if n is not None:
                return direct.Op(which[1].op.op, {**which[1].op.args, "key": n, "choices": which[1].choices})
        op = direct.parse(t.transcript, front=t.begin.frontmost_app.name)
        if op is not None and op.op == "undo":
            if self.undo is None or time.monotonic() - self.undo[0] > UNDO_S:
                return None  # nothing of Clack's to undo: the app's own Undo, on the screen
            (_, u), self.undo = self.undo, None
            return direct.Op("undo", {"op": u.op, "args": u.args})
        if op is None and direct.unclear(t.transcript, t.begin.frontmost_app.name) is not None:
            engine = getattr(self.mm, "engine", None)
            if t.prefilling and self.conv_engine is not None and self.conv is not None:  # as in _route: not behind the screenshot
                await self.conv_engine.cancel(self.conv)
            op = await direct.fill(t.transcript, engine("talk") if engine else None, front=t.begin.frontmost_app.name)
        return op

    async def _direct(self, t: Turn) -> None:
        """Do a direct action and say how it went, from what was read back. If there is no direct way after all, the act loop does it
        on the screen. Calls: direct.run, actions.permission, _speech, send(AssistantSentence), _act, _finish. Needs: a connected shell."""
        self.replying = t
        t.metrics["direct"] = t.direct.op
        done = asyncio.Event()
        speech, n = self._speech(t, done), [0]

        async def say(text: str) -> None:
            """Speak a line. Calls: send(AssistantSentence), SpeechPipeline.say."""
            if t.interrupted or not text:
                return
            t.said.append(text)
            await self.send(P.AssistantSentence(turn_id=t.id, idx=n[0], text=text))
            speech.say(n[0], text)
            n[0] += 1

        async def permit(risk) -> bool:
            return await A.permission(self.b.requests, self.send, say, risk) in ("once", "always")

        out = direct.Done("Sorry, something went wrong while I was doing that. Please check before asking again.")
        try:
            t.act_run = asyncio.create_task(direct.run(t.direct, self.b.requests.ask, permit))
            out = await t.act_run
        except asyncio.CancelledError:
            if not t.interrupted:
                raise
        except Exception:  # noqa: BLE001
            log.exception("direct action failed")
        t.mark("t_direct_done")
        if out.screen and not t.interrupted:
            t.metrics["direct_to_screen"] = True
            await self._act(t, speech, done, n[0])
            return
        await say(out.say)
        if out.ok:
            self.last_task = (time.monotonic(), intent.clean(t.transcript))
            self.undo = (time.monotonic(), out.undo) if out.undo is not None else None
            t.seen = f"Did on the Mac: {out.say}"[:400]
        elif out.choices:
            self.which = (time.monotonic(), out)
        t.full_text = " ".join(t.said)
        t.tags_log.append({"name": "DIRECT", "args": t.direct.op})
        t.metrics.update(direct_ok=out.ok)
        t.mark("t_gen_done")
        if not t.interrupted:
            speech.end()
            try:
                await asyncio.wait_for(done.wait(), timeout=60)
            except asyncio.TimeoutError:
                pass
        await self._finish(t, None, self.mm.spec("talk"))

    async def _act(self, t: Turn, speech: SpeechPipeline | None = None, done: asyncio.Event | None = None,
                   idx: int = 0) -> None:
        """Do what they asked on the Mac (act.ActLoop), speaking what is really done, then finish the turn.
        speech, done, idx: the reply already under way when a talk reply turned out to be an order.

        Calls: ensure_act, ActLoop.run, _speech, send(AssistantSentence), _finish.
        Needs: the talk engine and a connected shell.
        """
        self.replying = t
        t.metrics["act"] = True
        done = done or asyncio.Event()
        speech = speech or self._speech(t, done)
        n = [idx]

        async def say(text: str, soft: bool = False) -> None:
            """Speak a line now; a soft one ("Appearance.") only if everything before it has started, so Clack
            never talks about steps long past. Calls: send(AssistantSentence), SpeechPipeline.say."""
            if t.interrupted or not text or (soft and t.spoken_idx < n[0] - 1):
                return
            if n[0] == 0:
                t.mark("t_first_sentence")
            t.said.append(text)
            await self.send(P.AssistantSentence(turn_id=t.id, idx=n[0], text=text))
            speech.say(n[0], text)
            n[0] += 1

        loop = t.act = act.ActLoop(
            goal=t.goal or intent.clean(t.transcript) or t.transcript, said=intent.clean(t.transcript) if t.goal == intent.order_part(t.transcript) else t.goal, requests=self.b.requests, send=self.send, say=say,
            stopped=lambda: t.interrupted, turn_id=t.id, display_id=t.display_id, window=t.begin.window_title,
            routines=self._routines(), recent=self._last_exchange(), pointed=tuple(t.strokes[-1].bbox) if t.strokes else None)
        try:
            await self.ensure_act()
            if t.peek_task is not None:
                await t.peek_task  # reading the screen: what it has read is not read again
            if t.ahead is not None:
                loop.screen, loop.ahead = t.ahead
            t.act_run = asyncio.create_task(loop.run(self.act_engine, self.act_conv, self.act_base,
                                                     act.act_params(self.mm.sampling("talk"))))
            await t.act_run
        except asyncio.CancelledError:
            if not t.interrupted:
                raise
        except Exception:  # noqa: BLE001
            log.exception("act loop failed")
            await say("Sorry, something went wrong while I was doing that.")
        self.last_task = (time.monotonic(), loop.goal.split(" (this corrects", 1)[0])
        if loop.asked:
            self.asked = (time.monotonic(), loop.goal, loop.asked)
        t.full_text = " ".join(t.said)
        t.tags_log += [dict(zip(("name", "args"), x.split(":", 1))) for x in loop.trail]
        if loop.done_log:
            t.seen = f"Did on the Mac: {'; '.join(loop.done_log[-8:])}"[:400]
        t.metrics.update(act_steps=loop.steps, act_worked=loop.worked, act_failed=loop.failed, act_model_s=loop.times,
                         **{f"act_{k}_s": round(v, 2) for k, v in loop.spent.items()})
        t.mark("t_gen_done")
        if not t.interrupted:
            speech.end()
            try:
                await asyncio.wait_for(done.wait(), timeout=60)
            except asyncio.TimeoutError:
                pass
        await self._finish(t, None, self.mm.spec("talk"))

    def _routines(self) -> routines.Routines:
        """What worked before, from the data folder. Calls: routines.Routines."""
        if self.routines is None:
            self.routines = routines.Routines(app_support_dir() / "routines.json")
        return self.routines

    def _last_exchange(self) -> str:
        """The last thing said to and by Clack, short, so "that one" and "do it again" mean something to the act
        loop. Calls: nothing. Needs: the history."""
        if not self.history or time.monotonic() - self.last_activity > 300:
            return ""
        h = self.history[-1]
        return f'user: "{h.user[:160]}" Clack: "{h.assistant[:200]}"'

    async def _generate(self, t: Turn, final: list) -> None:
        """Stream the reply: parse tags, chunk sentences into speech, queue overlays per sentence.

        Visual tags are grounded and snapped in background tasks; every overlay waits
        for its sentence (idx) to start. Tags after all text attach to the last sentence.

        Calls: engine.generate, TagParser, SentenceChunker, sanitize_for_speech,
            _speech, Pointing.overlays, _draft, SceneManager.start / focus_msg, send, _finish.
        Needs: the conversation prepared by _reply and talk sampling from the ModelManager.
        """
        eng, conv = self.conv_engine, self.conv
        self.replying = t
        spec = self.mm.spec("talk")
        params = GenParams.from_sampling(self.mm.sampling("talk"), max_tokens=800)
        parser = TagParser()
        chunker = SentenceChunker()
        labels = InlineLabels()
        done = asyncio.Event()
        speech = self._speech(t, done)
        pending: list[tuple[int, Any]] = []  # (idx, message or task returning messages)
        visual_tasks: list[asyncio.Task] = []
        final_last: list[int | None] = [None]
        n_visual = 0
        pointed: set[int] = set()  # sentences that already have a POINT (sentence_for_tag)
        last_pointed: list[tuple[int, str] | None] = [None]  # (sentence, label) of the latest POINT
        chunks_emitted = 0
        last_chunk: list = [None]  # (idx, text) of the most recent chunk
        tagged: set[int] = set()  # sentences with a visual tag or [FOCUS] of the model's (auto-points skip them)
        auto_due: list[tuple[int, str] | None] = [None]  # the last sentence, until the model has moved past it
        auto_used: set[str] = set()  # on-screen labels already auto-pointed at in this reply
        n_auto = 0
        auto_on = t.mode in ("talk", "type") and t.geom is not None and bool(t.screen_words or t.ax)
        # The question itself is about the screen when it names on-screen text ("what does the expansion
        # valve do?") or points with its words ("what is this?", "explain these").
        asked_about_screen = auto_on and bool(
            ASKED_DEICTIC.search(t.transcript or "") or SCREEN_TALK.search(t.transcript or "")
            or named_element(t.transcript or "", t.screen_words + t.ax) is not None)
        stroke_box = tuple(t.strokes[-1].bbox) if t.strokes else None
        on_screen_only = (t.geom is not None and t.mode in ("talk", "type") and not ASKS_FOR_DIAGRAM.search(t.transcript or "")
                          and (stroke_box is not None or bool(REFERS_TO_VISUAL.search(t.transcript or ""))))
        can_act = t.actions is not None and t.mode in ("talk", "type")
        to_act = [False]  # the model claimed (or refused) an action: do it for real
        dropped_diagram = [False]  # this reply's [DIAGRAM] was dropped: its [FOCUS] steps point on screen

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
                        await send_msgs(task_msgs(item))
                    else:  # still grounding: send as soon as it is ready
                        item.add_done_callback(lambda f: spawn(send_msgs(task_msgs(f))))
                else:
                    await send_msgs([item])
            pending = keep

        async def emit_chunk(c) -> None:
            """Send a sentence caption, queue it for speech, release its overlays.

            Calls: sanitize_for_speech, send(AssistantSentence), SpeechPipeline.say, release.
            """
            nonlocal chunks_emitted
            text = sanitize_for_speech(c.text)
            if on_screen_only and DIAGRAM_ANNOUNCEMENT.match(text.strip()):
                text = ""  # "Here's a quick diagram." with no diagram coming: say nothing, keep the index
            if can_act and not t.screen_changed:
                # A talk reply cannot click or type. One that says it does ("I'm opening Safari now."), or that it
                # can't when Clack can, is never spoken: an order is really done instead (below, _act).
                if intent.may_be_order(t.transcript) and (intent.claims_action(text) or intent.refuses(text)):
                    if len(" ".join(t.said).split()) <= 4:
                        to_act[0] = True
                        return
                    text = ""
                elif intent.claims_action(text, order=False):
                    text = ""
            if chunks_emitted == 0:
                t.mark("t_first_sentence")
            chunks_emitted += 1
            await auto_point()  # two sentences in one piece: the earlier one is over
            last_chunk[0] = (c.idx, text)
            t.said.append(text)
            await self.send(P.AssistantSentence(turn_id=t.id, idx=c.idx, text=text))
            speech.say(c.idx, text)
            await release(c.idx)
            auto_due[0] = (c.idx, text)

        async def auto_point() -> None:
            """The sentence in auto_due is over, and so are any tags the model writes after it. If it got no
            visual tag, the reply is about the screen and the sentence names on-screen text, point at that text.
            About the screen: the user circled or pointed, the question names on-screen text or says
            "this" / "here", the model has pointed in this reply, or the reply talks about the screen (SCREEN_TALK). Never in a reply that draws a diagram (the cursor is on it).

            Calls: pointing.named_element, send_msgs. Needs: the turn's OCR lines and AX elements.
            """
            nonlocal n_auto
            due, auto_due[0] = auto_due[0], None
            if due is None or not (auto_on or t.screen_changed):
                return
            idx, text = due
            if (idx in tagged or t.diagram_id or t.spoken_idx > idx or n_visual + n_auto >= MAX_VISUAL_TAGS
                    or not (t.strokes or n_visual or asked_about_screen or t.screen_changed
                            or SCREEN_TALK.search(" ".join(t.said)))):
                return
            skip = set(auto_used)
            if last_pointed[0] is not None:
                skip.add(words_key(last_pointed[0][1]))  # the buddy is there already
            # After an [OPEN]: the calendar or reminder items the reply names first, then any screen text.
            hit = A.anchor_for(text, t.anchors, skip) if t.anchors else None
            if hit is None:
                hit = named_element(text, t.screen_words + t.ax, skip, None if t.screen_changed else stroke_box)
            if hit is None:
                return
            el, key = hit
            n_auto += 1
            auto_used.add(key)
            last_pointed[0] = (idx, el.title.strip().lower())
            t.last_point = el.center
            t.tags_log.append({"name": "AUTO_POINT", "args": el.title})
            t.metrics["points_auto"] = t.metrics.get("points_auto", 0) + 1
            await send_msgs([P.OverlayPoint(turn_id=t.id, idx=idx, display_id=t.display_id, x=el.center[0],
                                            y=el.center[1], label=el.title, snapped=True)])

        async def say(text: str) -> None:
            """Add spoken text and emit the sentences it completes. Calls: SentenceChunker.push, emit_chunk."""
            for c in chunker.push(text):
                await emit_chunk(c)

        async def handle(ev) -> None:
            """Handle one parser event: text -> sentences, [TYPE] -> draft, tags -> overlays / diagrams / memory / 3D / steps on the Mac.
            A labelled visual tag that stands in for the words has its label spoken (InlineLabels).

            Calls: say, InlineLabels, _draft, parse_tag, sentence_for_tag, _tag_label, Pointing.overlays,
                SceneManager.start / focus_msg, DiagramManager.build / show_msg / focus_msg.
            """
            nonlocal n_visual
            if isinstance(ev, Text):
                if ev.text.strip():
                    await auto_point()  # the next sentence has begun, so the last one has all its tags
                await say(labels.text(ev.text))
            elif isinstance(ev, TypeBlock):
                await say(labels.flush())
                await self._draft(t, ev.text)
            elif isinstance(ev, Tag):
                p = parse_tag(ev)
                t.tags_log.append({"name": ev.name, "args": ev.args})
                if p is None:
                    return
                if p.name == "FOCUS" and dropped_diagram[0] and p.label:
                    p = self._focus_on_screen(t, p, stroke_box)
                if p.name in LABEL_TAGS:
                    await say(labels.flush())  # an earlier tag's label is settled before this one's sentence is chosen
                idx = sentence_for_tag(chunker.pending_idx, last_chunk[0], chunker.buf, p.name, p.label, pointed)
                if p.name in LABEL_TAGS:
                    before = chunker.buf if chunker.buf.strip() else (last_chunk[0][1] if last_chunk[0] else "")
                    await say(labels.tag(self._tag_label(t, p), before))
                if p.name in VISUAL_TAGS and t.screen_changed:
                    # The reply opened an app: image 1 no longer shows the screen. Items are pointed at by name.
                    t.metrics["stale_tags"] = t.metrics.get("stale_tags", 0) + 1
                    return
                if p.name in VISUAL_TAGS:
                    if p.name == "POINT":
                        key = p.label.strip().lower()
                        if key and last_pointed[0] is not None and last_pointed[0][1] == key and idx - last_pointed[0][0] <= 1:
                            return  # the same part again (tag before and after its words): the buddy is there already
                        last_pointed[0] = (idx, key)
                    n_visual += 1
                    if n_visual > MAX_VISUAL_TAGS:
                        return
                    if p.name == "POINT":
                        pointed.add(idx)
                    tagged.add(idx)
                    task = asyncio.create_task(self.pointing.overlays(t, p, idx, len(t.tags_log) - 1))
                    visual_tasks.append(task)
                    t.model_work.append(task)
                    pending.append((idx, task))
                elif p.name == "CARD":
                    # Not shown: a note card only repeated what the reply says and the captions show
                    # (owner, 2026-11-25). Only a diagram opens a panel. The prompt no longer offers
                    # [CARD]; one written anyway (earlier turns in the history have them) is dropped.
                    t.metrics["cards_dropped"] = t.metrics.get("cards_dropped", 0) + 1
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
                elif p.name in ("DIAGRAM", "MAP") and on_screen_only:
                    dropped_diagram[0] = True
                    t.metrics["diagrams_dropped"] = t.metrics.get("diagrams_dropped", 0) + 1
                elif p.name in ("DIAGRAM", "MAP"):
                    # laid out right here, no model call. It belongs to the sentence that announces it
                    # ("Here's a quick diagram."), which is spoken while the tag is still being written,
                    # so it appears as that is said; else to the next sentence.
                    if last_chunk[0] is not None and not chunker.buf.strip() and ANNOUNCES_DIAGRAM.search(last_chunk[0][1]):
                        idx = last_chunk[0][0]
                    d = self.b.diagrams.build(p.text, detailed=p.name == "MAP")
                    if d is not None:
                        t.diagram_id = d.id
                        pending.append((idx, self.b.diagrams.show_msg(d, t.id, idx)))
                        t.metrics["diagram_boxes"] = len(d.spec.nodes)
                elif p.name == "FOCUS":
                    msg = self.b.diagrams.focus_msg(p.text, t.id, idx)
                    if msg is not None:
                        pointed.add(idx)
                        tagged.add(idx)
                        pending.append((idx, msg))
                elif p.name in act.STEP_TAGS and can_act:
                    # Nobody asked for this: words on the screen can suggest an [OPEN:https://...]. If they did ask
                    # for something, the act loop does it, with its own look at the screen and its own guard.
                    log.info("talk reply wrote [%s], not done here", p.name)
                    if intent.may_be_order(t.transcript) and not t.said:
                        to_act[0] = True
                elif p.name == "LOOKUP" and t.actions is not None and hops < A.MAX_HOPS and t.actions.is_new(p.text):
                    t.mark("t_lookup")
                    lookup[0] = (p.text, ev.raw)  # the loop below stops the reply here, goes on with the result

        gen_stats = None
        lookup: list[tuple[str, str] | None] = [None]  # (argument, raw) of a [LOOKUP] just written
        hops = 0
        step_start = 0  # where this step's text starts in t.full_text (each step is its own assistant message)
        frag = Fragment(open_parts=final)
        canned = t.actions.canned() if t.actions is not None else None
        retried = False  # a step after a [LOOKUP] that said nothing is asked once more
        said_before = 0
        if canned is not None:
            # A plain question about the calendar or reminders: Clack starts the reply itself ("Let me check your
            # calendar."), said now, and the model's first step is the answer from the data (actions.canned).
            said, written, arg = canned
            t.metrics["canned"] = True
            t.full_text = written
            t.tags_log += [{"name": e.name, "args": e.args} for e in parse_all(written) if isinstance(e, Tag)]
            await say(said)
            if arg:
                lookup[0] = (arg, f"[LOOKUP:{arg}]")
        try:
            try:
                while True:
                    if canned is not None:
                        canned = None  # nothing to generate before the read: straight to it
                        stream = None
                    else:
                        stream = eng.generate(conv, frag, params)
                    try:
                        async for piece in (stream if stream is not None else _no_pieces()):
                            t.mark("t_first_token")
                            if hops:
                                t.mark("t_resume_first_token")
                            t.full_text += piece
                            for ev in parser.feed(piece):
                                await handle(ev)
                                if lookup[0] is not None or to_act[0]:
                                    break  # what follows the tag was written without the result: dropped
                            if t.interrupted or lookup[0] is not None or to_act[0]:
                                break
                    finally:
                        if stream is not None and hasattr(stream, "aclose"):
                            await stream.aclose()  # frees the conversation's cache lock for the next step
                    if (hops and not retried and not t.interrupted and lookup[0] is None
                            and len(t.said) == said_before and not chunker.buf.strip()):
                        # The answer from the data said nothing (only [SEEN], or the tag again): the 9B did this in
                        # about 1 in 10 (quick_action_eval). Ask once more from the same prompt; sampling differs.
                        retried = True
                        t.metrics["resume_retried"] = True
                        frag = Fragment()
                        parser = TagParser()
                        continue
                    if t.interrupted or lookup[0] is None or to_act[0]:
                        break
                    (arg, raw), lookup[0] = lookup[0], None
                    hops += 1
                    # Say what is written so far ("Opening your calendar.") while the data is read: the chunker
                    # would hold a first sentence this short until more text came, after the read.
                    await say(labels.flush())
                    for c in chunker.flush():
                        await emit_chunk(c)
                    if gen_stats is None and stream is not None:
                        gen_stats = conv.last_stats  # the turn's metrics keep the first step's prompt read
                    frag = await self._lookup_step(t, arg, raw, step_start, user_parts=final if hops == 1 and
                                                   t.metrics.get("canned") else None)
                    if frag is None:  # interrupted while reading
                        break
                    step_start = len(t.full_text)
                    said_before = len(t.said)
                    parser = TagParser()  # the old one may still hold text written past the tag
            except GenerationCancelled:
                # Cancelled while the prompt was still being read, before the first word (Esc or a new chord at
                # the last moment): an interrupt like any other. It used to reach _run_reply as an error and
                # show a red buddy with an empty error bubble.
                if not t.interrupted:  # interrupt() has already stopped the speech; nothing else should cancel
                    speech.cancel()
                t.interrupted = True
            if hops:
                t.metrics["hops"] = hops
                r = conv.last_stats
                if r is not None and r is not gen_stats:  # the step after a [LOOKUP]: what the result cost to read
                    t.metrics.update(resume_prefill_new=r.prefill_tokens_new, resume_prefill_cached=r.prefill_tokens_cached,
                                     resume_gen_tokens=r.gen_tokens)
            if gen_stats is None and t.metrics.get("t_first_token") is not None:  # the model ran in this reply
                gen_stats = conv.last_stats
        finally:
            if not t.interrupted and not to_act[0]:
                for ev in parser.finish():
                    await handle(ev)
                if t.actions is not None:
                    failed = await t.actions.failure_line()
                    if failed:
                        await say(" " + failed)
                await say(labels.flush())
                for c in chunker.flush():
                    await emit_chunk(c)
                if can_act and not any(t.said) and not pending and intent.may_be_order(t.transcript):
                    to_act[0] = True  # an order answered with nothing at all
            if not t.interrupted and not to_act[0]:
                await auto_point()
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
        if to_act[0] and not t.interrupted:
            t.metrics["claimed"] = True
            t.said = [x for x in t.said if x]
            await self._act(t, speech, done, chunker.next_idx if t.said else 0)
            return
        if not t.interrupted:
            try:
                await asyncio.wait_for(done.wait(), timeout=300)
            except asyncio.TimeoutError:
                pass
        if visual_tasks:
            await asyncio.gather(*visual_tasks, return_exceptions=True)
        await self._finish(t, gen_stats, spec)

    async def _lookup_step(self, t: Turn, arg: str, raw: str, start: int = 0,
                           user_parts: list | None = None) -> Fragment | None:
        """After a [LOOKUP]: read the data (usually read ahead at release), then the next step of the same reply:
        what this step wrote (from `start` in t.full_text) up to the tag, and the result as a tool response. Only
        those tokens are new to the model. None if the turn was interrupted while waiting.
        user_parts: a reply Clack started itself (canned) has not closed the user's message yet; these are its
        last parts (screen line, words), closed here in front of the reply's start.

        Calls: TurnActions.lookup, actions.tool_message. Needs: the turn's actions.
        """
        cut = t.full_text.rfind(raw, start)
        if cut >= 0:
            t.full_text = t.full_text[: cut + len(raw)]
        reading = asyncio.create_task(t.actions.lookup(arg))
        while not reading.done():
            await asyncio.wait({reading}, timeout=0.1)
            if t.interrupted:
                reading.cancel()
                return None
        t.mark("t_lookup_data")
        text = reading.result()
        msgs = [ChatMessage("assistant", t.full_text[start:]), A.tool_message(text)]
        if user_parts is not None:  # the screenshot stays read: only what follows it is new
            conv = self.conv
            msgs.insert(0, ChatMessage("user", list(conv.open_parts) + list(user_parts)))
            conv.open_parts = []
        return Fragment(messages=msgs)

    @staticmethod
    def _focus_on_screen(t: Turn, p, stroke_box) -> Any:
        """A [FOCUS:name] of a dropped diagram as a [POINT] at that name on the screenshot. Grounding finds
        it by name; until then (or if it cannot) the buddy goes to the middle of what the user circled
        (or of the screen).
        Calls: vision.coords.display_point_to_model, parse.tags.ParsedTag. Needs: the turn's geometry.
        """
        from .parse.tags import ParsedTag

        if stroke_box is not None:
            cx, cy = (stroke_box[0] + stroke_box[2]) / 2, (stroke_box[1] + stroke_box[3]) / 2
        else:  # "this diagram" without a circle: start from the middle of the screen
            cx, cy = t.geom.display.w / 2, t.geom.display.h / 2
        mx, my = C.display_point_to_model(cx, cy, t.geom)
        t.metrics["focus_to_point"] = t.metrics.get("focus_to_point", 0) + 1
        return ParsedTag(name="POINT", numbers=[mx, my], label=p.label, raw=p.raw)

    @staticmethod
    def _tag_label(t: Turn, p) -> str:
        """The words a visual tag stands for: its label, or for [POINT:#12] the element's title.
        Calls: nothing. Needs: the turn's AX elements.
        """
        if p.label or p.ax_ref is None:
            return p.label
        el = next((e for e in t.ax if e.id == p.ax_ref), None)
        return el.title if el else ""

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

    # ------------------------------------------------------------ finish
    async def _finish(self, t: Turn, stats, spec) -> None:
        """After the reply: queue the history commit, apply memory tags, log turn + metrics.

        Calls: strip_tags, builder.HistoryTurn, _commit_history (background),
            MemoryStore.remember / forget / log_screen / log_turn / log_metrics.
        Needs: generation stats from the engine.
        """
        t.finished = True
        if self.replying is t:
            self.replying = None
        if t.actions is not None:
            t.actions.cancel()
        spoken = " ".join(s for s in t.said if s) or strip_tags(t.full_text)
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
            except OSError:
                log.warning("a fact could not be saved")
                await self.send(P.ErrorMsg(code="save_failed", message="I couldn't save that to memory. Your disk may be full.", turn_id=t.id))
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
            "scene_id": t.scene_id, "diagram_id": t.diagram_id,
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

    def _history_user_text(self, t: Turn) -> str:
        """User text for history, noting a point/circle stroke. Calls: nothing. Needs: nothing."""
        s = t.transcript
        if t.strokes:
            k = t.strokes[-1].kind
            s = f"({'pointed at' if k == 'point' else 'circled'} something on screen) {s}"
        return s
