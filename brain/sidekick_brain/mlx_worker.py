"""Single thread that runs every MLX computation in the brain.

MLX graph evaluation is not safe to drive from several Python threads at once,
and the LLM, Parakeet and Kokoro all use MLX. Every MLX job goes through this
worker. Jobs are small (one prefill chunk, one decode step, one TTS chunk), so a
priority queue lets interactive work (speech-to-text, text-to-speech, talk
decoding) cut in between the steps of slower work (prefill, background calls).
"""

from __future__ import annotations

import asyncio
import heapq
import itertools
import threading
from concurrent.futures import Future
from typing import Any, Callable

# Lower number runs first.
PRIO_AUDIO = 0  # STT feed/finalize, TTS synthesis
PRIO_TALK = 1  # talk decoding
PRIO_PREFILL = 2  # prompt prefill chunks
PRIO_BACKGROUND = 3  # summaries, scene generation, agents


class MLXWorker:
    def __init__(self, name: str = "mlx-worker") -> None:
        self._heap: list[tuple[int, int, Callable[[], Any], Future]] = []
        self._seq = itertools.count()
        self._cv = threading.Condition()
        self._stopped = False
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while True:
            with self._cv:
                while not self._heap and not self._stopped:
                    self._cv.wait()
                if self._stopped and not self._heap:
                    return
                _, _, fn, fut = heapq.heappop(self._heap)
            if not fut.set_running_or_notify_cancel():
                continue
            try:
                fut.set_result(fn())
            except BaseException as exc:  # noqa: BLE001 - forwarded to the awaiting coroutine
                fut.set_exception(exc)

    def submit(self, fn: Callable[[], Any], prio: int = PRIO_BACKGROUND) -> Future:
        fut: Future = Future()
        with self._cv:
            heapq.heappush(self._heap, (prio, next(self._seq), fn, fut))
            self._cv.notify()
        return fut

    async def run(self, fn: Callable[[], Any], prio: int = PRIO_BACKGROUND) -> Any:
        return await asyncio.wrap_future(self.submit(fn, prio))

    def run_sync(self, fn: Callable[[], Any], prio: int = PRIO_BACKGROUND) -> Any:
        if threading.current_thread() is self._thread:
            return fn()
        return self.submit(fn, prio).result()

    def stop(self) -> None:
        with self._cv:
            self._stopped = True
            self._cv.notify_all()


_default: MLXWorker | None = None


def default_worker() -> MLXWorker:
    global _default
    if _default is None:
        _default = MLXWorker()
    return _default
