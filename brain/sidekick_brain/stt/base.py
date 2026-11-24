"""Speech-to-text interfaces (BUILD.md 9.5).

This package has no Sidekick-specific imports. Heavy work runs through an
injected `runner`: an async callable that executes a sync function (for example
on a dedicated MLX thread). The default is `asyncio.to_thread`.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Protocol

import numpy as np

Runner = Callable[[Callable[[], Any]], Awaitable[Any]]


async def default_runner(fn: Callable[[], Any]) -> Any:
    return await asyncio.to_thread(fn)


@dataclass
class STTResult:
    text: str
    speech_ms: float  # milliseconds of audio judged to be speech
    audio_ms: float
    empty: bool  # near-silence guard tripped


class STTSession(Protocol):
    async def feed(self, pcm16: bytes) -> str | None:
        """Add audio. Returns a new partial transcript when one is available."""

    async def finalize(self) -> STTResult: ...

    def cancel(self) -> None: ...


class STTEngine(Protocol):
    sample_rate: int

    async def load(self) -> None: ...

    def start_session(self) -> STTSession: ...

    async def transcribe(self, audio: np.ndarray) -> str:
        """One-shot transcription of float32 mono audio at `sample_rate`."""


def pcm16_to_float(pcm16: bytes) -> np.ndarray:
    return np.frombuffer(pcm16, dtype="<i2").astype(np.float32) / 32768.0
