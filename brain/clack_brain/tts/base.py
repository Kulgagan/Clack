"""Text-to-speech interfaces. No Sidekick-specific imports (reusable).

Defines the `TTSEngine` protocol that speech engines implement and the `Runner`
type used to run blocking synthesis off the event loop.

Calls: asyncio.to_thread (default runner), numpy (audio type).
Needs: nothing from other Sidekick files.
Used by: tts/kokoro.py (implements TTSEngine), tts/player.py (consumes it).
"""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable, Protocol

import numpy as np

Runner = Callable[[Callable[[], Any]], Awaitable[Any]]


async def default_runner(fn: Callable[[], Any]) -> Any:
    """Run a blocking function on a worker thread and await its result.

    Calls: asyncio.to_thread. Needs: nothing from other files.
    """
    return await asyncio.to_thread(fn)


class TTSEngine(Protocol):
    """Interface for a speech synthesizer (Kokoro implements it).

    Calls: nothing. Needs: implementers expose `sample_rate`, `load` and `synthesize`.
    """

    sample_rate: int

    async def load(self) -> None:
        """Load model weights. Calls/Needs: defined by the implementation."""
        ...

    async def synthesize(self, text: str, voice: str | None = None, speed: float | None = None) -> np.ndarray:
        """Float32 mono audio at `sample_rate`.

        Calls/Needs: defined by the implementation (tts/kokoro.py).
        """
