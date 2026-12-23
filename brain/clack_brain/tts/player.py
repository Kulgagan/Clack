"""Audio playback and the streaming speech pipeline (BUILD.md 9.4).

Pipeline: chunk queue -> synth worker (synthesizes chunk k+1 while k plays)
-> player (a sounddevice OutputStream in its own process, tts/audio_out.py). On the first sample of chunk k the
`on_start(k)` callback fires. When the queue is empty and the producer has
called `end()`, `on_done()` fires once.

No Clack-specific imports (reusable).

Calls: tts/audio_out.py (CoreAudio output on macOS, in a spawned process), numpy, a TTSEngine's synthesize
    (tts/kokoro.py in practice).
Needs: nothing from other Clack files; callers pass the TTS engine, the
    player and the start/done callbacks.
Used by: runtime.ModelManager (owns the single AudioPlayer), turn.py
    (one SpeechPipeline per spoken reply; on_start sends speech.sentence_start,
    which is what makes the shell show POINTs and drawings in sync with speech).
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import Any, Callable

import numpy as np

from .base import TTSEngine

log = logging.getLogger(__name__)


class AudioPlayer:
    """Tagged audio segments played by the speaker process (tts/audio_out.py).

    The output stream lives in a process of its own so that its callback never waits for this
    process's GIL (fixes.md entry 15). Here: send segments, and turn the process's events back into
    on_segment_start / on_drained calls, `busy` and the `callbacks` count the stall watchdog reads.

    Calls: a subprocess running tts.audio_out.main. Needs: the TTS engine's sample rate (24 kHz).
    """

    BLOCKSIZE = 480  # 20 ms at 24 kHz
    LATENCY = 0.15   # s of device buffer: covers a busy Mac pausing the speaker process (116 ms seen)
    LATE_MS = 60.0   # a gap between audio callbacks longer than this is logged (an audible dropout)

    def __init__(self, sample_rate: int = 24000) -> None:
        """Set up; the speaker process starts on open() or the first enqueue.

        Calls: nothing. Needs: nothing; SpeechPipeline installs the segment-start and drained callbacks.
        """
        self.sample_rate = sample_rate
        self.on_segment_start: Callable[[Any], None] | None = None
        self.on_drained: Callable[[], None] | None = None
        self._lock = threading.Lock()
        self._proc = None
        self._cmd = None
        self._evt = None
        self._gen = 0       # bumped by clear(); events from an older gen are ignored
        self._sent_seq = 0  # segments sent
        self._done_seq = 0  # segments played (or dropped by clear)
        self._stale = False  # opened on an output device that is not the Mac's any more
        self.callbacks = 0  # the speaker process's callback count (ticks); a stalled device stops counting
        self.worst_gap_ms = 0.0  # longest gap between audio callbacks seen while playing

    def open(self) -> None:
        """Start the speaker process now rather than on the first enqueue (runtime.ModelManager does this as
        soon as the voice is loaded), so the first reply plays like every later one. No-op if running.
        Calls: _ensure_stream. Needs: an output device; raises if it cannot be opened.
        """
        self._ensure_stream()

    def _ensure_stream(self) -> None:
        """Start the speaker process and wait (up to 10 s) until its output stream is open.

        Calls: subprocess running tts.audio_out.main, a reader thread (_read). Needs: an output device.
        """
        if self._stale and not self.busy:
            self._stale = False
            self.close()
        if self._proc is not None and self._proc.poll() is None:
            return
        import os
        import subprocess
        import sys
        from multiprocessing.connection import Connection

        self.close()
        cmd_r, cmd_w = os.pipe()
        evt_r, evt_w = os.pipe()
        code = "from clack_brain.tts.audio_out import main; main()"
        proc = subprocess.Popen(
            [sys.executable, "-c", code, str(cmd_r), str(evt_w), str(self.sample_rate), str(self.BLOCKSIZE), str(self.LATENCY)],
            pass_fds=(cmd_r, evt_w), stdin=subprocess.DEVNULL, close_fds=True)
        os.close(cmd_r)
        os.close(evt_w)
        cmd_w, evt_r = Connection(cmd_w, readable=False), Connection(evt_r, writable=False)
        if not evt_r.poll(10):
            proc.kill()
            raise RuntimeError("the audio output process did not start")
        try:
            first = evt_r.recv()
        except EOFError:
            first = ("error", f"exited with code {proc.wait(1)}")
        if first[0] != "ready":
            proc.wait(1)
            raise RuntimeError(f"could not open the audio output: {first[1] if len(first) > 1 else first}")
        self._proc, self._cmd, self._evt = proc, cmd_w, evt_r
        with self._lock:
            self._done_seq = self._sent_seq  # whatever an earlier process held is gone
            gen = self._gen
        self._send(("clear", gen))  # a new process starts at gen 0; bring it to ours, or it drops everything
        threading.Thread(target=self._read, args=(evt_r,), name="clack-audio-reader", daemon=True).start()

    def _read(self, evt) -> None:  # reader thread
        """Turn the speaker process's events into callbacks, `busy` and the tick count.

        Calls: on_segment_start(tag), on_drained(). Needs: the event pipe from _ensure_stream.
        """
        while True:
            try:
                ev = evt.recv()
            except (EOFError, OSError):
                return  # the process ended: ticks stop and the watchdog notices if audio is queued
            kind = ev[0]
            if kind == "tick":
                self.callbacks = ev[1]
                if ev[2] > self.LATE_MS and self.busy:
                    self.worst_gap_ms = max(self.worst_gap_ms, ev[2])
                    log.warning("audio callback %.0f ms late (dropout)", ev[2])
            elif kind == "start":
                if ev[1] == self._gen and self.on_segment_start:
                    self.on_segment_start(ev[2])
            elif kind == "drained":
                with self._lock:
                    if ev[1] != self._gen:
                        continue
                    self._done_seq = max(self._done_seq, ev[2])
                if self.on_drained:
                    self.on_drained()

    def _send(self, msg) -> None:
        """Send a command to the speaker process; a dead process is noticed by the watchdog. Calls: Connection.send."""
        try:
            if self._cmd is not None:
                self._cmd.send(msg)
        except (OSError, BrokenPipeError, ValueError):
            log.warning("audio output process is gone")

    def enqueue(self, tag: Any, audio: np.ndarray) -> None:
        """Queue a tagged audio segment (empty audio still reports its start).

        Calls: _ensure_stream, _send, on_segment_start. Needs: float32 audio at sample_rate.
        """
        if len(audio) == 0:
            # still report the segment so captions advance
            if self.on_segment_start:
                self.on_segment_start(tag)
            return
        self._ensure_stream()
        data = np.ascontiguousarray(audio, dtype=np.float32).tobytes()
        with self._lock:
            self._sent_seq += 1
            msg = ("enqueue", self._gen, self._sent_seq, tag, data)
        self._send(msg)

    def clear(self) -> None:
        """Stop immediately and drop everything queued.

        Calls: _send. Needs: nothing; used for interrupts (Esc / new chord).
        """
        with self._lock:
            self._gen += 1
            self._done_seq = self._sent_seq
            gen = self._gen
        self._send(("clear", gen))

    @property
    def busy(self) -> bool:
        """True while audio is queued or playing. Calls: nothing. Needs: nothing."""
        with self._lock:
            return self._sent_seq > self._done_seq

    def restart(self) -> None:
        """Drop the speaker process so the next enqueue starts a fresh one (after a device stall).

        Calls: clear, close. Needs: nothing.
        """
        self.clear()
        self.close()

    def device_changed(self) -> None:
        """The Mac's sound output is another one now (headphones came or went): the speaker process stays on the one it opened, so
        the next reply starts a new one. What is playing is not cut off. Calls: restart. Needs: nothing."""
        self._stale = True
        if not self.busy:
            self._stale = False
            self.close()

    def close(self) -> None:
        """Stop the speaker process. Calls: _send("close"), Popen.wait / kill. Needs: nothing."""
        proc, self._proc = self._proc, None
        if proc is None:
            return
        self._send(("close",))
        try:
            proc.wait(1.0)
        except Exception:  # noqa: BLE001
            proc.kill()
        for c in (self._cmd, self._evt):
            try:
                c.close()
            except Exception:  # noqa: BLE001
                pass
        self._cmd = self._evt = None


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

        Only this pipeline's sentence indexes count: the player keeps the last reply's callback, so a line
        spoken outside a reply (Brain.speak, tag "speak") also lands here and is not a sentence of it.

        Calls: loop.call_soon_threadsafe(on_start). Needs: nothing else.
        """
        if self._cancelled or self.player is None or not isinstance(tag, int):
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
                    self.synth_times[idx] = (t_asked, time.monotonic())
                    if self._cancelled:
                        return
                    if self.player is not None:
                        opener = getattr(self.player, "open", None)
                        if opener is not None:  # starting the speaker process can take seconds: not on the event loop
                            await asyncio.to_thread(opener)
                            if self._cancelled:
                                return
                        self._enqueued.append((idx, text))
                        self.player.enqueue(idx, audio)
                        continue
                except Exception:  # noqa: BLE001  (no speaker, or the voice failed)
                    # The rest of the reply is shown instead of spoken. This used to end the worker without ending the reply:
                    # Clack then "spoke" in silence, without captions, for up to five minutes.
                    log.exception("could not speak a sentence; captions only for the rest of this reply")
                    self.timings.pop(idx, None)
                    self.tts = None
                    if self.player is not None and not self.player.busy:
                        self.player = None  # else what is queued still plays, and ends the reply
                    if self.on_error:
                        self.on_error("I can't play sound right now, so I'm showing the words instead. Check the sound output in Control Center.")
                finally:
                    self._outstanding -= 1
                # the watchdog switched to captions only, or speaking just failed
                if idx not in self._started:
                    self._started.add(idx)
                    self.on_start(idx)
                await asyncio.sleep(len(text.split()) * self.ms_per_word / 1000)
            if self.tts is None or self.player is None or not self.player.busy:
                self._maybe_done()
        except asyncio.CancelledError:
            pass
        except Exception:  # noqa: BLE001
            log.exception("speech pipeline failed")
            self._maybe_done()
