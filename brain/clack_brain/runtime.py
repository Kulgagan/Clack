"""Model lifecycle: which engines are loaded for the current profile (BUILD.md 2.3, 3).

Loads speech-to-text, text-to-speech and the profile's LLMs at startup (in that
order, cleanup model before the big one) and answers "which engine serves this role".

Calls: llm.profiles (load_models_config, sampling_for_role), llm.factory.make_engine,
    stt.parakeet.ParakeetSTT, tts.kokoro.KokoroTTS, tts.player.AudioPlayer,
    sysinfo.free_disk_bytes, the shared MLXWorker, hub.ensure (downloads missing
    speech models, and MLX LLMs whose folder is missing but have a `repo`), startup.StartupProgress
    (the steps the first window and Home show).
Needs: Settings (voice, talk.presence_penalty), config/models.toml, a status
    callback from server.Brain that forwards status messages to the shell, and an optional
    progress callback (server.Brain sends models.progress).
Used by: server.Brain (brain.models), and through it turn.py, dictation/flow.py,
    scene3d/manager.py, memory/summarize.py, home_api.py.
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import os
import time
from typing import Any, Awaitable, Callable

from . import gpu_memory, hub, sysinfo
from .llm.factory import make_engine
from .llm.profiles import ModelsConfig, ModelSpec, load_models_config, sampling_for_role
from .mlx_worker import PRIO_AUDIO, MLXWorker
from .startup import StartupProgress, Step
from .stt import parakeet
from .stt.parakeet import ParakeetSTT
from .tts import kokoro
from .tts.kokoro import KokoroTTS
from .tts.player import AudioPlayer

log = logging.getLogger(__name__)

StatusFn = Callable[[str, str | None], Awaitable[None]]

LLM_FILES = ["*.json", "*.safetensors", "*.jinja", "*.txt", "*.model"]  # what mlx_lm / mlx_vlm read from a repo
SMALL_IDLE_S = 120.0  # the dictation model leaves memory this long after the last dictation; it is back in 0.4 s, while you speak
SMALL_BUSY_S = 3.0  # and after its last use it may still be writing this long (dictation/cleanup.py gives up after 1.2 s)
SPACE_MARGIN = 1024**3  # keep 1 GB free beyond the downloads themselves


def _gb(n: int) -> str:
    """Bytes as "5.6 GB" (decimal, like Finder). Calls: nothing. Needs: nothing."""
    return f"{n / 1e9:.1f} GB"


def _local_path(spec: ModelSpec) -> str | None:
    """The model's folder from models.toml if it is on disk, else None. Calls: os.path. Needs: nothing."""
    if spec.path and os.path.isdir(os.path.expanduser(spec.path)):
        return spec.path
    return None


def _downloads_weights(spec: ModelSpec) -> bool:
    """True when an MLX model's folder is missing and it names a Hub repo to fetch instead.

    Calls: _local_path. Needs: nothing.
    """
    return spec.engine == "mlx" and bool(spec.repo) and _local_path(spec) is None


def load_error_text(exc: BaseException) -> str:
    """The sentence the first window and Home show when loading stops. A DownloadFailed already says
    what to do (and server.Brain retries it); anything else gets the way to try again.

    Calls: nothing. Needs: nothing.
    """
    if isinstance(exc, hub.DownloadFailed):
        return str(exc)
    if isinstance(exc, MemoryError) or "memory" in str(exc).lower():
        return "There was not enough free memory to load Clack's models. Quit some apps, then choose Reload models in Home > Settings."
    return "Clack's models could not be loaded. Choose Reload models in Home > Settings to try again."  # the reason is in the log


