"""Speech-to-text interfaces (BUILD.md 9.5).

This package has no Sidekick-specific imports. Heavy work runs through an
injected `runner`: an async callable that executes a sync function (for example
on a dedicated MLX thread). The default is `asyncio.to_thread`.

Calls: asyncio.to_thread, numpy.
Needs: nothing from other Sidekick files.
Used by: stt/parakeet.py (implements STTEngine / STTSession), turn.py and
    dictation/flow.py (consume STTResult).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Protocol

import numpy as np

Runner = Callable[[Callable[[], Any]], Awaitable[Any]]


async def default_runner(fn: Callable[[], Any]) -> Any:
    """Run a blocking function on a worker thread and await its result.

    Calls: asyncio.to_thread. Needs: nothing from other files.
    """
    return await asyncio.to_thread(fn)


@dataclass
class STTResult:
    """Final transcript of one utterance plus how much of it was speech.

    Calls: nothing. Needs: filled in by stt/parakeet.py.
    """

    text: str
    speech_ms: float  # milliseconds of audio judged to be speech
    audio_ms: float
    empty: bool  # near-silence guard tripped


class STTSession(Protocol):
    """One utterance being recorded: feed audio, then finalize or cancel.

    Calls: nothing. Needs: implemented by stt/parakeet.py.
    """

    async def feed(self, pcm16: bytes) -> str | None:
        """Add audio. Returns a new partial transcript when one is available.

        Calls/Needs: defined by the implementation; audio is 16 kHz PCM16 from the shell.
        """

    async def finalize(self) -> STTResult:
        """Transcribe everything fed so far. Calls/Needs: defined by the implementation."""
        ...

    def cancel(self) -> None:
        """Drop the session without transcribing. Calls/Needs: defined by the implementation."""
        ...


class STTEngine(Protocol):
    """Interface for a speech recognizer (Parakeet implements it).

    Calls: nothing. Needs: implementers expose `sample_rate`, `load`,
        `start_session` and `transcribe`.
    """

    sample_rate: int

    async def load(self) -> None:
        """Load model weights. Calls/Needs: defined by the implementation."""
        ...

    def start_session(self) -> STTSession:
        """Begin a new utterance. Calls/Needs: defined by the implementation."""
        ...

    async def transcribe(self, audio: np.ndarray) -> str:
        """One-shot transcription of float32 mono audio at `sample_rate`.

        Calls/Needs: defined by the implementation.
        """


def pcm16_to_float(pcm16: bytes) -> np.ndarray:
    """Convert little-endian 16-bit PCM bytes to float32 samples in [-1, 1).

    Calls: numpy. Needs: nothing from other files.
    """
    return np.frombuffer(pcm16, dtype="<i2").astype(np.float32) / 32768.0
