"""Parakeet TDT speech-to-text via parakeet-mlx (BUILD.md 9.5).

Deviation from the build doc (see docs/reports/phase-0.md): `transcribe_stream`
was measured slower than real time on this machine (4.6 s of compute for a
2.75 s clip, 608 ms finalize, worse word error rate), while one offline pass over
a whole push-to-talk clip takes 220 to 270 ms with no errors. Sessions therefore
buffer audio, run an offline pass on release, and produce live partials by
re-transcribing the recent audio in the background every `partial_interval_s`.
Long hands-free dictation is committed in segments cut at pauses.

Calls: parakeet_mlx (from_pretrained, get_logmel, model.generate), mlx.core,
    stt.vad.SpeechActivity (silence guard and pause detection), stt.base helpers.
Needs: the Parakeet weights in the Hugging Face cache
    (mlx-community/parakeet-tdt-0.6b-v2), 16 kHz PCM16 audio from the shell's
    MicCapture.swift, and a runner on the shared MLX worker (runtime.ModelManager).
Used by: runtime.ModelManager (creates and loads it), turn.py and
    dictation/flow.py (one session per turn).
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any, Callable

import numpy as np

from .. import gpu_memory
from .base import Runner, STTResult, default_runner, pcm16_to_float
from .vad import SpeechActivity

log = logging.getLogger(__name__)

DEFAULT_MODEL = "mlx-community/parakeet-tdt-0.6b-v2"
SEGMENT_MAX_S = 25.0  # commit long audio in segments of at most this length
PARTIAL_WINDOW_S = 20.0


class ParakeetSTT:
    """The loaded Parakeet model: load, transcribe, and start_session for one utterance.

    Calls: parakeet_mlx. Needs: a runner on the MLX worker.
    """

    sample_rate = 16000

    @staticmethod
    def files() -> list[str]:
        """The Hub files parakeet_mlx.from_pretrained downloads (hub.ensure fetches them first).

        Calls: nothing. Needs: nothing.
        """
        return ["config.json", "model.safetensors"]

    def __init__(self, model_id: str = DEFAULT_MODEL, runner: Runner | None = None) -> None:
        """Store the model id and runner; nothing is loaded yet.

        Calls: nothing. Needs: the MLX runner from runtime.ModelManager.
        """
        self.model_id = os.path.expanduser(model_id)
        self.runner = runner or default_runner
        self.model: Any = None
        self.load_s: float | None = None

    async def load(self) -> None:
        """Load the model and warm its kernels with half a second of silence.

        Calls: parakeet_mlx.from_pretrained, _transcribe_sync (through the runner).
        Needs: the weights in the Hugging Face cache.
        """
        def _load():
            """Blocking load + warm-up on the MLX worker. Calls: from_pretrained, _transcribe_sync."""
            import mlx.core as mx
            import mlx.nn as nn
            from parakeet_mlx import from_pretrained

            gpu_memory.limit()
            t = time.monotonic()
            self.model = from_pretrained(self.model_id)
            # 8 bits: the same words on 24 of 24 test clips, 0.8 instead of 1.3 GB, a third faster. (4 bits changed 5 of them.)
            nn.quantize(self.model, bits=8, group_size=64,
                        class_predicate=lambda _, m: isinstance(m, nn.Linear) and m.weight.shape[-1] % 64 == 0)
            mx.eval(self.model.parameters())
            self._transcribe_sync(np.zeros(self.sample_rate // 2, dtype=np.float32))  # warm kernels
            self.load_s = time.monotonic() - t

        await self.runner(_load)

    def _transcribe_sync(self, audio: np.ndarray) -> str:
        """Blocking offline transcription of float32 audio (empty for under 0.1 s).

        Calls: parakeet_mlx.audio.get_logmel, self.model.generate, mlx.core.array.
        Needs: a loaded model; must run on the MLX worker thread.
        """
        import mlx.core as mx
        from parakeet_mlx.audio import get_logmel

        if len(audio) < self.sample_rate // 10:
            return ""
        mel = get_logmel(mx.array(audio), self.model.preprocessor_config)
        res = self.model.generate(mel)[0]
        return res.text.strip()

    async def transcribe(self, audio: np.ndarray) -> str:
        """One-shot transcription on the runner. Calls: _transcribe_sync. Needs: a loaded model."""
        return await self.runner(lambda: self._transcribe_sync(audio))

    def start_session(self, on_partial: Callable[[str], Any] | None = None, partial_interval_s: float = 1.0) -> "ParakeetSession":
        """Open a session for one utterance, with optional live partials.

        Calls: ParakeetSession(). Needs: an on_partial callback from turn.py or
            dictation/flow.py if live text is wanted.
        """
        return ParakeetSession(self, on_partial, partial_interval_s)


class ParakeetSession:
    """Buffers one utterance, produces background partials and a final transcript.

    Calls: ParakeetSTT._transcribe_sync (through its runner), SpeechActivity.
    Needs: the parent ParakeetSTT.
    """

    def __init__(self, stt: ParakeetSTT, on_partial: Callable[[str], Any] | None, partial_interval_s: float) -> None:
        """Start an empty buffer and a new silence detector.

        Calls: SpeechActivity(). Needs: the parent ParakeetSTT.
        """
        self.stt = stt
        self.sr = stt.sample_rate
        self.vad = SpeechActivity(self.sr)
        self.on_partial = on_partial
        self.partial_interval_s = partial_interval_s
        self.chunks: list[np.ndarray] = []
        self.n = 0  # samples received
        self.committed_text: list[str] = []
        self.committed_n = 0  # samples already turned into committed text
        self._partial_task: asyncio.Task | None = None
        self._last_partial_t = time.monotonic()
        self._last_partial = ""
        self._cancelled = False
        self._closed = False

    def _audio(self, start: int = 0) -> np.ndarray:
        """All buffered audio from sample `start` (compacts the chunk list).

        Calls: numpy. Needs: nothing from other files.
        """
        if not self.chunks:
            return np.zeros(0, dtype=np.float32)
        a = np.concatenate(self.chunks)
        self.chunks = [a]
        return a[start:]

    async def feed(self, pcm16: bytes) -> str | None:
        """Add audio (non-blocking). Partials arrive through `on_partial`.

        Calls: stt.base.pcm16_to_float, SpeechActivity.add, and starts _partial as a
            background task when enough new speech has arrived.
        Needs: PCM16 frames routed from the shell by server.py.
        """
        if self._cancelled or self._closed:
            return None
        audio = pcm16_to_float(pcm16)
        self.chunks.append(audio)
        self.n += len(audio)
        self.vad.add(audio)
        now = time.monotonic()
        busy = self._partial_task is not None and not self._partial_task.done()
        if (self.on_partial and not busy and now - self._last_partial_t >= self.partial_interval_s
                and self.n - self.committed_n > self.sr // 2 and self.vad.speech_ms > 200):
            self._last_partial_t = now
            self._partial_task = asyncio.create_task(self._partial())
        elif not self.on_partial and not busy and self.n - self.committed_n > SEGMENT_MAX_S * self.sr:
            # no live partials wanted (talk turns): still commit very long audio as it comes in,
            # so finalize has only the tail left to transcribe
            self._partial_task = asyncio.create_task(self._commit_in_background())
        return None

    async def peek(self) -> str:
        """What was said so far, once (a talk turn asks whether it is becoming an order). About 0.15 s of the GPU. "" when something else
        is being transcribed. finalize() waits for it like for a partial. Calls: _transcribe_sync via the runner."""
        if self._cancelled or self._closed or self._partial_task is not None and not self._partial_task.done():
            return ""
        audio = self._audio(self.committed_n)
        self._partial_task = asyncio.create_task(self.stt.runner(lambda: self.stt._transcribe_sync(audio)))
        return (await asyncio.shield(self._partial_task)) or ""

    async def _commit_in_background(self) -> None:
        """Commit long audio without producing a partial (sessions without on_partial).
        Calls: _commit_long. Needs: nothing else; finalize redoes anything left uncommitted."""
        try:
            await self._commit_long()
        except Exception:  # noqa: BLE001
            log.exception("background segment commit failed")

    def _pause_cut(self, start: int, end: int) -> int:
        """Pick a quiet 20 ms frame between start+60% and end to cut a long segment.

        Calls: nothing. Needs: per-frame RMS from SpeechActivity.
        """
        rms = self.vad.rms
        f = self.vad.frame_len
        lo, hi = (start + int((end - start) * 0.6)) // f, end // f
        if hi <= lo or hi > len(rms):
            return end
        idx = min(range(lo, hi), key=lambda i: rms[i])
        return idx * f

    async def _commit_long(self) -> None:
        """Turn audio older than SEGMENT_MAX_S into committed text (hands-free dictation).

        Calls: _pause_cut, _audio, ParakeetSTT._transcribe_sync via the runner.
        Needs: nothing from other files.
        """
        while self.n - self.committed_n > SEGMENT_MAX_S * self.sr:
            end = self._pause_cut(self.committed_n, self.committed_n + int(SEGMENT_MAX_S * self.sr))
            seg = self._audio()[self.committed_n:end]
            text = await self.stt.runner(lambda seg=seg: self.stt._transcribe_sync(seg))
            if text:
                self.committed_text.append(text)
            self.committed_n = end

    async def _partial(self) -> None:
        """Re-transcribe the last 20 s and report the full text so far if it changed.

        Calls: _commit_long, _transcribe_sync via the runner, the on_partial callback.
        Needs: an on_partial callback (sends stt.partial to the shell).
        """
        try:
            await self._commit_long()
            start = max(self.committed_n, self.n - int(PARTIAL_WINDOW_S * self.sr))
            audio = self._audio(start)
            text = await self.stt.runner(lambda: self.stt._transcribe_sync(audio))
            if self._cancelled or self._closed:
                return
            full = " ".join(self.committed_text + ([text] if text else [])).strip()
            if full and full != self._last_partial:
                self._last_partial = full
                r = self.on_partial(full)
                if asyncio.iscoroutine(r):
                    await r
        except Exception:  # noqa: BLE001
            log.exception("partial transcription failed")

    async def finalize(self) -> STTResult:
        """Wait for any partial, then transcribe the rest; empty if it was near-silence.

        Calls: _commit_long, _audio, _transcribe_sync via the runner, SpeechActivity.
        Needs: nothing from other files. Returns stt.base.STTResult.
        """
        self._closed = True
        if self._partial_task and not self._partial_task.done():
            try:
                await self._partial_task
            except Exception:  # noqa: BLE001
                pass
        if self._cancelled or self.vad.is_empty():
            return STTResult("", self.vad.speech_ms, self.vad.audio_ms, True)
        self._closed = False
        await self._commit_long()
        self._closed = True
        tail = self._audio(self.committed_n)
        text = await self.stt.runner(lambda: self.stt._transcribe_sync(tail)) if len(tail) else ""
        full = " ".join(self.committed_text + ([text] if text else [])).strip()
        return STTResult(full, self.vad.speech_ms, self.vad.audio_ms, not full)

    def cancel(self) -> None:
        """Stop the session and any running partial. Calls: asyncio Task.cancel. Needs: nothing."""
        self._cancelled = True
        if self._partial_task and not self._partial_task.done():
            self._partial_task.cancel()

    async def aclose(self) -> None:
        """Async alias for cancel. Calls: cancel. Needs: nothing."""
        self.cancel()

    def full_audio(self) -> np.ndarray:
        """Everything recorded (for debug saves). Calls: _audio. Needs: nothing."""
        return self._audio()
