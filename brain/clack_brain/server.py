"""Brain WebSocket server (BUILD.md 4.4, 6).

One WebSocket at ws://127.0.0.1:<port>/ws with `Authorization: Bearer <token>`.
Text frames are JSON messages; binary frames are 20 ms PCM16 16 kHz mono audio
belonging to the currently open turn.

`Brain` is the hub that owns every subsystem (settings, memory, dictionary,
models, turns, dictation, scenes, summaries, agents) and routes each message
from the shell to the right one.

Calls: settings.Settings / app_support_dir, memory.store.MemoryStore,
    memory.summarize.DailySummarizer, dictation.vocab.Dictionary,
    dictation.flow.DictationFlow, runtime.ModelManager, turn.TurnOrchestrator,
    scene3d.manager.SceneManager, agents.loop.AgentManager (lazily), actions.ShellRequests (quick actions),
    mlx_worker.default_worker, protocol (parse and build messages), home_api.mount (Home page).
Needs: the token and port from __main__.py; the shell (shell/Clack/Bridge/
    BrainClient.swift) connecting to /ws with that token.
Used by: __main__.py (creates Brain and the app); every subsystem holds a
    reference to the Brain for send/speak and shared state.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from . import __version__, hub
from . import protocol as P
from .actions import ShellRequests
from .diagram.manager import DiagramManager
from .dictation.flow import DictationFlow
from .dictation.vocab import Dictionary
from .home_api import mount as mount_home
from .memory.store import MemoryStore
from .memory.summarize import DailySummarizer
from .mlx_worker import default_worker
from .runtime import ModelManager, ProfileSwitchRefused, load_error_text
from .scene3d.manager import SceneManager
from .settings import Settings, app_support_dir
from .tasks import spawn
from .turn import TurnOrchestrator

log = logging.getLogger(__name__)


class Brain:
    """Shared state and message routing for the whole brain process.

    Calls: every subsystem listed in the module docstring. Needs: the token.
    """

    def __init__(self, token: str, load_models: bool = True) -> None:
        """Create every subsystem (models load later, in `start`).

        Calls: app_support_dir, Settings, MemoryStore, Dictionary, default_worker,
            ModelManager, TurnOrchestrator, DictationFlow, SceneManager, DailySummarizer.
        Needs: the per-launch token; load_models=False for protocol tests (--no-models).
        """
        self.token = token
        self.port = 0
        self.root = app_support_dir()
        self.settings = Settings()
        self.memory = MemoryStore(self.root)
        self.dictionary = Dictionary(self.root / "dictionary.json")
        self.worker = default_worker()
        self.models = ModelManager(self.settings, self.worker, self._status, on_progress=self._send_progress)
        self.models.prefix_dir = self.root / "cache"
        self.turns = TurnOrchestrator(self)
        self.dictation = DictationFlow(self)
        self.scenes = SceneManager(self)
        self.diagrams = DiagramManager()
        self.summarizer = DailySummarizer(self)
        self.agents = None  # Phase 6, created on demand
        self.requests = ShellRequests(self.send)  # quick actions' action.request round trips (actions.py)
        self.ws: WebSocket | None = None
        self._send_lock = asyncio.Lock()
        self.displays: list[P.DisplayInfo] = []
        self.permissions = P.Permissions()
        self.load_models = load_models
        self._bg: list[asyncio.Task] = []
        self.state = "loading" if load_models else "idle"
        self.state_detail: str | None = None
        if not load_models:
            self.models.progress.ready = True  # nothing to get ready
        self.settings.on_change(self._on_setting)

    # ------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        """Start background work: model loading, the daily summarizer, agents if enabled.

        Calls: _load, DailySummarizer.run_forever, _ensure_agents. Needs: a running event loop.
        """
        if self.load_models:
            self._bg.append(asyncio.create_task(self._load()))
        self._bg.append(asyncio.create_task(self.summarizer.run_forever()))
        if self.settings.get("agents.enabled", False):
            self._ensure_agents()

    async def _load(self) -> None:
        """Load all models, open the first conversation, report idle (or the error).

        A failed download (offline, the Hub unreachable, the disk full) is tried again after 10 s,
        then up to every minute, so the first launch finishes by itself once the network or the
        space is back; load_all resumes where it stopped. Any other error stops here.
        Calls: ModelManager.load_all, TurnOrchestrator.ensure_conversation,
            StartupProgress.finish / fail, load_error_text, _status.
        Needs: network the first time (models download on first start).
        """
        delay = 10.0
        while True:
            try:
                await self.models.load_all()
                await self.turns.ensure_conversation()
                await self.models.progress.finish()
                await self._status("idle", None)
                return
            except hub.DownloadFailed as exc:
                log.warning("model download failed (%s), trying again in %.0f s", exc.__cause__ or exc, delay)
                await self.models.progress.fail(load_error_text(exc))
                await self._status("error", str(exc))
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60.0)
            except Exception as exc:  # noqa: BLE001
                log.exception("model load failed")
                await self.models.progress.fail(load_error_text(exc))
                await self._status("error", f"Model load failed: {exc}")
                return

    def _ensure_agents(self):
        """Create and start the AgentManager on first use and return it.

        Calls: agents.loop.AgentManager(brain), AgentManager.start. Needs: nothing else.
        """
        if self.agents is None:
            from .agents.loop import AgentManager

            self.agents = AgentManager(self)
            self._bg.append(asyncio.create_task(self.agents.start()))
        return self.agents

    async def stop(self) -> None:
        """Cancel background tasks, stop managed llama-servers, close audio output.

        Calls: OpenAICompatEngine.stop_managed, AudioPlayer.close. Needs: nothing.
        """
        for t in self._bg:
            t.cancel()
        for eng in list(self.models.engines.values()):
            stop = getattr(eng, "stop_managed", None)
            if stop:
                stop()
        self.models.player.close()

    # ---------------------------------------------------------------- send
    async def send(self, msg: P.Msg) -> None:
        """Send a protocol message to the shell (dropped if no shell is connected).

        Calls: pydantic model_dump_json, WebSocket.send_text. Needs: a connected shell;
            Status messages also update brain.state for the Home page.
        """
        if isinstance(msg, P.Status):
            self.state, self.state_detail = msg.state, msg.detail
        ws = self.ws
        if ws is None:
            return
        data = msg.model_dump_json(exclude_none=True)
        try:
            async with self._send_lock:
                await ws.send_text(data)
        except Exception:  # noqa: BLE001
            log.debug("send failed (shell gone?)")

    async def _status(self, state: str, detail: str | None = None) -> None:
        """Send a status message (menu bar / buddy state). Calls: send. Needs: nothing."""
        await self.send(P.Status(state=state, detail=detail))

    async def _send_progress(self) -> None:
        """Send the startup steps (models.progress) for the shell's first window.

        Calls: StartupProgress.to_dict, send. Needs: nothing; ModelManager calls it on every change.
        """
        await self.send(P.ModelsProgress(**self.models.progress.to_dict()))

    async def speak(self, text: str) -> None:
        """A short spoken line outside a turn (job results, drive stop).

        Calls: send(Speak) for the caption, KokoroTTS.synthesize, AudioPlayer.enqueue.
        Needs: voice.tts_enabled and a loaded TTS model.
        """
        await self.send(P.Speak(text=text))
        if self.settings.get("voice.tts_enabled", True) and self.models.tts:
            audio = await self.models.tts.synthesize(text)
            self.models.player.enqueue("speak", audio)

    # ------------------------------------------------------------ settings
    SHELL_KEYS = ("hotkeys.talk", "hotkeys.dictate", "hotkeys.typed", "hotkeys.home", "voice.captions",
                  "debug.save_captures", "buddy.color")

    async def send_shell_settings(self) -> None:
        """Push the shell-side settings (hotkeys, captions, red debug dot, buddy color) to the shell.

        Calls: send(SettingsUpdate). Needs: Settings.
        """
        await self.send(P.SettingsUpdate(values={k: self.settings.get(k) for k in self.SHELL_KEYS}))

    def _on_setting(self, key: str, value: Any) -> None:
        """Settings listener: apply a changed setting live (shell keys, voice, agents, MCP, log level).

        Calls: send_shell_settings, ModelManager.set_voice, _ensure_agents,
            MCPHub.connect, logging. Needs: registered with Settings.on_change in __init__.
        """
        if key in self.SHELL_KEYS:
            spawn(self.send_shell_settings())
        if key in ("voice.voice", "voice.speed"):
            spawn(self.models.set_voice(self.settings.get("voice.voice"), self.settings.get("voice.speed")))
        elif key == "agents.enabled" and value:
            self._ensure_agents()
        elif key == "agents.mcp_servers" and self.agents is not None:
            spawn(self.agents.mcp.connect(value or []))
        elif key == "debug.log_level":
            logging.getLogger().setLevel(getattr(logging, str(value).upper(), logging.INFO))

    async def change_setting(self, key: str, value: Any) -> None:
        """Change a setting from Home or the shell; "profile" triggers a model switch.

        Calls: ModelManager.switch_profile, TurnOrchestrator.ensure_conversation /
            new_chat, Settings.set, send (HelloAck, ErrorMsg).
        Needs: nothing else; a refused switch is reported as profile_switch_refused.
        """
        if key == "profile":
            try:
                await self.models.switch_profile(str(value))
                await self.finish_profile_switch()
            except ProfileSwitchRefused as exc:
                await self.send(P.ErrorMsg(code="profile_switch_refused", message=str(exc)))
            except Exception as exc:  # noqa: BLE001
                log.exception("profile switch failed")
                await self.models.progress.fail(load_error_text(exc))
                await self.send(P.ErrorMsg(code="profile_switch_failed", message=str(exc)[:200]))
            return
        self.settings.set(key, value)
        if key in ("agents.enabled", "pointing.ax_in_prompt", "visuals.models_3d"):
            await self.turns.new_chat()  # the system prompt changes

    async def finish_profile_switch(self, open_conversation: bool = True) -> None:
        """What follows ModelManager.switch_profile, which leaves the warm-up step to its caller: open the
        new conversation (or leave it to the next turn), mark the startup steps done, go idle, tell the shell.

        Calls: TurnOrchestrator.ensure_conversation, StartupProgress.finish, _status, send(HelloAck).
        Needs: a finished switch_profile; used by change_setting and agents/loop.py (quality_when_idle).
        """
        if open_conversation:
            await self.turns.ensure_conversation(force_new=True)
        await self.models.progress.finish()
        await self._status("idle", None)
        await self.send(P.HelloAck(brain_version=__version__, profile=self.models.profile,
                                   models_loaded=self.models.loaded_names(), engine=self.models.engine_name()))

    # -------------------------------------------------------------- debug
    def save_debug_audio(self, turn_id: str, audio) -> None:
        """Write a turn's audio as a 16 kHz WAV in debug/ (only with debug.save_captures on).

        Calls: wave, numpy. Needs: float32 audio from the STT session.
        """
        import wave

        import numpy as np

        d = self.root / "debug"
        d.mkdir(exist_ok=True)
        pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
        with wave.open(str(d / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{turn_id[:8]}.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(pcm.tobytes())

    def save_debug_capture(self, turn_id: str, img) -> None:
        """Write a turn's screenshot as JPEG in debug/ (only with debug.save_captures on).

        Calls: Pillow Image.save. Needs: the decoded screenshot from turn.py.
        """
        d = self.root / "debug"
        d.mkdir(exist_ok=True)
        img.save(d / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{turn_id[:8]}.jpg", quality=85)

    # ------------------------------------------------------------ dispatch
    async def handle(self, msg: P.Msg) -> None:
        """Route one parsed shell message to the subsystem that handles it.

        Calls: TurnOrchestrator (turn.* / ui.part_clicked / interrupt), SceneManager / DiagramManager.closed,
            DictationFlow.edit_observed, change_setting, ShellRequests.resolve (action.result),
            AgentManager (permission / capture / drive / job messages), send (hello replies).
        Needs: messages parsed by protocol.parse_shell_message.
        """
        t = msg.type
        o = self.turns
        if t == "hello":
            self.displays = msg.displays
            self.permissions = msg.permissions
            await self.send(P.HelloAck(brain_version=__version__, profile=self.models.profile,
                                       models_loaded=self.models.loaded_names(), engine=self.models.engine_name()))
            await self.send(P.Status(state=self.state, detail=self.state_detail))
            await self.send(P.HomeURL(url=f"http://127.0.0.1:{self.port}/home?token={self.token}"))
            await self.send_shell_settings()
            await self._send_progress()
        elif t == "turn.begin":
            await o.on_turn_begin(msg)
        elif t == "turn.screenshot":
            await o.on_screenshot(msg)
        elif t == "turn.ax_snapshot":
            await o.on_ax_snapshot(msg)
        elif t == "turn.screen_text":
            await o.on_screen_text(msg)
        elif t == "turn.stroke":
            await o.on_stroke(msg)
        elif t == "turn.text":
            await o.on_text(msg)
        elif t == "turn.end":
            await o.on_turn_end(msg)
        elif t == "ui.part_clicked":
            await o.on_part_clicked(msg)
        elif t == "ui.scene_closed":
            if self.diagrams.owns(msg.scene_id):
                self.diagrams.closed(msg.scene_id)
            else:
                self.scenes.closed(msg.scene_id)
        elif t == "ui.card_closed":
            pass  # agent and 3D cards keep nothing here; talk replies show no cards
        elif t == "interrupt":
            await o.interrupt(msg.reason)
        elif t == "dictation.edit_observed":
            await self.dictation.edit_observed(msg)
        elif t == "insert.result":
            if not msg.ok:
                log.warning("draft insert failed: %s", msg.error)
        elif t == "settings.changed":
            await self.change_setting(msg.key, msg.value)
        elif t == "action.result" or (t == "drive.result" and self.requests.owns(msg.request_id)):
            self.requests.resolve(msg)  # quick actions and the act loop's clicks (actions.py)
        elif t == "drive.killed" and await self.turns.on_drive_killed(msg.reason):
            pass  # the user took over from a reply that was clicking for them
        elif t in ("permission.response", "capture.result", "drive.result", "drive.killed", "job.control"):
            agents = self._ensure_agents()
            await agents.on_shell_message(msg)


def create_app(brain: Brain) -> FastAPI:
    """Build the FastAPI app: /ws for the shell, and the Home routes.

    Calls: Brain.start / stop (startup / shutdown), protocol.parse_shell_message,
        Brain.handle, TurnOrchestrator.on_audio, home_api.mount.
    Needs: the Brain from __main__.py.
    """
    app = FastAPI(title="Clack brain", docs_url=None, redoc_url=None, openapi_url=None)

    @app.on_event("startup")
    async def _startup() -> None:
        """Start the brain's background work. Calls: Brain.start. Needs: nothing."""
        await brain.start()

    @app.on_event("shutdown")
    async def _shutdown() -> None:
        """Stop the brain cleanly. Calls: Brain.stop. Needs: nothing."""
        await brain.stop()

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
        """The shell connection: check the token, then route audio and JSON messages.

        Only one shell at a time; a new connection replaces the old one.

        Calls: TurnOrchestrator.on_audio (binary frames), protocol.parse_shell_message,
            Brain.handle, Brain.send(ErrorMsg) on bad messages or handler errors.
        Needs: the "Authorization: Bearer <token>" header from BrainClient.swift.
        """
        auth = ws.headers.get("authorization", "")
        if auth != f"Bearer {brain.token}":
            await ws.close(code=4401)
            return
        await ws.accept()
        if brain.ws is not None:
            try:
                await brain.ws.close(code=4000)
            except Exception:  # noqa: BLE001
                pass
        brain.ws = ws
        log.info("shell connected")
        try:
            while True:
                m = await ws.receive()
                if m.get("type") == "websocket.disconnect":
                    break
                if m.get("bytes") is not None:
                    await brain.turns.on_audio(m["bytes"])
                    continue
                text = m.get("text")
                if text is None:
                    continue
                try:
                    msg = P.parse_shell_message(text)
                except ValidationError as exc:
                    log.warning("bad message: %s", str(exc)[:300])
                    await brain.send(P.ErrorMsg(code="bad_message", message=str(exc)[:200]))
                    continue
                try:
                    await brain.handle(msg)
                except Exception as exc:  # noqa: BLE001
                    log.exception("handler failed for %s", msg.type)
                    await brain.send(P.ErrorMsg(code="handler_failed", message=f"{msg.type}: {exc}"[:200]))
        except WebSocketDisconnect:
            pass
        finally:
            if brain.ws is ws:
                brain.ws = None
            log.info("shell disconnected")

    mount_home(app, brain)
    return app
