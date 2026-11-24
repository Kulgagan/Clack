"""Model lifecycle: which engines are loaded for the current profile (BUILD.md 2.3, 3)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable

from . import sysinfo
from .llm.factory import make_engine
from .llm.profiles import ModelsConfig, ModelSpec, load_models_config, sampling_for_role
from .mlx_worker import PRIO_AUDIO, MLXWorker
from .stt.parakeet import ParakeetSTT
from .tts.kokoro import KokoroTTS
from .tts.player import AudioPlayer

log = logging.getLogger(__name__)

StatusFn = Callable[[str, str | None], Awaitable[None]]


class ProfileSwitchRefused(Exception):
    pass


class ModelManager:
    def __init__(self, settings, worker: MLXWorker, status: StatusFn, models: ModelsConfig | None = None) -> None:
        self.settings = settings
        self.worker = worker
        self.status = status
        self.cfg = models or load_models_config()
        self.profile = settings.get("profile", "balanced")
        if self.profile not in self.cfg.profiles:
            self.profile = "balanced"
        self.engines: dict[str, Any] = {}  # model key -> engine
        self.stt: ParakeetSTT | None = None
        self.tts: KokoroTTS | None = None
        self.player = AudioPlayer()
        self.ready = asyncio.Event()
        self.loading: str | None = None
        self._lock = asyncio.Lock()
        self.listeners: list[Callable[[], Awaitable[None]]] = []

    # ------------------------------------------------------------ queries
    def spec(self, role: str) -> ModelSpec:
        return self.cfg.role_model(self.profile, role)

    def engine(self, role: str):
        return self.engines.get(self.spec(role).key)

    def sampling(self, role: str) -> dict:
        s = sampling_for_role(self.spec(role), role)
        if role == "talk":
            pp = self.settings.get("talk.presence_penalty")
            if pp is not None:
                s["presence_penalty"] = float(pp)
        return s

    def loaded_names(self) -> list[str]:
        names = [k for k, e in self.engines.items() if getattr(e, "loaded", True)]
        if self.stt and self.stt.model is not None:
            names.append("parakeet")
        if self.tts and self.tts.model is not None:
            names.append("kokoro")
        return names

    def engine_name(self) -> str:
        e = self.engine("talk")
        return getattr(e, "name", "") if e else ""

    # ------------------------------------------------------------ loading
    async def _run_audio(self, fn):
        return await self.worker.run(fn, PRIO_AUDIO)

    async def load_all(self) -> None:
        async with self._lock:
            await self.status("loading", "Loading speech models...")
            if self.stt is None:
                self.stt = ParakeetSTT(runner=self._run_audio)
                await self.stt.load()
            if self.tts is None:
                self.tts = KokoroTTS(voice=self.settings.get("voice.voice", "af_heart"),
                                     speed=float(self.settings.get("voice.speed", 1.0)), runner=self._run_audio)
                await self.tts.load()
                self.player.sample_rate = self.tts.sample_rate
            for key in sorted(self.cfg.profile_models(self.profile), key=lambda k: k != self.spec("cleanup").key):
                await self._load_model(key)
            self.ready.set()
            await self.status("loading", "Preparing conversation...")
        for fn in self.listeners:
            await fn()

    async def _load_model(self, key: str) -> None:
        if key in self.engines:
            return
        spec = self.cfg.models[key]
        self.loading = key
        label = "Loading quality model..." if self.profile == "quality" and spec.key == self.spec("talk").key else f"Loading {key}..."
        await self.status("loading", label)
        eng = make_engine(spec, self.worker)
        await eng.load()
        self.engines[key] = eng
        self.loading = None
        log.info("model %s ready", key)

    async def _unload_model(self, key: str) -> None:
        eng = self.engines.pop(key, None)
        if eng is None:
            return
        if getattr(eng, "worker", None) is not None:
            await eng.worker.run(eng.unload)  # MLX state must be freed on its own thread
        elif hasattr(eng, "unload"):
            await eng.unload()

    async def switch_profile(self, new: str) -> None:
        if new == self.profile:
            return
        if new not in self.cfg.profiles:
            raise ValueError(f"unknown profile {new}")
        level = sysinfo.pressure_level()
        if level in ("warn", "critical"):
            raise ProfileSwitchRefused(f"Memory pressure is {level}. Close some apps and try again.")
        async with self._lock:
            self.ready.clear()
            old_keys = self.cfg.profile_models(self.profile)
            new_keys = self.cfg.profile_models(new)
            for key in old_keys - new_keys:  # exactly one big LLM resident: unload first
                await self._unload_model(key)
            self.profile = new
            self.settings.set("profile", new)
            for key in new_keys:
                await self._load_model(key)
            self.ready.set()
            await self.status("loading", "Preparing conversation...")
        for fn in self.listeners:
            await fn()

    async def set_voice(self, voice: str | None = None, speed: float | None = None) -> None:
        if self.tts:
            if voice:
                self.tts.voice = voice
            if speed:
                self.tts.speed = float(speed)
