"""Home window API + page (BUILD.md Phase 5).

Served on the brain's localhost port. Every /api route requires the brain token
(header X-Clack-Token, or ?token= for the initial page load).

Calls: Brain methods and state (change_setting, send, turns, models, memory,
    scenes, dictionary, permissions), sysinfo (memory status),
    protocol messages (Status, SceneShow, CardShow), settings.DEFAULTS.
Needs: the Brain from server.py and the page at home/home.html. The shell's
    HomeWindow.swift opens /home?token=... in a WKWebView.
Used by: server.create_app.
"""

from __future__ import annotations

import logging
import secrets
import statistics
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from . import protocol as P
from . import sysinfo
from .runtime import load_error_text
from .settings import DEFAULTS

if TYPE_CHECKING:
    from .server import Brain

log = logging.getLogger(__name__)
PAGE = Path(__file__).parent / "home" / "home.html"
FULL = "That couldn't be saved. Your disk may be full."
# Brand images the Home page shows (ink-only, transparent versions of assets/Logo*.png).
PAGE_ASSETS = {"clack-wordmark.png", "clack-mark.png"}


def mount(app: FastAPI, brain: "Brain") -> None:
    """Register /home and every /api route on the FastAPI app.

    Calls: see each route below. Needs: the Brain (its token guards every route).
    """
    def check(req: Request) -> None:
        """Reject a request without the brain token (401).

        Calls: nothing. Needs: Brain.token.
        """
        tok = req.headers.get("x-clack-token") or req.query_params.get("token") or ""
        if not secrets.compare_digest(tok.encode(), brain.token.encode()):
            raise HTTPException(status_code=401, detail="bad token")

    def need(body: dict, **fields: type | tuple) -> None:
        """Refuse a request whose fields are missing or of another kind (400), before anything is changed: a dictionary request without entries
        emptied the dictionary. Calls: nothing."""
        for name, kind in fields.items():
            if name not in body or not isinstance(body[name], kind):
                raise HTTPException(status_code=400, detail=f"That can't be saved: \"{name}\" is missing or not valid.")

    @app.get("/home", response_class=HTMLResponse)
    async def home(request: Request) -> HTMLResponse:
        """Serve the Home page. Calls: check. Needs: home/home.html."""
        check(request)
        return HTMLResponse(PAGE.read_text(), headers={"Cache-Control": "no-store"})

    @app.get("/home/assets/{name}")
    async def home_asset(request: Request, name: str) -> FileResponse:
        """Serve a brand image for the Home page (?token= in the URL).

        Calls: check. Needs: the file in home/, listed in PAGE_ASSETS.
        """
        check(request)
        if name not in PAGE_ASSETS:
            raise HTTPException(status_code=404)
        return FileResponse(PAGE.parent / name, headers={"Cache-Control": "no-cache"})

    @app.get("/api/state")
    async def state(request: Request) -> dict:
        """Status, profiles, loaded models, startup progress, memory status, settings and permissions for Home.

        Calls: check, ModelManager.loaded_names, StartupProgress.to_dict, sysinfo.snapshot /
            memsize_bytes / per_request_routing_allowed. Needs: Brain state and settings.
        """
        check(request)
        mm = brain.models
        cfg = mm.cfg
        return {
            "state": brain.state, "detail": brain.state_detail, "profile": mm.profile,
            "profiles": {name: {role: cfg.models[k].key for role, k in roles.items()} for name, roles in cfg.profiles.items()},
            "models_loaded": mm.loaded_names(), "loading": mm.loading,
            "memory": sysinfo.snapshot(), "memsize_gb": round(sysinfo.memsize_bytes() / 1024**3),
            "per_request_routing": sysinfo.per_request_routing_allowed(),
            "settings": brain.settings.data, "defaults": DEFAULTS,
            "permissions": brain.permissions.model_dump(),
            "startup": mm.progress.to_dict(),  # model download/load steps for the "Getting Clack ready" card
        }

    @app.post("/api/settings")
    async def set_setting(request: Request, body: dict = Body(...)) -> dict:
        """Change one setting (applies live). Calls: check, Brain.change_setting. Needs: {key, value}.

        A value the settings refuse (a bad number, a color that is not hex) is a 400 with the reason.
        """
        check(request)
        need(body, key=str, value=object)
        try:
            await brain.change_setting(body["key"], body["value"])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=507, detail=FULL) from exc
        return {"ok": True, "value": brain.settings.get(body["key"])}

    @app.post("/api/new_chat")
    async def new_chat(request: Request) -> dict:
        """Start a new conversation. Calls: check, TurnOrchestrator.new_chat. Needs: nothing."""
        check(request)
        await brain.turns.new_chat()
        return {"ok": True}

    @app.post("/api/models/{action}")
    async def models(request: Request, action: str) -> dict:
        """Unload the talk model or reload all models.

        Calls: check, ModelManager._unload_model / load_all,
            TurnOrchestrator.ensure_conversation, StartupProgress.finish / fail, Brain.send(Status).
        Needs: action "unload_talk" or "reload".
        """
        check(request)
        mm = brain.models
        if action == "unload_talk":
            key = mm.spec("talk").key
            await mm._unload_model(key)
            mm.ready.clear()
            await brain.send(P.Status(state="idle", detail="Talk model unloaded"))
        elif action == "reload":
            try:
                await mm.load_all()
                await brain.turns.ensure_conversation(force_new=True)
            except Exception as exc:  # noqa: BLE001  (a failed download or load: show it, keep serving)
                log.exception("model reload failed")
                await mm.progress.fail(load_error_text(exc))
                await brain.send(P.Status(state="error", detail="Clack's models could not be loaded"))
                raise HTTPException(status_code=500, detail=load_error_text(exc)) from exc
            await mm.progress.finish()
            await brain.send(P.Status(state="idle"))
        else:
            raise HTTPException(404)
        return {"ok": True, "models_loaded": mm.loaded_names()}

    # ---------------------------------------------------------- history
    @app.get("/api/conversations")
    async def conversations(request: Request, day: str | None = None) -> dict:
        """A day's conversations and its daily summary (History tab).

        Calls: check, MemoryStore.conversation_days / conversations / daily_path.
        Needs: an optional ?day=YYYY-MM-DD (default: most recent day); anything else is a 400, checked
            before it goes into a path.
        """
        check(request)
        days = brain.memory.conversation_days()
        d = day or (days[0] if days else None)
        when = None
        if d:
            try:
                when = date.fromisoformat(d)
            except ValueError:
                raise HTTPException(400, "day must be YYYY-MM-DD") from None
            d = when.isoformat()  # the canonical form names the folder
        convs = brain.memory.conversations(d) if d else []
        daily = brain.memory.daily_path(when) if when else None
        return {"days": days, "day": d, "conversations": convs,
                "daily_summary": daily.read_text() if daily and daily.exists() else None}

    @app.post("/api/scenes/{scene_id}/open")
    async def open_scene(request: Request, scene_id: str) -> dict:
        """Reopen a saved scene in the shell's 3D panel.

        Calls: check, SceneManager.reopen, Brain.send(SceneShow). Needs: the scene id.
        """
        check(request)
        s = brain.scenes.reopen(scene_id)
        if s is None:
            raise HTTPException(404)
        await brain.send(P.SceneShow(scene_id=scene_id, scene=s))
        return {"ok": True}

    @app.post("/api/cards/show")
    async def show_card(request: Request, body: dict = Body(...)) -> dict:
        """Replay a card from History. Calls: check, Brain.send(CardShow). Needs: {card_id, title, body}."""
        check(request)
        await brain.send(P.CardShow(turn_id="replay", idx=0, card_id=body.get("card_id", "replay"),
                                    title=body.get("title", ""), body=body.get("body", "")))
        return {"ok": True}

    # ------------------------------------------------------- memory files
    @app.get("/api/memory")
    async def get_memory(request: Request) -> dict:
        """PROFILE.md, VOLATILE.md and recent daily summaries (Memory tab).

        Calls: check, MemoryStore.read / recent_daily. Needs: nothing.
        """
        check(request)
        return {"profile": brain.memory.read("profile"), "volatile": brain.memory.read("volatile"),
                "daily": brain.memory.recent_daily(7)}

    @app.put("/api/memory")
    async def put_memory(request: Request, body: dict = Body(...)) -> dict:
        """Save an edited memory file. Calls: check, MemoryStore.write. Needs: {kind, text}."""
        check(request)
        need(body, kind=str, text=str)
        kind = body["kind"]
        if kind not in ("profile", "volatile"):
            raise HTTPException(status_code=400, detail="That can't be saved: there is no such file.")
        try:
            brain.memory.write(kind, body["text"].replace("—", ", "))
        except OSError as exc:
            raise HTTPException(status_code=507, detail=FULL) from exc
        return {"ok": True}

    # ------------------------------------------------------- dictionary
    @app.get("/api/dictionary")
    async def get_dict(request: Request) -> dict:
        """Learned vocabulary entries (Dictation tab). Calls: check. Needs: Brain.dictionary."""
        check(request)
        return {"entries": [e.__dict__ for e in brain.dictionary.entries]}

    @app.put("/api/dictionary")
    async def put_dict(request: Request, body: dict = Body(...)) -> dict:
        """Replace the dictionary. Calls: check, Dictionary.replace_all. Needs: {entries}."""
        check(request)
        need(body, entries=list)
        if not all(isinstance(e, dict) for e in body["entries"]):
            raise HTTPException(status_code=400, detail="That can't be saved: an entry is not valid.")
        try:
            brain.dictionary.replace_all(body["entries"])
        except OSError as exc:
            raise HTTPException(status_code=507, detail=FULL) from exc
        return {"ok": True, "entries": [e.__dict__ for e in brain.dictionary.entries]}

    # ----------------------------------------------------------- metrics
    @app.get("/api/metrics")
    async def metrics(request: Request) -> dict:
        """Median release-to-first-audio (last 20 talk turns), dictation median, recent rows.

        Calls: check, MemoryStore.recent_metrics, statistics.median.
        Needs: metrics rows logged by turn.py and dictation/flow.py.
        """
        check(request)
        rows = brain.memory.recent_metrics(200)
        talk = [r for r in rows if r.get("mode") in ("talk", "type") and r.get("t_first_audio") and r.get("t_chord_up") is not None]
        lat = [r["t_first_audio"] - r["t_chord_up"] for r in talk][-20:]
        dict_rows = [r for r in rows if r.get("mode") == "dictate" and r.get("finalize_to_insert_ms")]
        return {
            "talk_first_audio_median_ms": statistics.median(lat) if lat else None,
            "talk_turns": len(talk),
            "dictation_median_ms": statistics.median([r["finalize_to_insert_ms"] for r in dict_rows[-20:]]) if dict_rows else None,
            "recent": rows[-30:],
        }

    @app.exception_handler(HTTPException)
    async def http_err(request: Request, exc: HTTPException) -> JSONResponse:
        """Return HTTP errors as {"error": detail} JSON. Calls: nothing. Needs: nothing."""
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
