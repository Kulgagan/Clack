"""The real Clack.app, connected to a bench instead of to its brain.

The terminal has no Accessibility or Screen Recording permission, Clack.app has. So the bench is the brain: it opens a
WebSocket like server.py, starts the app with `open --env CLACK_BRAIN_URL=...` (started that way the app is its own
responsible process and keeps its own permissions; run from the terminal it would be judged by the terminal's), and sends it the
same messages the brain sends. ask() is what act.ActLoop needs.

Calls: websockets, protocol, actions.ShellRequests, `open`. Needs: a Clack.app signed as "Clack Dev" (shell/scripts/build_app.sh).
Used by: bench/real_eval.py.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import signal
import subprocess
from pathlib import Path

import websockets

from clack_brain import protocol as P
from clack_brain.actions import RESULTS, ShellRequests


class RealShell:
    """One app, one connection. `answer`: what permission questions get. `killed`: why the user took over (mouse, Esc), "" if
    they did not. Calls: ShellRequests."""

    def __init__(self, app: Path):
        self.app, self.token = app, secrets.token_urlsafe(24)
        self.ws = None
        self.hello: P.Hello | None = None
        self.requests = ShellRequests(self.send)
        self.answer, self.asked, self.killed = "once", [], ""
        # The apps this run may click and type in, and what the title of the window has to have in it (one of these; nothing: any window).
        # The owner's own browser has a window called "Inbox" too: the run of 2026-12-24 looked at it.
        self.mine: dict[str, tuple[str, ...]] = {}
        self.front, self.title = "", ""
        self.pressed = ""  # the name of what was pressed last: its state is in the log
        self.log: list[dict] = []  # every action and look, short, for the report
        self._ready = asyncio.Event()

    async def start(self, timeout: float = 20.0) -> P.Hello:
        """Listen, start the app, wait for its hello. Calls: websockets.serve, `open`."""
        self.server = await websockets.serve(self._talk, "127.0.0.1", 0, max_size=64 * 1024 * 1024)
        port = self.server.sockets[0].getsockname()[1]
        env = {"CLACK_BRAIN_URL": f"ws://127.0.0.1:{port}/ws", "CLACK_BRAIN_TOKEN": self.token}
        subprocess.run(["open", "-n", "-g", "-a", str(self.app)] + [x for k, v in env.items() for x in ("--env", f"{k}={v}")], check=True)
        await asyncio.wait_for(self._ready.wait(), timeout)
        return self.hello

    async def stop(self) -> None:
        """Quit this copy of the app (never another one) and stop listening. Calls: pgrep, os.kill."""
        for pid in self.pids():
            os.kill(pid, signal.SIGTERM)
        self.server.close()
        await self.server.wait_closed()

    def pids(self) -> list[int]:
        """Processes of exactly this copy. Calls: pgrep."""
        out = subprocess.run(["pgrep", "-f", str(self.app / "Contents/MacOS/Clack")], capture_output=True, text=True).stdout
        return [int(x) for x in out.split()]

    async def _talk(self, ws) -> None:
        """The connection: check the token, then route what the app says. Calls: ShellRequests.resolve."""
        if ws.request.headers.get("Authorization") != f"Bearer {self.token}":
            await ws.close(4401)
            return
        self.ws = ws
        try:
            await self._listen(ws)
        except websockets.ConnectionClosed:
            pass  # the app quit (stop)

    async def _listen(self, ws) -> None:
        """Route what the app says until it hangs up. Calls: ShellRequests.resolve."""
        async for raw in ws:
            if isinstance(raw, bytes):
                continue
            m = P.parse_shell_message(raw)
            if m.type == "hello":
                self.hello = m
                await self.send(P.HelloAck(brain_version="bench", profile="bench"))
                await self.send(P.Status(state="idle"))
                self._ready.set()
            elif m.type in RESULTS:
                self.requests.resolve(m)
            elif m.type == "drive.killed":
                self.killed = m.reason

    async def send(self, m: P.Msg) -> None:
        """Calls: WebSocket send."""
        if self.ws is not None:
            await self.ws.send(m.model_dump_json(exclude_none=True))

    async def ask(self, msg, timeout: float = 8.0):
        """One round trip, as act.ActLoop asks it. Permission questions are answered here, not on the screen.
        Calls: ShellRequests.ask."""
        if isinstance(msg, P.PermissionRequest):
            self.asked.append(msg.title)
            return P.PermissionResponse(request_id=msg.request_id, decision=self.answer)
        if isinstance(msg, P.DriveAction) and not self.ours():
            if not any(m.lower() in self.front.lower() for m in self.mine):
                self.killed = f"{self.front or 'no app'} came to the front, which is not part of the test"
            return P.DriveResult(request_id=msg.request_id, ok=False, error=self.killed or "this window is not part of the test")
        t0 = asyncio.get_running_loop().time()
        res = await self.requests.ask(msg, timeout)
        if isinstance(msg, P.ActionRequest) and res.ok:
            self.front, self.title = res.app.name, res.window_title
        ms = round((asyncio.get_running_loop().time() - t0) * 1000)
        if isinstance(msg, P.ActionRequest):
            self.log.append({"look": msg.kind, "expect": msg.expect, "after": bool(msg.after), "how": res.outcome, "signs": res.signs, "waited_ms": res.waited_ms, "read_ms": res.read_ms, "ms": ms,
                             "elements": len(res.elements), "text": len(res.screen_text), "cut": res.cut, "app": res.app.name, "ok": res.ok, "error": res.error,
                             "target": [[e.role, e.value[:20]] for e in res.elements if self.pressed and self.pressed in (e.title, e.description)][:4] if msg.expect in ("toggled", "chosen") else []})
        else:
            self.pressed = msg.label if isinstance(msg, P.DriveAction) else ""
            what = {"do": msg.op, "args": msg.args} if isinstance(msg, P.DirectRequest) else {"do": msg.action, "label": (msg.label or msg.combo or msg.path or "")[:40]}
            self.log.append({**what, "ok": res.ok, "error": res.error, "ms": ms})
        return res

    def ours(self) -> bool:
        """Is the window of the last look one of the test's own? Calls: nothing."""
        return any(m.lower() in self.front.lower() and (not parts or any(p.lower() in self.title.lower() for p in parts)) for m, parts in self.mine.items())

    def dump(self) -> str:
        """The log as lines. Calls: nothing."""
        return "\n".join(json.dumps({k: v for k, v in x.items() if v not in (None, "", [], False)}) for x in self.log)
