"""Fire-and-forget tasks that cannot be garbage-collected before they run.

asyncio keeps only weak references to tasks, so the result of a bare `asyncio.ensure_future(...)` can be
collected before it runs (ruff RUF006). `spawn` keeps a strong reference until the task is done.

Calls: asyncio. Needs: a running event loop.
Used by: turn.py (speech callbacks, overlays that wait for grounding), server.py (live setting changes).
"""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable

_live: set[asyncio.Future] = set()


def spawn(aw: Awaitable[Any]) -> asyncio.Future:
    """Schedule `aw` and hold it until it is done. Calls: asyncio.ensure_future. Needs: a running loop."""
    task = asyncio.ensure_future(aw)
    _live.add(task)
    task.add_done_callback(_live.discard)
    return task
