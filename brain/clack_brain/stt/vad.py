"""Near-silence guard (BUILD.md 9.5). Pure.

Per 20 ms frame RMS. The threshold adapts to the noise floor: the 20th
percentile of frame RMS seen so far times a factor, never below an absolute
minimum. If speech frames total under 250 ms, the turn counts as empty.

Calls: numpy only.
Needs: nothing from other Sidekick files.
Used by: stt/parakeet.py (one SpeechActivity per session; also feeds the mic level meter).
"""

from __future__ import annotations

import numpy as np


class SpeechActivity:
    """Running speech/silence measurement over 20 ms frames.

    Calls: numpy. Needs: float32 audio at `sample_rate` (16 kHz from the shell's mic).
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        frame_ms: int = 20,
        min_speech_ms: float = 250.0,
        abs_min_rms: float = 0.006,
        floor_factor: float = 3.0,
    ) -> None:
        """Set frame size and thresholds. Calls: nothing. Needs: nothing from other files."""
        self.frame_len = sample_rate * frame_ms // 1000
        self.frame_ms = frame_ms
        self.min_speech_ms = min_speech_ms
        self.abs_min_rms = abs_min_rms
        self.floor_factor = floor_factor
        self.rms: list[float] = []
        self._rest = np.zeros(0, dtype=np.float32)

    def add(self, audio: np.ndarray) -> list[float]:
        """Add float32 audio; returns the RMS of each completed frame.

        Calls: numpy. Needs: nothing from other files; leftover samples wait for the next call.
        """
        buf = np.concatenate([self._rest, audio.astype(np.float32)])
        n = len(buf) // self.frame_len
        out = []
        for i in range(n):
            f = buf[i * self.frame_len : (i + 1) * self.frame_len]
            out.append(float(np.sqrt(np.mean(f * f)) + 1e-9))
        self._rest = buf[n * self.frame_len :]
        self.rms.extend(out)
        return out

    @property
    def threshold(self) -> float:
        """Speech threshold: 3x the 20th-percentile frame RMS, at least abs_min_rms.

        Calls: numpy.percentile. Needs: nothing from other files.
        """
        if not self.rms:
            return self.abs_min_rms
        floor = float(np.percentile(self.rms, 20))
        return max(self.abs_min_rms, floor * self.floor_factor)

    @property
    def speech_ms(self) -> float:
        """Milliseconds of frames above the threshold. Calls: threshold. Needs: nothing."""
        th = self.threshold
        return sum(1 for r in self.rms if r > th) * self.frame_ms

    @property
    def audio_ms(self) -> float:
        """Milliseconds of audio measured so far. Calls: nothing. Needs: nothing."""
        return len(self.rms) * self.frame_ms

    @property
    def level(self) -> float:
        """Recent level 0..1 for a UI meter.

        Calls: nothing. Needs: nothing; the value is sent to the shell's buddy mic ring.
        """
        if not self.rms:
            return 0.0
        return float(min(1.0, self.rms[-1] / 0.1))

    def is_empty(self) -> bool:
        """True when there was under 250 ms of speech (the turn is treated as silence).

        Calls: speech_ms. Needs: nothing from other files.
        """
        return self.speech_ms < self.min_speech_ms
