"""Kokoro-82M through mlx-audio (BUILD.md 9.4).

Loads the Kokoro text-to-speech model, warms it up with realistic sentences and
turns text into 24 kHz float32 audio; synthesize_timed also returns when each word starts
(Kokoro's token timings) and shapes the chunk's edge silence (tts/edges.py).

Calls: mlx_audio.tts.utils.load_model and model.generate (runs on the GPU through MLX).
Needs: the Kokoro weights in the Hugging Face cache (mlx-community/Kokoro-82M-bf16),
    misaki[en] + spaCy en_core_web_sm for pronunciation, and a `runner` from
    runtime.ModelManager that executes on the shared MLX worker thread (mlx_worker.py).
Used by: runtime.ModelManager (creates it), tts/player.SpeechPipeline (synthesizes each sentence).
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import time
from pathlib import Path
from typing import Any

import numpy as np

from .. import gpu_memory
from ..settings import app_support_dir
from .base import Runner, default_runner

log = logging.getLogger(__name__)

DEFAULT_MODEL = "mlx-community/Kokoro-82M-bf16"


def _in_stages() -> None:
    """Make the vocoder compute its parts one after the other. mlx_audio queues all of them at once, and speaking one long
    sentence took 1.8 GB for half a second; this way 0.7 GB, about 40 ms later, and the same sound (differences under 1e-7).
    Calls: mlx_audio's istftnet classes (wraps them once), mlx.core.eval. Needs: nothing; does nothing if they were renamed."""
    import mlx.core as mx

    try:
        from mlx_audio.tts.models.kokoro import istftnet

        parts = [istftnet.AdaINResBlock1, istftnet.ConvWeighted]
    except (ImportError, AttributeError):
        log.warning("mlx_audio's vocoder changed; long sentences take more memory")
        return
    for cls in parts:
        whole = cls.__call__
        if getattr(whole, "in_stages", False):
            continue

        def staged(self, *a, whole=whole, **kw):
            """The part as it was, computed now. Calls: the original __call__."""
            out = whole(self, *a, **kw)
            mx.eval(out)
            return out

        staged.in_stages = True
        cls.__call__ = staged


ESPEAK_PATH_MAX = 150  # it keeps 160 bytes for the path, with a few of its own behind it


def short_speech_data() -> None:
    """espeak-ng (words Kokoro does not know) has room for 160 bytes of path. With a longer one it looks where its own build machine had the data,
    and ends the whole process: Clack's engine then stopped at every start, for anybody with a long user name or a home on another volume. With
    a long path it gets a copy (a few MB) in Clack's data folder, whose path is 60 characters shorter. Not a link: phonemizer follows it back.
    Calls: espeakng_loader, settings.app_support_dir. Needs: called before misaki is imported."""
    import espeakng_loader

    real = Path(espeakng_loader.get_data_path())
    if len(os.fsencode(real)) <= ESPEAK_PATH_MAX:
        return
    copy = app_support_dir() / "speech-data"
    if not (copy / "phontab").exists() or (copy / "phontab").stat().st_size != (real / "phontab").stat().st_size:
        new = copy.with_name("speech-data.new")
        shutil.rmtree(new, ignore_errors=True)
        shutil.copytree(real, new)
        shutil.rmtree(copy, ignore_errors=True)
        new.rename(copy)
    espeakng_loader.get_data_path = lambda: str(copy)


