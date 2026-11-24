"""Text-to-speech interfaces. No Sidekick-specific imports (reusable)."""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable, Protocol

import numpy as np

Runner = Callable[[Callable[[], Any]], Awaitable[Any]]


async def default_runner(fn: Callable[[], Any]) -> Any:
    return await asyncio.to_thread(fn)


class TTSEngine(Protocol):
    sample_rate: int

    async def load(self) -> None: ...

    async def synthesize(self, text: str, voice: str | None = None, speed: float | None = None) -> np.ndarray:
        """Float32 mono audio at `sample_rate`."""
