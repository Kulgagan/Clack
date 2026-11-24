"""Home window backend hook (BUILD.md Phase 5). Filled in by home_api.py.

Calls: home_api.mount (the real Home routes); falls back to a placeholder page.
Needs: the FastAPI app and the Brain from server.py.
Used by: server.create_app.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI

if TYPE_CHECKING:
    from .server import Brain


def mount_home(app: FastAPI, brain: "Brain") -> None:
    """Register the Home page and its /api routes on the app.

    Calls: home_api.mount(app, brain); if that module fails to import, registers a
        placeholder GET /home instead.
    Needs: server.Brain (state the Home API reads and writes).
    """
    try:
        from .home_api import mount

        mount(app, brain)
    except ImportError:
        from fastapi.responses import HTMLResponse

        @app.get("/home", response_class=HTMLResponse)
        async def home_placeholder() -> str:
            """Placeholder page shown when home_api is missing.

            Calls: nothing. Needs: nothing.
            """
            return "<title>Sidekick</title><p>Sidekick Home is not built yet.</p>"
