"""Home window backend (BUILD.md Phase 5). Filled in by home_api.py."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI

if TYPE_CHECKING:
    from .server import Brain


def mount_home(app: FastAPI, brain: "Brain") -> None:
    try:
        from .home_api import mount

        mount(app, brain)
    except ImportError:
        from fastapi.responses import HTMLResponse

        @app.get("/home", response_class=HTMLResponse)
        async def home_placeholder() -> str:
            return "<title>Sidekick</title><p>Sidekick Home is not built yet.</p>"
