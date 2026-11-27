"""Single thread that runs every MLX computation in the brain.

MLX graph evaluation is not safe to drive from several Python threads at once,
and the LLM, Parakeet and Kokoro all use MLX. Every MLX job goes through this
worker. Jobs are small (one prefill chunk, one decode step, one TTS chunk, a few
vision-tower blocks), so a priority queue lets interactive work (speech-to-text,
text-to-speech, talk decoding) cut in between the steps of slower work (prefill,
background calls). run_steps chains a series of such jobs on the worker thread itself.

Calls: threading, heapq, concurrent.futures (no Clack imports).
Needs: nothing from other Clack files.
Used by: server.py (default_worker), runtime.ModelManager (audio jobs at PRIO_AUDIO),
    llm/mlx_engine.py (prefill/decode jobs), llm/factory.py.
"""

from __future__ import annotations

import asyncio
import contextlib
import heapq
import itertools
import threading
from concurrent.futures import Future, InvalidStateError
from typing import Any, Callable, Generator

# Lower number runs first.
PRIO_AUDIO = 0  # STT feed/finalize, TTS synthesis
PRIO_TALK = 1  # talk decoding
PRIO_PREFILL = 2  # prompt prefill chunks
PRIO_BACKGROUND = 3  # summaries, scene generation, agents


class MLXWorker:
    """A daemon thread draining a priority queue of blocking MLX jobs.

    Calls: threading, heapq. Needs: callers to keep each job small so others can cut in.
    """

    def __init__(self, name: str = "mlx-worker") -> None:
        """Create the queue and start the worker thread. Calls: threading.Thread. Needs: nothing."""
        self._heap: list[tuple[int, int, Callable[[], Any], Future]] = []
        self._seq = itertools.count()
        self._cv = threading.Condition()
        self._stopped = False
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        """Worker loop: pop the lowest-priority-number job, run it, set its future.

        Calls: the queued job functions. Needs: nothing from other files.
        """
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
        """Queue a job and return a concurrent Future (FIFO within one priority).

        Calls: heapq.heappush. Needs: nothing from other files.
        """
        fut: Future = Future()
        with self._cv:
            heapq.heappush(self._heap, (prio, next(self._seq), fn, fut))
            self._cv.notify()
        return fut

    async def run(self, fn: Callable[[], Any], prio: int = PRIO_BACKGROUND) -> Any:
        """Queue a job and await it from asyncio code.

        Calls: submit, asyncio.wrap_future. Needs: a running event loop.
        """
        return await asyncio.wrap_future(self.submit(fn, prio))

    async def run_steps(self, steps: Generator[None, None, Any], prio: int = PRIO_BACKGROUND) -> Any:
        """Run a generator as a series of jobs and await its return value. Each job runs it up to its next
        `yield`; the worker thread then queues the next job itself (same priority, so anything more urgent or
        queued earlier goes first), with no round trip through the event loop: a busy or stalled loop never
        leaves the GPU idle between steps. An exception in a step ends the series and is raised here;
        cancelling the awaiting task stops it at the next step.

        Calls: submit, asyncio.wrap_future. Needs: a running event loop; the generator runs on the worker thread.
        """
        result: Future = Future()

        def step() -> None:
            """Run the generator to its next yield, then queue the next step (or finish). Calls: submit."""
            if result.cancelled():
                steps.close()
                return
            try:
                next(steps)
            except StopIteration as done:
                with contextlib.suppress(InvalidStateError):  # cancelled meanwhile
                    result.set_result(done.value)
            except BaseException as exc:  # noqa: BLE001 - forwarded to the awaiting coroutine
                with contextlib.suppress(InvalidStateError):
                    result.set_exception(exc)
            else:
                self.submit(step, prio)

        self.submit(step, prio)
        return await asyncio.wrap_future(result)

    def stop(self) -> None:
        """Ask the thread to exit once the queue is empty. Calls: nothing. Needs: nothing."""
        with self._cv:
            self._stopped = True
            self._cv.notify_all()


_default: MLXWorker | None = None


def default_worker() -> MLXWorker:
    """Return the process-wide MLXWorker, creating it on first use.

    Calls: MLXWorker(). Needs: nothing; server.py and mlx_engine.py share this one instance.
    """
    global _default
    if _default is None:
        _default = MLXWorker()
    return _default
