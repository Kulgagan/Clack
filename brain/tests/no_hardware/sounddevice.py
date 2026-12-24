"""A speaker without a speaker: it asks for the next block in time, like CoreAudio, and throws the sound away.

The tests of the speaker process used the Mac's own output. With the lid closed macOS opens it and never asks for a sample, a Mac in a data
centre may have none, and three tests failed there for no fault of Clack's. The process, its pipes, its queue and its clock stay the real ones.

Used by: tests/conftest.py (puts this folder on the PYTHONPATH of every process a test starts).
"""

import threading
import time
from types import SimpleNamespace

import numpy as np


class OutputStream:
    """The part of sounddevice.OutputStream that tts/audio_out.py uses. Calls: the callback, every blocksize samples."""

    def __init__(self, samplerate, channels, dtype, callback, blocksize, latency):
        self.latency, self._block, self._each, self._callback = 0.02, blocksize or 480, (blocksize or 480) / samplerate, callback
        self._out, self._stop = np.zeros((self._block, channels), dtype), threading.Event()

    def _run(self):
        due = time.perf_counter()
        while not self._stop.is_set():
            now = time.perf_counter()
            self._callback(self._out, self._block, SimpleNamespace(outputBufferDacTime=now + self.latency, currentTime=now), None)
            due += self._each
            time.sleep(max(0.0, due - time.perf_counter()))

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._stop.set()

    close = stop
