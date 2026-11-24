"""What Clack is getting ready while its models download and load, one step at a time.

The shell's first window shows it (models.progress messages) and so does the Home page
(/api/state "startup"); while it runs the brain's state is "loading", which turns the
buddy grey with a spinner tracing its outline.

Calls: nothing from other Clack files.
Needs: an async on_change callback (server.Brain sends models.progress to the shell).
Used by: runtime.ModelManager (plans and advances the steps), hub.ensure (download bytes
    through ModelManager), server.Brain (finish / fail, hello), home_api.py (state).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Awaitable, Callable

# A step's states, in the order it moves through them ("failed" can replace any of the last three).
STATES = ("waiting", "downloading", "loading", "ready", "failed")


@dataclass
class Step:
    """One thing to get ready: a model (download if needed, then load) or the warm-up."""

    id: str                      # "stt", "tts", a model key from models.toml, or "warmup"
    label: str                   # "Speech recognition", "Main model", ...
    detail: str = ""             # what it is, e.g. "Qwen3.5-9B-mlx-4bit"
    state: str = "waiting"
    done_bytes: int | None = None
    total_bytes: int | None = None


class StartupProgress:
    """The current plan of steps, whether everything is ready, and the error if loading failed.

    Calls: the on_change callback after every change. Needs: nothing else.
    """

    def __init__(self, on_change: Callable[[], Awaitable[None]] | None = None) -> None:
        """Start empty and not ready (the brain is starting). Calls: nothing. Needs: nothing."""
        self.on_change = on_change
        self.steps: list[Step] = []
        self.ready = False
        self.error: str | None = None

    def plan(self, steps: list[Step]) -> None:
        """Begin a new round of loading with these steps (not ready, no error).

        Calls: nothing (the first set() announces it). Needs: steps already loaded marked "ready".
        """
        self.steps = steps
        self.ready = False
        self.error = None

    def step(self, step_id: str) -> Step | None:
        """The step with this id, or None. Calls: nothing. Needs: nothing."""
        return next((s for s in self.steps if s.id == step_id), None)

    async def set(self, step_id: str, state: str, done: int | None = None, total: int | None = None) -> None:
        """Move one step to a state (with download bytes while downloading) and announce it.

        Calls: _changed. Needs: a planned step id; unknown ids are ignored.
        """
        s = self.step(step_id)
        if s is None:
            return
        s.state = state
        if state == "downloading":
            s.done_bytes, s.total_bytes = done, total
        await self._changed()

    async def finish(self) -> None:
        """Everything is loaded: mark every step ready. Calls: _changed. Needs: nothing."""
        for s in self.steps:
            s.state = "ready"
        self.ready = True
        self.error = None
        await self._changed()

    async def fail(self, error: str) -> None:
        """Loading stopped with an error: the step in progress is marked failed.

        Calls: _changed. Needs: the error text shown to the user.
        """
        for s in self.steps:
            if s.state in ("downloading", "loading"):
                s.state = "failed"
        self.error = error
        await self._changed()

    def summary(self) -> str:
        """One line for the menu bar, the Home sidebar and the first window.

        "Downloading speech recognition · 42%", "Loading main model", "Warming up", "Ready",
        "Could not load models", or "Starting" before anything is planned.
        Calls: nothing. Needs: nothing.
        """
        if self.error:
            return "Could not load models"
        if self.ready:
            return "Ready"
        for s in self.steps:
            if s.state == "downloading":
                text = f"Downloading {s.label.lower()}"
                if s.total_bytes and s.done_bytes is not None:
                    text += f" · {min(99, int(100 * s.done_bytes / s.total_bytes))}%"
                return text
            if s.state == "loading":
                return "Warming up" if s.id == "warmup" else f"Loading {s.label.lower()}"
        return "Starting"

    def to_dict(self) -> dict:
        """The fields of a models.progress message (also /api/state "startup").

        Calls: dataclasses.asdict, summary. Needs: nothing.
        """
        return {"steps": [asdict(s) for s in self.steps], "ready": self.ready,
                "summary": self.summary(), "error": self.error}

    async def _changed(self) -> None:
        """Run the change callback, if any. Calls: on_change. Needs: nothing."""
        if self.on_change is not None:
            await self.on_change()
