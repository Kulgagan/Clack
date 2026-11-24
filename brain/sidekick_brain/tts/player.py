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
        self.callbacks = 0  # incremented by the audio thread; a stalled device stops counting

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
        self.callbacks += 1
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

    def restart(self) -> None:
        """Drop the stream so the next enqueue opens a fresh one (after a device stall)."""
        self.clear()
        self.close()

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

    STALL_S = 1.5  # no audio callbacks for this long while audio is queued = device stalled

    def __init__(self, tts: TTSEngine | None, player: AudioPlayer | None,
                 on_start: Callable[[int], Any], on_done: Callable[[], Any],
                 voice: str | None = None, speed: float | None = None, ms_per_word: float = 60.0,
                 on_error: Callable[[str], Any] | None = None) -> None:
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
        self.on_error = on_error
        self._enqueued: list[tuple[int, str]] = []
        self._started: set[int] = set()
        self._task = asyncio.create_task(self._worker())
        self._watch = asyncio.create_task(self._watchdog()) if player is not None else None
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
        if self._watch:
            self._watch.cancel()

    async def _watchdog(self) -> None:
        """If the output device stops calling back, finish the reply as captions only."""
        try:
            last_count, last_change = -1, time.monotonic()
            while not self._done_sent and not self._cancelled:
                await asyncio.sleep(0.25)
                p = self.player
                if p is None:
                    return
                if p.callbacks != last_count:
                    last_count, last_change = p.callbacks, time.monotonic()
                    continue
                if p.busy and time.monotonic() - last_change > self.STALL_S:
                    log.warning("audio output stalled; continuing with captions only")
                    p.restart()
                    self.player = None
                    self.tts = None
                    if self.on_error:
                        self.on_error("Audio output is not responding, showing captions only.")
                    for idx, text in self._enqueued:
                        if idx not in self._started:
                            self._started.add(idx)
                            self.on_start(idx)
                            await asyncio.sleep(len(text.split()) * self.ms_per_word / 1000)
                    self._maybe_done()
                    return
        except asyncio.CancelledError:
            pass

    # called from the audio thread
    def _segment_started(self, tag: Any) -> None:
        if self._cancelled or self.player is None:
            return
        self._started.add(tag)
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
                if self.player is None:  # the watchdog switched to captions only
                    self.on_start(idx)
                    await asyncio.sleep(len(text.split()) * self.ms_per_word / 1000)
                    continue
                self._enqueued.append((idx, text))
                self.player.enqueue(idx, audio)
            if self.tts is None or self.player is None or not self.player.busy:
                self._maybe_done()
        except asyncio.CancelledError:
            pass
        except Exception:  # noqa: BLE001
            log.exception("speech pipeline failed")
            self._maybe_done()
