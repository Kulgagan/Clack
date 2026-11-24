"""Brain WebSocket server (BUILD.md 4.4, 6).

One WebSocket at ws://127.0.0.1:<port>/ws with `Authorization: Bearer <token>`.
Text frames are JSON messages; binary frames are 20 ms PCM16 16 kHz mono audio
belonging to the currently open turn.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from . import __version__
from . import protocol as P
from .dictation.flow import DictationFlow
from .dictation.vocab import Dictionary
from .memory.store import MemoryStore
from .memory.summarize import DailySummarizer
from .mlx_worker import default_worker
from .runtime import ModelManager, ProfileSwitchRefused
from .scene3d.manager import SceneManager
from .settings import Settings, app_support_dir
from .turn import TurnOrchestrator

log = logging.getLogger(__name__)


class Brain:
    def __init__(self, token: str, load_models: bool = True) -> None:
        self.token = token
        self.port = 0
        self.root = app_support_dir()
        self.settings = Settings()
        self.memory = MemoryStore(self.root)
        self.dictionary = Dictionary(self.root / "dictionary.json")
        self.worker = default_worker()
        self.models = ModelManager(self.settings, self.worker, self._status)
        self.turns = TurnOrchestrator(self)
        self.dictation = DictationFlow(self)
        self.scenes = SceneManager(self)
        self.summarizer = DailySummarizer(self)
        self.agents = None  # Phase 6, created on demand
        self.cards: dict[str, dict] = {}
        self.ws: WebSocket | None = None
        self._send_lock = asyncio.Lock()
        self.last_metrics: dict | None = None
        self.displays: list[P.DisplayInfo] = []
        self.permissions = P.Permissions()
        self.load_models = load_models
        self._bg: list[asyncio.Task] = []
        self.state = "loading" if load_models else "idle"
        self.state_detail: str | None = None
        self.settings.on_change(self._on_setting)

    # ------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        if self.load_models:
            self._bg.append(asyncio.create_task(self._load()))
        self._bg.append(asyncio.create_task(self.summarizer.run_forever()))
        if self.settings.get("agents.enabled", False):
            self._ensure_agents()

    async def _load(self) -> None:
        try:
            await self.models.load_all()
            await self.turns.ensure_conversation()
            await self._status("idle", None)
        except Exception as exc:  # noqa: BLE001
            log.exception("model load failed")
            await self._status("error", f"Model load failed: {exc}")

    def _ensure_agents(self):
        if self.agents is None:
            from .agents.loop import AgentManager

            self.agents = AgentManager(self)
            self._bg.append(asyncio.create_task(self.agents.start()))
        return self.agents

    async def stop(self) -> None:
        for t in self._bg:
            t.cancel()
        for eng in list(self.models.engines.values()):
            stop = getattr(eng, "stop_managed", None)
            if stop:
                stop()
        self.models.player.close()

    # ---------------------------------------------------------------- send
    async def send(self, msg: P.Msg) -> None:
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
        await self.send(P.Status(state=state, detail=detail))

    async def speak(self, text: str) -> None:
        """A short spoken line outside a turn (job results, drive stop)."""
        await self.send(P.Speak(text=text))
        if self.settings.get("voice.tts_enabled", True) and self.models.tts:
            audio = await self.models.tts.synthesize(text)
            self.models.player.enqueue("speak", audio)

    # ------------------------------------------------------------ settings
    SHELL_KEYS = ("hotkeys.talk", "hotkeys.dictate", "hotkeys.typed", "hotkeys.home", "voice.captions",
                  "debug.save_captures")

    async def send_shell_settings(self) -> None:
        await self.send(P.SettingsUpdate(values={k: self.settings.get(k) for k in self.SHELL_KEYS}))

    def _on_setting(self, key: str, value: Any) -> None:
        if key in self.SHELL_KEYS:
            asyncio.ensure_future(self.send_shell_settings())
        if key in ("voice.voice", "voice.speed"):
            asyncio.ensure_future(self.models.set_voice(self.settings.get("voice.voice"), self.settings.get("voice.speed")))
        elif key == "agents.enabled" and value:
            self._ensure_agents()
        elif key == "agents.mcp_servers" and self.agents is not None:
            asyncio.ensure_future(self.agents.mcp.connect(value or []))
        elif key == "debug.log_level":
            logging.getLogger().setLevel(getattr(logging, str(value).upper(), logging.INFO))

    async def change_setting(self, key: str, value: Any) -> None:
        if key == "profile":
            try:
                await self.models.switch_profile(str(value))
                await self.turns.ensure_conversation(force_new=True)
                await self._status("idle", None)
                await self.send(P.HelloAck(brain_version=__version__, profile=self.models.profile,
                                           models_loaded=self.models.loaded_names(), engine=self.models.engine_name()))
            except ProfileSwitchRefused as exc:
                await self.send(P.ErrorMsg(code="profile_switch_refused", message=str(exc)))
            except Exception as exc:  # noqa: BLE001
                log.exception("profile switch failed")
                await self.send(P.ErrorMsg(code="profile_switch_failed", message=str(exc)[:200]))
            return
        self.settings.set(key, value)
        if key in ("agents.enabled", "pointing.ax_in_prompt"):
            await self.turns.new_chat()  # the system prompt changes

    # -------------------------------------------------------------- debug
    def save_debug_audio(self, turn_id: str, audio) -> None:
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
        d = self.root / "debug"
        d.mkdir(exist_ok=True)
        img.save(d / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{turn_id[:8]}.jpg", quality=85)

    # ------------------------------------------------------------ dispatch
    async def handle(self, msg: P.Msg) -> None:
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
        elif t == "turn.begin":
            await o.on_turn_begin(msg)
        elif t == "turn.screenshot":
            await o.on_screenshot(msg)
        elif t == "turn.ax_snapshot":
            await o.on_ax_snapshot(msg)
        elif t == "turn.stroke":
            await o.on_stroke(msg)
        elif t == "turn.text":
            await o.on_text(msg)
        elif t == "turn.end":
            await o.on_turn_end(msg)
        elif t == "ui.part_clicked":
            await o.on_part_clicked(msg)
        elif t == "ui.scene_closed":
            self.scenes.closed(msg.scene_id)
        elif t == "ui.card_closed":
            self.cards.pop(msg.card_id, None)
        elif t == "interrupt":
            await o.interrupt(msg.reason)
            if self.agents:
                await self.agents.on_interrupt()
        elif t == "dictation.inserted":
            await self.dictation.inserted(msg)
        elif t == "dictation.edit_observed":
            await self.dictation.edit_observed(msg)
        elif t == "insert.result":
            if not msg.ok:
                log.warning("draft insert failed: %s", msg.error)
        elif t == "settings.changed":
            await self.change_setting(msg.key, msg.value)
        elif t in ("permission.response", "capture.result", "drive.result", "drive.killed", "job.control"):
            agents = self._ensure_agents()
            await agents.on_shell_message(msg)


def create_app(brain: Brain) -> FastAPI:
    app = FastAPI(title="Sidekick brain", docs_url=None, redoc_url=None, openapi_url=None)

    @app.on_event("startup")
    async def _startup() -> None:
        await brain.start()

    @app.on_event("shutdown")
    async def _shutdown() -> None:
        await brain.stop()

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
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

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True, "state": brain.state, "profile": brain.models.profile, "models": brain.models.loaded_names()}

    from .home import mount_home

    mount_home(app, brain)
    return app
