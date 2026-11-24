"""Model lifecycle: which engines are loaded for the current profile (BUILD.md 2.3, 3).

Loads speech-to-text, text-to-speech and the profile's LLMs at startup (in that
order, cleanup model before the big one), answers "which engine serves this role",
and switches profiles with exactly one big LLM resident at a time.

Calls: llm.profiles (load_models_config, sampling_for_role), llm.factory.make_engine,
    stt.parakeet.ParakeetSTT, tts.kokoro.KokoroTTS, tts.player.AudioPlayer,
    sysinfo.pressure_level, the shared MLXWorker.
Needs: Settings (profile, voice, talk.presence_penalty), config/models.toml, and a
    status callback from server.Brain that forwards status messages to the shell.
Used by: server.Brain (brain.models), and through it turn.py, dictation/flow.py,
    scene3d/manager.py, memory/summarize.py, agents/loop.py, home_api.py.
"""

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
    """Raised when a profile switch is refused (memory pressure warn or critical).

    Calls: nothing. Needs: nothing; caught by server.py / home_api.py and shown to the user.
    """

    pass


class ModelManager:
    """Owns every loaded model and the active profile.

    Calls: make_engine, ParakeetSTT, KokoroTTS, sysinfo. Needs: Settings, MLXWorker,
        a status callback.
    """

    def __init__(self, settings, worker: MLXWorker, status: StatusFn, models: ModelsConfig | None = None) -> None:
        """Read the profile (unknown names fall back to "balanced"); nothing is loaded yet.

        Calls: load_models_config. Needs: Settings ("profile"), the MLX worker and the
            status callback from server.Brain.
        """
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
        """ModelSpec serving `role` in the active profile.

        Calls: ModelsConfig.role_model. Needs: config/models.toml.
        """
        return self.cfg.role_model(self.profile, role)

    def engine(self, role: str):
        """Loaded engine for `role`, or None if it is not loaded.

        Calls: spec. Needs: load_all / switch_profile to have loaded it.
        """
        return self.engines.get(self.spec(role).key)

    def sampling(self, role: str) -> dict:
        """Sampling for `role`, with the talk.presence_penalty setting applied if present.

        Calls: llm.profiles.sampling_for_role, Settings.get. Needs: nothing else.
        """
        s = sampling_for_role(self.spec(role), role)
        if role == "talk":
            pp = self.settings.get("talk.presence_penalty")
            if pp is not None:
                s["presence_penalty"] = float(pp)
        return s

    def loaded_names(self) -> list[str]:
        """Names of everything currently loaded (model keys, "parakeet", "kokoro").

        Calls: nothing. Needs: nothing; shown in Home > Settings and status messages.
        """
        names = [k for k, e in self.engines.items() if getattr(e, "loaded", True)]
        if self.stt and self.stt.model is not None:
            names.append("parakeet")
        if self.tts and self.tts.model is not None:
            names.append("kokoro")
        return names

    def engine_name(self) -> str:
        """Display name of the talk engine (e.g. "mlx:qwen3_5_9b"). Calls: engine. Needs: nothing."""
        e = self.engine("talk")
        return getattr(e, "name", "") if e else ""

    # ------------------------------------------------------------ loading
    async def _run_audio(self, fn):
        """Run a blocking speech job on the MLX worker at audio priority.

        Calls: MLXWorker.run(fn, PRIO_AUDIO). Needs: the shared worker.
        """
        return await self.worker.run(fn, PRIO_AUDIO)

    async def load_all(self) -> None:
        """Load Parakeet, then Kokoro, then the cleanup model, then the other profile models.

        Calls: ParakeetSTT.load, KokoroTTS.load, _load_model, the status callback,
            then every registered listener (server.py prepares the conversation).
        Needs: model weights on disk (see README setup) and voice settings.
        """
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
        """Create and load one LLM engine (no-op if already loaded).

        Calls: llm.factory.make_engine, engine.load, the status callback.
        Needs: the model's [models.<key>] entry in models.toml.
        """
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
        """Unload one engine, on the MLX thread for MLX engines.

        Calls: engine.unload (through engine.worker.run for MLX). Needs: nothing else.
        """
        eng = self.engines.pop(key, None)
        if eng is None:
            return
        if getattr(eng, "worker", None) is not None:
            await eng.worker.run(eng.unload)  # MLX state must be freed on its own thread
        elif hasattr(eng, "unload"):
            await eng.unload()

    async def switch_profile(self, new: str) -> None:
        """Switch profile: refuse under memory pressure, unload old models first, load new ones.

        Calls: sysinfo.pressure_level, _unload_model, _load_model, Settings.set("profile"),
            the status callback and listeners.
        Needs: the new profile in models.toml. Raises ProfileSwitchRefused or ValueError.
        """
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
        """Change the Kokoro voice and/or speed; applies from the next sentence.

        Calls: nothing. Needs: a loaded KokoroTTS; called when voice settings change (server.py).
        """
        if self.tts:
            if voice:
                self.tts.voice = voice
            if speed:
                self.tts.speed = float(speed)