class KokoroTTS:
    """Kokoro speech synthesizer implementing tts.base.TTSEngine.

    Calls: mlx_audio. Needs: a runner (MLX worker) and the voice/speed from settings.
    """

    sample_rate = 24000

    @staticmethod
    def files() -> list[str]:
        """The Hub file patterns mlx_audio downloads for a model (hub.ensure fetches them first).

        Calls: mlx_audio.utils.DEFAULT_ALLOW_PATTERNS. Needs: nothing; falls back to the usual model files.
        """
        try:
            from mlx_audio.utils import DEFAULT_ALLOW_PATTERNS

            return list(DEFAULT_ALLOW_PATTERNS)
        except Exception:  # noqa: BLE001
            return ["*.json", "*.safetensors", "*.txt", "*.model"]

    def __init__(self, model_id: str = DEFAULT_MODEL, voice: str = "af_heart", speed: float = 1.0,
                 runner: Runner | None = None, lang_code: str = "a") -> None:
        """Store options; nothing is loaded until `load`. lang_code is the pronunciation for voices that
        do not name one (see lang_for).

        Calls: nothing. Needs: voice and speed from settings (voice.voice / voice.speed)
            and the MLX runner from runtime.ModelManager.
        """
        self.model_id = model_id
        self.voice = voice
        self.speed = speed
        self.lang_code = lang_code
        self.runner = runner or default_runner
        self.model: Any = None
        self.load_s: float | None = None
        self.loading: asyncio.Task | None = None  # it is on its way (ModelManager.load_voice): a first sentence waits for it

    async def load(self) -> None:
        """Load the model and warm it up (pronunciation and GPU kernels) on the runner.

        Calls: mlx_audio.tts.utils.load_model, _synth_sync (three warm-up sentences).
        Needs: the Kokoro weights in the Hugging Face cache.
        """
        def _load():
            """Blocking load + warm-up, run on the MLX worker. Calls: load_model, _synth_sync."""
            from mlx_audio.tts.utils import load_model

            short_speech_data()

            gpu_memory.limit()
            _in_stages()
            t = time.monotonic()
            self.model = load_model(self.model_id)
            self.sample_rate = int(getattr(self.model, "sample_rate", 24000))
            # Warm up G2P (spaCy, lexicon, number handling) and kernels with realistic text;
            # the first real call is otherwise several seconds slower.
            for warm in ("Ready.", "Sure, click the blue Export button at the top right of the window.",
                         "It's version 3.5, from March 14th, 2026. Mr. Smith's MacBook has 24 GB."):
                self._synth_sync(warm, self.voice, self.speed)
            self.load_s = time.monotonic() - t

        await self.runner(_load)

    def lang_for(self, voice: str) -> str:
        """Kokoro's pronunciation code for a voice: "b" (British English) for the bf_ / bm_ voices, else
        lang_code ("a", American English). The British voices used to be read with American pronunciation.
        Calls: nothing. Needs: a Kokoro voice name (af_heart, bm_lewis, ...)."""
        return "b" if voice[:1] == "b" and voice[1:3] in ("f_", "m_") else self.lang_code

    async def prepare(self, voice: str) -> None:
        """Build the pronunciation pipeline a newly chosen voice needs, if it is not built yet (switching to a
        British voice loads the British lexicon and spaCy once), so its first real sentence is not late.
        Calls: _synth_sync on the runner. Needs: a loaded model; ModelManager.set_voice calls it."""
        if self.model is None or self.lang_for(voice) in getattr(self.model, "_pipelines", {}):
            return
        await self.runner(lambda: self._synth_sync("Ready.", voice, self.speed))

    def _synth_sync(self, text: str, voice: str, speed: float) -> np.ndarray:
        """Blocking synthesis: join every audio segment Kokoro yields into one array.

        Calls: self.model.generate (mlx_audio). Needs: `load` to have run; must be
            called on the MLX worker thread.
        """
        parts = []
        for res in self.model.generate(text=text, voice=voice, speed=speed, lang_code=self.lang_for(voice), verbose=False):
            parts.append(np.asarray(res.audio, dtype=np.float32).reshape(-1))
        if not parts:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(parts)

    def _synth_timed_sync(self, text: str, voice: str, speed: float) -> tuple[np.ndarray, list[int], int]:
        """Blocking synthesis that keeps Kokoro's token timings (model.generate drops them), with the
        chunk's edge silence shaped to how the text ends. Returns (audio, start ms of each word of
        `text`, duration ms). Calls: the model's KokoroPipeline, edges.shape / ending / word_starts.
        Needs: `load` to have run; must be called on the MLX worker thread."""
        from . import edges

        pipeline = self.model._get_pipeline(self.lang_for(voice))
        parts, tokens, offset = [], [], 0.0
        for res in pipeline(text, voice=voice, speed=speed, split_pattern=r"\n+"):
            if res.audio is None:
                continue
            a = np.asarray(res.audio, dtype=np.float32).reshape(-1)
            for tk in res.tokens or []:
                if getattr(tk, "start_ts", None) is not None:
                    tokens.append((tk.text, offset + float(tk.start_ts)))
            offset += len(a) / self.sample_rate
            parts.append(a)
        if not parts:
            return np.zeros(0, dtype=np.float32), [], 0
        audio, cut = edges.shape(np.concatenate(parts), self.sample_rate, edges.ending(text))
        return audio, edges.word_starts(text, tokens, cut), int(len(audio) * 1000 / self.sample_rate)

    async def synthesize_timed(self, text: str, voice: str | None = None,
                               speed: float | None = None) -> tuple[np.ndarray, list[int], int]:
        """Like synthesize, plus when each word starts (ms) and the duration (ms); used by
        tts/player.SpeechPipeline so captions follow the voice. Calls: _synth_timed_sync on the runner."""
        await self._there()
        v, s = voice or self.voice, speed or self.speed
        return await self.runner(lambda: self._synth_timed_sync(text, v, s))

    async def synthesize(self, text: str, voice: str | None = None, speed: float | None = None) -> np.ndarray:
        """Synthesize text on the runner, using the current voice/speed unless overridden.

        Calls: _synth_sync through self.runner (the MLX worker at audio priority).
        Needs: a loaded model.
        """
        await self._there()
        v, s = voice or self.voice, speed or self.speed
        return await self.runner(lambda: self._synth_sync(text, v, s))

    async def _there(self) -> None:
        """Wait for the model while it loads; if that fails, the call after this one says so. Calls: nothing."""
        if self.model is None and self.loading is not None:
            await asyncio.wait({self.loading})
