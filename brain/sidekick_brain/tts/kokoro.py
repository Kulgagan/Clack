"""Kokoro-82M through mlx-audio (BUILD.md 9.4)."""

from __future__ import annotations

import logging
import time
from typing import Any

import numpy as np

from .base import Runner, default_runner

log = logging.getLogger(__name__)

DEFAULT_MODEL = "mlx-community/Kokoro-82M-bf16"


class KokoroTTS:
    sample_rate = 24000

    def __init__(self, model_id: str = DEFAULT_MODEL, voice: str = "af_heart", speed: float = 1.0,
                 runner: Runner | None = None, lang_code: str = "a") -> None:
        self.model_id = model_id
        self.voice = voice
        self.speed = speed
        self.lang_code = lang_code
        self.runner = runner or default_runner
        self.model: Any = None
        self.load_s: float | None = None

    async def load(self) -> None:
        def _load():
            from mlx_audio.tts.utils import load_model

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

    def _synth_sync(self, text: str, voice: str, speed: float) -> np.ndarray:
        parts = []
        for res in self.model.generate(text=text, voice=voice, speed=speed, lang_code=self.lang_code, verbose=False):
            parts.append(np.asarray(res.audio, dtype=np.float32).reshape(-1))
        if not parts:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(parts)

    async def synthesize(self, text: str, voice: str | None = None, speed: float | None = None) -> np.ndarray:
        v, s = voice or self.voice, speed or self.speed
        return await self.runner(lambda: self._synth_sync(text, v, s))
