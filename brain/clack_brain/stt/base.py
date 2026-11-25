"""Speech-to-text shared pieces (BUILD.md 9.5): the result type, the runner type, PCM conversion.

This package has no Clack-specific imports. Heavy work runs through an
injected `runner`: an async callable that executes a sync function (for example
on a dedicated MLX thread). The default is `asyncio.to_thread`.

Calls: asyncio.to_thread, numpy.
Needs: nothing from other Clack files.
Used by: stt/parakeet.py (returns STTResult; a session has feed / finalize / cancel / aclose),
    turn.py and dictation/flow.py (consume STTResult).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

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


def pcm16_to_float(pcm16: bytes) -> np.ndarray:
    """Convert little-endian 16-bit PCM bytes to float32 samples in [-1, 1).

    Calls: numpy. Needs: nothing from other files.
    """
    return np.frombuffer(pcm16, dtype="<i2").astype(np.float32) / 32768.0
