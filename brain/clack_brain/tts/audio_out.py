"""The speaker, in a process of its own (fixes.md entry 15).

CoreAudio asks for the next 20 ms of audio on a real-time thread, and sounddevice answers from a
Python callback, so the callback needs the GIL. In the brain process the GIL is shared with token
decoding, Kokoro synthesis, grounding and zooms, and with all of them running the callback waited up to
400 ms (scratchpad probe, 2026-11-25) against a device buffer of about 30 ms: the voice crackled and
dropped out. In this process the callback shares the GIL only with a pipe reader and a sender, so it is
never late.

Started by AudioPlayer as `python -c "...audio_out import main; main()" CMD_FD EVT_FD RATE BLOCK LATENCY`,
a plain subprocess (not multiprocessing spawn, which would re-import the brain's __main__), with
stdin closed so it never holds the brain's lifeline.

Protocol (multiprocessing Connections over two os.pipe()s, one each way):
  brain -> here: ("enqueue", gen, seq, tag, float32 bytes), ("clear", gen), ("close",)
  here -> brain: ("ready",) or ("error", text) once at start; ("start", gen, tag) when a segment's first
      sample is heard (timed from CoreAudio's output clock, so the buddy and captions keep step with the
      voice whatever the buffer); ("drained", gen, seq) when the queue has run empty and its last sample
      is heard (seq = the last segment played);
      ("tick", callbacks, worst callback gap in ms) every 0.2 s.
A segment from before the latest "clear" (an older gen) is never reported.

Calls: sounddevice.OutputStream, numpy. Needs: nothing from other Clack files.
Used by: tts/player.AudioPlayer (starts main in a subprocess).
"""

from __future__ import annotations

import collections
import queue
import threading
import time


def interactive_qos() -> None:
    """Ask macOS to schedule the calling thread as user-interactive. The audio callback needs this
    process's GIL; if a thread holding it for a moment is paused because the Mac is busy (a browser
    playing video, an editor, the brain's model work), the callback waits for it. Calls:
    pthread_set_qos_class_self_np through ctypes; does nothing where that is missing."""
    try:
        import ctypes

        ctypes.CDLL(None).pthread_set_qos_class_self_np(0x21, 0)  # QOS_CLASS_USER_INTERACTIVE
    except Exception:  # noqa: BLE001
        pass


def serve(cmd, evt, sample_rate: int, blocksize: int, latency) -> None:
    """Run the output stream until "close" or until the brain goes away (the pipe closes).

    Calls: interactive_qos, sounddevice.OutputStream, numpy. Needs: the two pipe ends from AudioPlayer.
    """
    import numpy as np

    interactive_qos()

    q: collections.deque[list] = collections.deque()  # [gen, seq, tag, audio, pos]
    lock = threading.Lock()
    events: queue.SimpleQueue = queue.SimpleQueue()
    st = {"gen": 0, "playing": False, "callbacks": 0, "last": None, "gap": 0.0, "done_seq": 0}

    def callback(outdata, frames, time_info, status) -> None:  # real-time audio thread
        now = time.perf_counter()
        if st["last"] is not None:
            st["gap"] = max(st["gap"], now - st["last"])
        st["last"] = now
        st["callbacks"] += 1
        out = outdata[:, 0]
        filled = 0
        # When this block will be heard: CoreAudio's own clock, so "start" is reported as the sentence is
        # heard rather than when it goes into the device buffer (which would put the buddy and the
        # captions a buffer's length ahead of the voice).
        ahead = time_info.outputBufferDacTime - time_info.currentTime
        ahead = ahead if 0.0 <= ahead < 1.0 else stream_latency[0]
        with lock:
            while filled < frames and q:
                item = q[0]
                gen, seq, tag, audio, pos = item
                if pos == 0:
                    events.put((now + ahead + filled / sample_rate, ("start", gen, tag)))
                n = min(frames - filled, len(audio) - pos)
                out[filled:filled + n] = audio[pos:pos + n]
                filled += n
                item[4] = pos + n
                if item[4] >= len(audio):
                    q.popleft()
                    st["done_seq"] = seq
            if filled < frames:
                out[filled:] = 0
            if st["playing"] and not q:
                st["playing"] = False
                events.put((now + ahead + filled / sample_rate, ("drained", st["gen"], st["done_seq"])))

    stream_latency = [0.0]
    try:
        import sounddevice as sd

        stream = sd.OutputStream(samplerate=sample_rate, channels=1, dtype="float32", callback=callback,
                                 blocksize=blocksize, latency=latency)
        stream_latency[0] = float(stream.latency or 0.0)
        stream.start()
    except Exception as exc:  # noqa: BLE001
        evt.send(("error", f"{type(exc).__name__}: {exc}"))
        return
    evt.send(("ready",))

    stop = threading.Event()

    def sender() -> None:
        """Pass each event to the brain when its audio is heard, and a tick every 0.2 s (the brain's stall
        watchdog counts them). Events stay in order: each is due no earlier than the one before it."""
        interactive_qos()
        pending: collections.deque = collections.deque()  # (due perf_counter, event)
        next_tick = time.perf_counter() + 0.2
        try:
            while not stop.is_set():
                now = time.perf_counter()
                while pending and pending[0][0] <= now:
                    evt.send(pending.popleft()[1])
                if now >= next_tick:
                    gap, st["gap"] = st["gap"], 0.0
                    evt.send(("tick", st["callbacks"], round(gap * 1000, 1)))
                    next_tick = now + 0.2
                wake = min(next_tick, pending[0][0]) if pending else next_tick
                try:
                    pending.append(events.get(timeout=max(0.0, wake - time.perf_counter())))
                except queue.Empty:
                    pass
        except (OSError, EOFError, BrokenPipeError):
            stop.set()

    threading.Thread(target=sender, name="clack-audio-events", daemon=True).start()
    try:
        while not stop.is_set():
            msg = cmd.recv()
            if msg[0] == "enqueue":
                _, gen, seq, tag, data = msg
                with lock:
                    if gen == st["gen"]:
                        q.append([gen, seq, tag, np.frombuffer(data, dtype=np.float32), 0])
                        st["playing"] = True
            elif msg[0] == "clear":
                with lock:
                    q.clear()
                    st["gen"] = msg[1]
                    st["playing"] = False
                # events of the cleared audio still waiting to be "heard" carry the old gen; the brain ignores them
            elif msg[0] == "close":
                break
    except (EOFError, OSError):
        pass  # the brain is gone
    stop.set()


def main() -> None:
    """Subprocess entry: wrap the inherited pipe ends and serve, then end at once. The stream is not stopped first: CoreAudio can lock
    up in that (seen 2026-12-24: two hours, without a brain, the output still open), and so can what sounddevice does when Python
    ends. There is nothing to save here, and macOS closes the output of a process that is gone.
    Calls: serve, os._exit. Needs: argv from AudioPlayer."""
    import os
    import sys
    from multiprocessing.connection import Connection

    cmd_fd, evt_fd, rate, block, latency = sys.argv[1:6]
    lat = latency if latency in ("low", "high") else float(latency)
    serve(Connection(int(cmd_fd), writable=False), Connection(int(evt_fd), readable=False), int(rate), int(block), lat)
    os._exit(0)
