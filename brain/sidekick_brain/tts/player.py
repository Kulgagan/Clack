"""Audio playback and the streaming speech pipeline (BUILD.md 9.4).

Pipeline: chunk queue -> synth worker (synthesizes chunk k+1 while k plays)
-> player (sounddevice OutputStream). On the first sample of chunk k the
`on_start(k)` callback fires. When the queue is empty and the producer has
called `end()`, `on_done()` fires once.

No Sidekick-specific imports (reusable).
"""

from __future__ import annotations

import asyncio
import collections
import logging
import threading
import time
from typing import Any, Callable

import numpy as np

from .base import TTSEngine

log = logging.getLogger(__name__)


class AudioPlayer:
    """Callback-driven output stream with tagged segments."""

    def __init__(self, sample_rate: int = 24000, on_segment_start: Callable[[Any], None] | None = None,
                 on_drained: Callable[[], None] | None = None, device: Any = None) -> None:
        self.sample_rate = sample_rate
        self.on_segment_start = on_segment_start
        self.on_drained = on_drained
        self.device = device
        self._q: collections.deque[list] = collections.deque()  # [tag, audio, pos]
        self._lock = threading.Lock()
        self._stream = None
        self._playing = False
        self._idle_since = time.monotonic()

    def _ensure_stream(self) -> None:
        if self._stream is not None:
            return
        import sounddevice as sd

        self._stream = sd.OutputStream(
            samplerate=self.sample_rate, channels=1, dtype="float32", callback=self._callback,
            blocksize=480, latency="low", device=self.device,
        )
        self._stream.start()

    def _callback(self, outdata, frames, time_info, status) -> None:  # audio thread
        out = outdata[:, 0]
        filled = 0
        started = []
        drained = False
        with self._lock:
            while filled < frames and self._q:
                item = self._q[0]
                tag, audio, pos = item
                if pos == 0:
                    started.append(tag)
                n = min(frames - filled, len(audio) - pos)
                out[filled : filled + n] = audio[pos : pos + n]
                filled += n
                item[2] = pos + n
                if item[2] >= len(audio):
                    self._q.popleft()
            if filled < frames:
                out[filled:] = 0
            if self._playing and not self._q:
                self._playing = False
                self._idle_since = time.monotonic()
                drained = True
        for tag in started:
            if self.on_segment_start:
                self.on_segment_start(tag)
        if drained and self.on_drained:
            self.on_drained()

    def enqueue(self, tag: Any, audio: np.ndarray) -> None:
        if len(audio) == 0:
            # still report the segment so captions advance
            if self.on_segment_start:
                self.on_segment_start(tag)
            return
        self._ensure_stream()
        with self._lock:
            self._q.append([tag, audio.astype(np.float32), 0])
            self._playing = True

    def clear(self) -> None:
        """Stop immediately and drop everything queued."""
        with self._lock:
            self._q.clear()
            self._playing = False

    @property
    def busy(self) -> bool:
        with self._lock:
            return bool(self._q)

    def close(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:  # noqa: BLE001
                pass
            self._stream = None


class SpeechPipeline:
    """One per spoken reply. Feed chunks with `say(idx, text)`, then `end()`.

    If `tts` is None (captions only), `on_start` fires as chunks arrive with a
    reading delay of `ms_per_word` per word between them.
    """

    def __init__(self, tts: TTSEngine | None, player: AudioPlayer | None,
                 on_start: Callable[[int], Any], on_done: Callable[[], Any],
                 voice: str | None = None, speed: float | None = None, ms_per_word: float = 60.0) -> None:
        self.tts = tts
        self.player = player
        self.on_start = on_start
        self.on_done = on_done
        self.voice = voice
        self.speed = speed
        self.ms_per_word = ms_per_word
        self.loop = asyncio.get_running_loop()
        self._chunks: asyncio.Queue = asyncio.Queue()
        self._ended = False
        self._cancelled = False
        self._done_sent = False
        self._outstanding = 0  # chunks synthesized but not yet finished playing
        self._task = asyncio.create_task(self._worker())
        self.t_first_audio: float | None = None

    def say(self, idx: int, text: str) -> None:
        if not self._cancelled:
            self._chunks.put_nowait((idx, text))

    def end(self) -> None:
        self._ended = True
        self._chunks.put_nowait(None)

    def cancel(self) -> None:
        self._cancelled = True
        if self.player:
            self.player.clear()
        self._task.cancel()

    # called from the audio thread
    def _segment_started(self, tag: Any) -> None:
        if self._cancelled:
            return
        if self.t_first_audio is None:
            self.t_first_audio = time.monotonic()
        self.loop.call_soon_threadsafe(self.on_start, tag)

    def _drained(self) -> None:
        self.loop.call_soon_threadsafe(self._maybe_done)

    def _maybe_done(self) -> None:
        if self._done_sent or self._cancelled:
            return
        if self._ended and self._chunks.empty() and (self.player is None or not self.player.busy) and self._outstanding == 0:
            self._done_sent = True
            self.on_done()

    async def _worker(self) -> None:
        if self.player:
            self.player.on_segment_start = self._segment_started
            self.player.on_drained = self._drained
        try:
            while True:
                item = await self._chunks.get()
                if item is None:
                    break
                idx, text = item
                self._outstanding += 1
                if self.tts is None:
                    self._outstanding -= 1
                    if self.t_first_audio is None:
                        self.t_first_audio = time.monotonic()
                    self.on_start(idx)
                    await asyncio.sleep(len(text.split()) * self.ms_per_word / 1000)
                    continue
                try:
                    audio = await self.tts.synthesize(text, self.voice, self.speed)
                finally:
                    self._outstanding -= 1
                if self._cancelled:
                    return
                self.player.enqueue(idx, audio)
            if self.tts is None or not self.player.busy:
                self._maybe_done()
        except asyncio.CancelledError:
            pass
        except Exception:  # noqa: BLE001
            log.exception("speech pipeline failed")
            self._maybe_done()
