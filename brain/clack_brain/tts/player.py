"""Audio playback and the streaming speech pipeline (BUILD.md 9.4).

Pipeline: chunk queue -> synth worker (synthesizes chunk k+1 while k plays)
-> player (sounddevice OutputStream). On the first sample of chunk k the
`on_start(k)` callback fires. When the queue is empty and the producer has
called `end()`, `on_done()` fires once.

No Clack-specific imports (reusable).

Calls: sounddevice (CoreAudio output on macOS), numpy, a TTSEngine's synthesize
    (tts/kokoro.py in practice).
Needs: nothing from other Clack files; callers pass the TTS engine, the
    player and the start/done callbacks.
Used by: runtime.ModelManager (owns the single AudioPlayer), turn.py
    (one SpeechPipeline per spoken reply; on_start sends speech.sentence_start,
    which is what makes the shell show POINTs and drawings in sync with speech).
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
    """Callback-driven output stream with tagged segments.

    Calls: sounddevice.OutputStream. Needs: the sample rate of the TTS engine (24 kHz).
    """

    def __init__(self, sample_rate: int = 24000) -> None:
        """Set up the queue; the output stream opens on the first enqueue.

        Calls: nothing. Needs: nothing; SpeechPipeline installs the segment-start and drained callbacks.
        """
        self.sample_rate = sample_rate
        self.on_segment_start: Callable[[Any], None] | None = None
        self.on_drained: Callable[[], None] | None = None
        self._q: collections.deque[list] = collections.deque()  # [tag, audio, pos]
        self._lock = threading.Lock()
        self._stream = None
        self._playing = False
        self.callbacks = 0  # incremented by the audio thread; a stalled device stops counting

    def open(self) -> None:
        """Open the output stream now rather than on the first enqueue (runtime.ModelManager does this as
        soon as the voice is loaded), so the first reply plays like every later one. No-op if open.
        Calls: _ensure_stream. Needs: an output device; raises if it cannot be opened.
        """
        self._ensure_stream()

    def _ensure_stream(self) -> None:
        """Open and start the low-latency output stream (20 ms blocks) if needed.

        Calls: sounddevice.OutputStream. Needs: an output device.
        """
        if self._stream is not None:
            return
        import sounddevice as sd

        self._stream = sd.OutputStream(
            samplerate=self.sample_rate, channels=1, dtype="float32", callback=self._callback,
            blocksize=480, latency="low",
        )
        self._stream.start()

    def _callback(self, outdata, frames, time_info, status) -> None:  # audio thread
        """Audio-thread callback: copy queued audio out, report segment starts and drain.

        Calls: on_segment_start(tag), on_drained(). Needs: nothing from other files.
        """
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
                drained = True
        for tag in started:
            if self.on_segment_start:
                self.on_segment_start(tag)
        if drained and self.on_drained:
            self.on_drained()

    def enqueue(self, tag: Any, audio: np.ndarray) -> None:
        """Queue a tagged audio segment (empty audio still reports its start).

        Calls: _ensure_stream, on_segment_start. Needs: float32 audio at sample_rate.
        """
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
        """Stop immediately and drop everything queued.

        Calls: nothing. Needs: nothing; used for interrupts (Esc / new chord).
        """
        with self._lock:
            self._q.clear()
            self._playing = False

    @property
    def busy(self) -> bool:
        """True while audio is queued. Calls: nothing. Needs: nothing."""
        with self._lock:
            return bool(self._q)

    def restart(self) -> None:
        """Drop the stream so the next enqueue opens a fresh one (after a device stall).

        Calls: clear, close. Needs: nothing.
        """
        self.clear()
        self.close()

    def close(self) -> None:
        """Stop and close the output stream. Calls: sounddevice stream stop/close. Needs: nothing."""
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:  # noqa: BLE001
                pass
            self._stream = None


class SpeechPipeline:
    """One per spoken reply. Feed chunks with `say(idx, text)`, then `end()`.

    With a TTS engine that has synthesize_timed (Kokoro), `timings[idx]` holds when each word of
    sentence idx starts and how long it lasts, ready when on_start(idx) fires (captions use it).

    If `tts` is None (captions only), `on_start` fires as chunks arrive with a
    reading delay of `ms_per_word` per word between them.

    Calls: TTSEngine.synthesize, AudioPlayer. Needs: on_start / on_done (and
        optional on_error) callbacks from turn.py.
    """

    STALL_S = 1.5  # no audio callbacks for this long while audio is queued = device stalled

    def __init__(self, tts: TTSEngine | None, player: AudioPlayer | None,
                 on_start: Callable[[int], Any], on_done: Callable[[], Any],
                 voice: str | None = None, speed: float | None = None, ms_per_word: float = 60.0,
                 on_error: Callable[[str], Any] | None = None) -> None:
        """Start the synthesis worker and (with a player) the stall watchdog.

        Calls: asyncio.create_task(_worker / _watchdog). Needs: a running event loop;
            tts=None or player=None means captions only (voice.tts_enabled off).
        """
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
        self.timings: dict[int, tuple[list[int], int]] = {}  # idx -> (word start ms, duration ms)
        self.synth_times: dict[int, tuple[float, float]] = {}  # idx -> (synthesis asked, done), monotonic s (metrics)
        self._task = asyncio.create_task(self._worker())
        self._watch = asyncio.create_task(self._watchdog()) if player is not None else None

    def say(self, idx: int, text: str) -> None:
        """Queue sentence idx for speaking. Calls: nothing. Needs: chunks from tts/chunker.py."""
        if not self._cancelled:
            self._chunks.put_nowait((idx, text))

    def end(self) -> None:
        """No more sentences are coming. Calls: nothing. Needs: nothing."""
        self._ended = True
        self._chunks.put_nowait(None)

    def cancel(self) -> None:
        """Stop speaking now (interrupt). Calls: AudioPlayer.clear, Task.cancel. Needs: nothing."""
        self._cancelled = True
        if self.player:
            self.player.clear()
        self._task.cancel()
        if self._watch:
            self._watch.cancel()

    async def _watchdog(self) -> None:
        """If the output device stops calling back while audio is queued, finish the reply as captions only.

        The stall clock only runs while audio is queued. Before the first sentence is queued there may be
        no output stream at all (nothing calls back), and that wait must not count: at startup the first
        sentence arrives seconds after the reply starts, and opening the output then blocks the event loop
        for a moment, so the first check came right after it was queued and saw "no callbacks for seconds".

        Calls: AudioPlayer.restart, on_error, on_start, _maybe_done. Needs: nothing else.
        """
        try:
            last_count, last_change = -1, time.monotonic()
            while not self._done_sent and not self._cancelled:
                await asyncio.sleep(0.25)
                p = self.player
                if p is None:
                    return
                if p.callbacks != last_count or not p.busy:
                    last_count, last_change = p.callbacks, time.monotonic()
                    continue
                if time.monotonic() - last_change > self.STALL_S:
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
        """Audio thread: first sample of a sentence played; hop to the event loop for on_start.

        Calls: loop.call_soon_threadsafe(on_start). Needs: nothing else.
        """
        if self._cancelled or self.player is None:
            return
        self._started.add(tag)
        self.loop.call_soon_threadsafe(self.on_start, tag)

    def _drained(self) -> None:
        """Audio thread: queue ran empty; check on the event loop whether the reply is done.

        Calls: loop.call_soon_threadsafe(_maybe_done). Needs: nothing.
        """
        self.loop.call_soon_threadsafe(self._maybe_done)

    def _maybe_done(self) -> None:
        """Fire on_done once, when everything has been synthesized and played.

        Calls: on_done. Needs: nothing.
        """
        if self._done_sent or self._cancelled:
            return
        if self._ended and self._chunks.empty() and (self.player is None or not self.player.busy) and self._outstanding == 0:
            self._done_sent = True
            self.on_done()

    async def _worker(self) -> None:
        """Synthesize each queued sentence and hand it to the player (or pace captions).

        Calls: TTSEngine.synthesize, AudioPlayer.enqueue, on_start, _maybe_done.
        Needs: nothing else.
        """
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
                    self.on_start(idx)
                    await asyncio.sleep(len(text.split()) * self.ms_per_word / 1000)
                    continue
                t_asked = time.monotonic()
                try:
                    timed = getattr(self.tts, "synthesize_timed", None)
                    if timed is not None:
                        audio, marks, dur = await timed(text, self.voice, self.speed)
                        self.timings[idx] = (marks, dur)
                    else:
                        audio = await self.tts.synthesize(text, self.voice, self.speed)
                finally:
                    self._outstanding -= 1
                self.synth_times[idx] = (t_asked, time.monotonic())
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