class ModelManager:
    """Owns every loaded model and the active profile.

    Calls: make_engine, ParakeetSTT, KokoroTTS, sysinfo. Needs: Settings, MLXWorker,
        a status callback.
    """

    def __init__(self, settings, worker: MLXWorker, status: StatusFn, models: ModelsConfig | None = None,
                 on_progress: Callable[[], Awaitable[None]] | None = None) -> None:
        """Read which model serves which role; nothing is loaded yet.

        Calls: load_models_config, StartupProgress. Needs: Settings, the MLX worker,
            the status callback from server.Brain and, optionally, its progress callback.
        """
        self.settings = settings
        self.worker = worker
        self.status = status
        self.cfg = models or load_models_config()
        self.profile = "balanced"  # the only one in models.toml
        self.engines: dict[str, Any] = {}  # model key -> engine
        self.stt: ParakeetSTT | None = None
        self.tts: KokoroTTS | None = None
        self.player = AudioPlayer()
        self.ready = asyncio.Event()
        self.loading: str | None = None
        self.progress = StartupProgress(on_progress)
        self._lock = asyncio.Lock()
        self._small_lock = asyncio.Lock()
        self._small_used = 0.0
        self._on_disk: set[str] = set()  # fetched, and loaded only when needed
        self._small_timer: asyncio.Task | None = None
        self.prefix_dir = None  # server.Brain sets <app support>/cache: MLX engines keep the prompt's start there

    # ------------------------------------------------------------ queries
    def spec(self, role: str) -> ModelSpec:
        """ModelSpec serving `role` in the active profile.

        Calls: ModelsConfig.role_model. Needs: config/models.toml.
        """
        return self.cfg.role_model(self.profile, role)

    def engine(self, role: str):
        """Loaded engine for `role`, or None if it is not loaded.

        Calls: spec. Needs: load_all to have loaded it.
        """
        return self.engines.get(self.spec(role).key)

    def _on_demand(self, key: str) -> bool:
        """The dictation model, when nothing else uses it: 1 GB that most of the time does nothing. Calls: spec."""
        return key == self.spec("cleanup").key and all(self.spec(r).key != key for r in ("talk", "scene3d", "summary"))

    async def cleanup_engine(self):
        """The dictation model, loaded now if it is not in memory (0.4 s, or 2 s when macOS has to read it from the disk: dictation asks for it as you start
        to speak), and dropped again SMALL_IDLE_S after the last use, or when a question begins (rest_small_model). None if it cannot be
        loaded: the words then go in as heard.
        Calls: _load_engine, _drop_when_idle. Needs: its weights on disk (load_all fetched them)."""
        key = self.spec("cleanup").key
        self._small_used = time.monotonic()
        async with self._small_lock:
            if key not in self.engines:
                try:
                    await self._load_engine(key)
                except Exception:  # noqa: BLE001
                    log.exception("could not load %s", key)
                    return None
                self._small_used = time.monotonic()  # it is used from now on, not from when it was asked for
        if self._on_demand(key) and (self._small_timer is None or self._small_timer.done()):
            self._small_timer = asyncio.create_task(self._drop_when_idle(key))
        return self.engines.get(key)

    async def _drop_when_idle(self, key: str) -> None:
        """Wait until the model has not been used for SMALL_IDLE_S, then unload it. Calls: _unload_model."""
        while (left := self._small_used + SMALL_IDLE_S - time.monotonic()) > 0:
            await asyncio.sleep(left)
        async with self._small_lock:
            if time.monotonic() - self._small_used >= SMALL_IDLE_S:
                await self._unload_model(key)

    async def rest_small_model(self) -> None:
        """A question or a task begins, which is work for the big model: the dictation model leaves now and not SMALL_IDLE_S after its last
        use, so that its 1.1 GB are not in memory next to the pictures and texts of the other. Not if a dictation begins meanwhile.
        Calls: _unload_model. Needs: nothing; turn.py does not wait for it."""
        key, used = self.spec("cleanup").key, self._small_used
        if key not in self.engines or not self._on_demand(key):
            return
        await asyncio.sleep(max(0.0, used + SMALL_BUSY_S - time.monotonic()))
        async with self._small_lock:
            if self._small_used == used:
                await self._unload_model(key)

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

    # ------------------------------------------------------------ progress
    def _load_order(self) -> list[str]:
        """The profile's LLM keys, cleanup model first (it is small and dictation needs it).

        Calls: ModelsConfig.profile_models, spec. Needs: nothing.
        """
        return sorted(self.cfg.profile_models(self.profile), key=lambda k: k != self.spec("cleanup").key)

    def _plan(self) -> list[Step]:
        """Steps for the current profile: speech recognition, voice, each LLM, then the warm-up.

        Whatever is already loaded starts out "ready". Calls: _load_order, spec. Needs: nothing.
        """
        stt_ok = self.stt is not None and self.stt.model is not None
        tts_ok = self.tts is not None and self.tts.model is not None
        steps = [Step("stt", "Speech recognition", parakeet.DEFAULT_MODEL.split("/")[-1], "ready" if stt_ok else "waiting"),
                 Step("tts", "Voice", kokoro.DEFAULT_MODEL.split("/")[-1], "ready" if tts_ok else "waiting")]
        for key in self._load_order():
            spec = self.cfg.models[key]
            label = "Small model" if key == self.spec("cleanup").key else "Main model" if key == self.spec("talk").key else key
            if _downloads_weights(spec):
                detail = spec.repo.split("/")[-1]
            else:
                detail = os.path.basename(os.path.expanduser(spec.path)) if spec.path else key
            steps.append(Step(key, label, detail, "ready" if key in self.engines or key in self._on_disk else "waiting"))
        steps.append(Step("warmup", "Warm-up", "First conversation"))
        return steps

    async def _step(self, step_id: str, state: str) -> None:
        """Move a step on; while one is downloading or loading, the status line says which.

        Calls: StartupProgress.set / summary, the status callback. Needs: a planned step.
        """
        await self.progress.set(step_id, state)
        if state in ("downloading", "loading"):
            await self.status("loading", self.progress.summary())

    async def _fetch(self, step_id: str, repo_id: str, files: list[str]) -> None:
        """Download a speech model if it is not cached yet, reporting the bytes as they land.

        Calls: hub.ensure, StartupProgress.set / summary, the status callback.
        Needs: network the first time; raises if the download fails.
        """
        async def bytes_so_far(done: int, total: int | None) -> None:
            """Show one download tick. Calls: StartupProgress.set, the status callback. Needs: nothing."""
            await self.progress.set(step_id, "downloading", done, total)
            await self.status("loading", self.progress.summary())

        try:
            await hub.ensure(repo_id, files, bytes_so_far)
        except hub.DownloadFailed:
            raise
        except Exception as exc:  # noqa: BLE001  (network, Hub or disk errors: one sentence for the user)
            step = self.progress.step(step_id)
            what = step.label.lower() if step else repo_id
            log.warning("download of %s failed: %r", repo_id, exc)
            if hub.no_space(exc):
                raise hub.DownloadFailed(f"Not enough disk space to download Clack's {what}. "
                                         "Free up some space and Clack will try again.") from exc
            raise hub.DownloadFailed(f"Could not download Clack's {what}. Check your internet connection; "
                                     "Clack will try again shortly.") from exc

    def _missing(self) -> list[tuple[str, list[str]]]:
        """Hub repos load_all may still have to download, with their file patterns: the speech models
        and voice unless loaded, and each MLX LLM of the profile whose folder is missing.

        Calls: _load_order, _downloads_weights. Needs: nothing (no network).
        """
        out = []
        if self.stt is None or self.stt.model is None:
            out.append((parakeet.DEFAULT_MODEL, ParakeetSTT.files()))
        if self.tts is None or self.tts.model is None:
            out.append((kokoro.DEFAULT_MODEL, KokoroTTS.files()))
        for key in self._load_order():
            spec = self.cfg.models[key]
            if key not in self.engines and _downloads_weights(spec):
                out.append((spec.repo, LLM_FILES))
        return out

    async def _check_space(self) -> None:
        """Before any download starts, make sure everything still to download fits on the disk, so a
        Mac that is short on space hears it now rather than gigabytes later.

        Calls: _missing, hub.missing_bytes (in a thread: it asks the Hub for sizes), hub.cache_root,
            sysinfo.free_disk_bytes. Needs: network only when something is missing; sizes that cannot
            be looked up (offline) are skipped. Raises hub.DownloadFailed when it will not fit.
        """
        need = 0
        for repo_id, files in self._missing():
            n = await asyncio.to_thread(hub.missing_bytes, repo_id, files)
            need += n or 0
        if not need:
            return
        free = sysinfo.free_disk_bytes(str(hub.cache_root()))
        if free is not None and need + SPACE_MARGIN > free:
            raise hub.DownloadFailed(f"Not enough disk space: Clack's models need {_gb(need + SPACE_MARGIN)} "
                                     f"and {_gb(free)} is free. Free up some space and Clack will try again.")

    async def _weights(self, key: str, spec: ModelSpec) -> str | None:
        """Where an LLM's weights are: its folder from models.toml, or (downloading it first, with
        progress) the Hugging Face cache snapshot of its `repo` when that folder is missing.

        Calls: _downloads_weights, _fetch, hub.local_folder. Needs: network when it downloads.
        """
        if not _downloads_weights(spec):
            return spec.path
        await self._fetch(key, spec.repo, LLM_FILES)
        return await asyncio.to_thread(hub.local_folder, spec.repo, LLM_FILES)

    # ------------------------------------------------------------ loading
    async def _run_audio(self, fn):
        """Run a blocking speech job on the MLX worker at audio priority.

        Calls: MLXWorker.run(fn, PRIO_AUDIO). Needs: the shared worker.
        """
        return await self.worker.run(fn, PRIO_AUDIO)

    async def load_all(self, voice_later: bool = False) -> None:
        """Load Parakeet, then Kokoro (downloading either if missing), then the cleanup model, then
        the other profile models, moving the startup steps along. The warm-up step is left
        "loading": the caller prepares the conversation and then calls progress.finish().
        voice_later: the voice's files are made sure of, and it is loaded by load_voice() once Clack is ready: nothing is said before
        a first question, and 2.5 s sooner back after a crash.

        Calls: _plan, _check_space, _fetch, _step, ParakeetSTT.load, KokoroTTS.load, _load_cached,
            _open_audio, _load_model.
            Needs: network the first time (speech models, and the LLMs unless their folders from
            models.toml exist), and voice settings. Raises hub.DownloadFailed for a failed download.
        """
        async with self._lock:
            self.progress.plan(self._plan())
            await self._check_space()
            if self.stt is None or self.stt.model is None:  # also retries a failed load
                self.stt = ParakeetSTT(runner=self._run_audio)
                await self._fetch("stt", self.stt.model_id, ParakeetSTT.files())
                await self._step("stt", "loading")
                await self._load_cached(self.stt)
            await self._step("stt", "ready")
            if self.tts is None or self.tts.model is None:
                self.tts = KokoroTTS(voice=self.settings.get("voice.voice", "af_heart"),
                                     speed=float(self.settings.get("voice.speed", 1.0)), runner=self._run_audio)
                await self._fetch("tts", self.tts.model_id, KokoroTTS.files())
                if not voice_later:
                    await self._step("tts", "loading")
                    await self.load_voice()
            await self._step("tts", "ready")
            for key in self._load_order():
                await self._load_model(key)
            self.ready.set()
            await self._step("warmup", "loading")

    async def load_voice(self) -> None:
        """The voice, if it is not loaded yet, and the speakers. A sentence that comes meanwhile waits for it (KokoroTTS._there).
        Calls: _load_cached, _open_audio. Needs: load_all to have made sure of its files."""
        tts = self.tts
        if tts is not None and tts.model is None:
            tts.loading = asyncio.create_task(self._load_cached(tts))
            try:
                await tts.loading
            finally:
                tts.loading = None
            self.player.sample_rate = tts.sample_rate
        if self.settings.get("voice.tts_enabled", True):
            self._open_audio()

    def _open_audio(self) -> None:
        """Open the speakers as soon as the voice is ready, so the first reply plays like every later one
        (the first open takes 0.2 to 0.3 s). If it fails, the first reply opens them instead.
        Calls: AudioPlayer.open. Needs: the voice's sample rate already set on the player.
        """
        try:
            self.player.open()
        except Exception:  # noqa: BLE001
            log.warning("audio output could not be opened yet; the first reply will open it", exc_info=True)

    @staticmethod
    async def _load_cached(model) -> None:
        """Load a speech model whose files _fetch just made sure are cached, without asking the Hub
        about them again; if that fails (a file the loader wants is missing), load it as before.
        Calls: hub.offline, model.load. Needs: a ParakeetSTT or KokoroTTS."""
        try:
            with hub.offline():
                await model.load()
        except Exception:  # noqa: BLE001
            log.info("offline load of %s failed, loading with network", getattr(model, "model_id", model), exc_info=True)
            model.model = None
            await model.load()

    async def _load_model(self, key: str) -> None:
        """Create and load one LLM engine (no-op if already loaded), moving its step along.

        The dictation model is only fetched (_on_demand). Calls: _weights (downloads missing weights), _load_engine, _step.
        Needs: the model's [models.<key>] entry in models.toml.
        """
        if key in self.engines:
            return
        self.loading = key
        path = await self._weights(key, self.cfg.models[key])
        if self._on_demand(key):  # on disk is enough (cleanup_engine)
            self.loading = None
            self._on_disk.add(key)
            await self._step(key, "ready")
            return
        await self._step(key, "loading")
        await self._load_engine(key, path)
        self.loading = None
        await self._step(key, "ready")

    async def _load_engine(self, key: str, path: str | None = None) -> None:
        """Create one LLM engine and read its weights into memory. Calls: _weights, llm.factory.make_engine, engine.load."""
        spec = self.cfg.models[key]
        path = path or await self._weights(key, spec)
        eng = make_engine(spec if path == spec.path else dataclasses.replace(spec, path=path), self.worker)
        if hasattr(eng, "prefix_dir") and self.prefix_dir is not None:
            eng.prefix_dir = self.prefix_dir  # keeps the system prompt's prefilled start between launches
        await eng.load()
        self.engines[key] = eng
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
        log.info("model %s unloaded", key)

    async def free_memory(self, busy: bool) -> None:
        """macOS is short of memory: give back what is quick to get again (the dictation model unless it is in use, freed GPU
        buffers, the last pictures). Calls: rest_small_model, gpu_memory.trim, engine.forget_pictures. Needs: nothing."""
        if time.monotonic() - self._small_used > SMALL_BUSY_S:
            await self.rest_small_model()
        eng = self.engine("talk")
        if eng is not None and not busy and hasattr(eng, "forget_pictures"):
            await self.worker.run(eng.forget_pictures)
        await self.worker.run(gpu_memory.trim)
        log.info("gave back memory: macOS was short of it")

    async def set_voice(self, voice: str | None = None, speed: float | None = None) -> None:
        """Change the Kokoro voice and/or speed; applies from the next sentence.

        Calls: KokoroTTS.prepare (a voice with another pronunciation). Needs: a loaded KokoroTTS; called
            when voice settings change (server.py).
        """
        if self.tts:
            if voice:
                self.tts.voice = voice
            if speed:
                self.tts.speed = float(speed)
            if voice:
                try:
                    await self.tts.prepare(voice)
                except Exception:  # noqa: BLE001
                    log.warning("could not prepare voice %s", voice, exc_info=True)
