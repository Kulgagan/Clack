"""Agent jobs: a tool-calling loop with permission prompts (BUILD.md 17).

A job has its own conversation, a working folder ~/Sidekick/Jobs/<job_id>/,
a status card (live step log, stop button, follow-up box) and limits of 40
tool calls and 20 minutes. Talk turns take priority: the loop waits while a
talk turn is active. Results come back as a card plus a spoken one-liner when
the user is not mid-turn.

Calls: the agent engine's chat_tools / complete (MLXEngine or OpenAICompatEngine),
    agents.tools.builtin (tools), agents.tools.mcp_client.MCPHub (MCP tools),
    agents.permissions (PermissionPolicy, parse_voice_answer), agents.scheduler
    (Routines), vision.coords / vision.images (screenshots, zoom refine),
    parse.tags (zoom-refine reply), protocol messages, Brain.send / speak,
    ModelManager.switch_profile (quality_when_idle).
Needs: server.Brain (settings agents.*, models, turns for talk priority), and the
    shell for capture.request / drive.action / permission.request round trips
    (shell/Sidekick/Control/DriveSession.swift, overlay permission panel).
Used by: server.Brain (creates AgentManager when agents are enabled and routes
    permission / capture / drive / job messages to it), turn.py ([AGENT:...] tags,
    voice answers to pending questions), agents/scheduler.py (runs routine jobs),
    home_api.py (jobs list).
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import protocol as P
from ..llm.engine import ChatMessage, GenParams, ImagePart, TextPart
from ..vision import coords as C
from ..vision.images import centered_crop, decode_jpeg_b64, make_model_image
from .permissions import PermissionPolicy, parse_voice_answer
from .scheduler import Routines, looks_like_routine
from .tools.builtin import Tool, ToolError, builtin_tools
from .tools.mcp_client import MCPHub

if TYPE_CHECKING:
    from ..server import Brain

log = logging.getLogger(__name__)

MAX_TOOL_CALLS = 40
MAX_SECONDS = 20 * 60
WAIT_ANSWER_S = 20 * 60
IDLE_FOR_QUALITY_S = 120

AGENT_SYSTEM = """You are Sidekick's agent. You complete one task on the user's Mac by calling tools.
Now: {now}. Job folder (relative paths go here): {folder}. Allowed folders: {folders}.

Rules:
- Use as few tool calls as possible. Call one tool at a time and look at its result.
- For reminders, notes and today's calendar use add_reminder, create_note, list_reminders and calendar_today
  instead of raw AppleScript. Dates are local time in ISO format, for example {example}.
- To work in an app on screen, call screenshot or ax_find first, then click with target_id. Use x,y (0 to 1000
  across the screen) only when no element fits.
- Files must stay inside the allowed folders.
- If a tool says the user declined, do not retry it; find another way or stop.
- When you are done, reply without a tool call: one or two plain sentences saying what you did.
  No markdown, no lists, never use em dashes. If you could not finish, start with "I couldn't" and say why."""

FAILURE_STARTS = ("i couldn't", "i could not", "i can't", "i cannot", "i was unable", "i wasn't able", "unable to")


class Job:
    """One agent task: its conversation, folder, permissions, status and shell-backed tool helpers.

    Calls: AgentManager.shell_request, Brain.send, vision helpers. Needs: the AgentManager.
    """

    def __init__(self, mgr: "AgentManager", task: str, title: str | None = None, source: str = "talk") -> None:
        """Create the job and its folder ~/Sidekick/Jobs/<job_id>/.

        Calls: PermissionPolicy(). Needs: agents.allowed_folders from settings.
        """
        self.m = mgr
        self.id = "job_" + uuid.uuid4().hex[:8]
        self.task = task
        self.title = (title or task)[:80]
        self.source = source
        self.folder = Path.home() / "Sidekick" / "Jobs" / self.id
        self.folder.mkdir(parents=True, exist_ok=True)
        self.allowed_folders: list[str] = list(mgr.b.settings.get("agents.allowed_folders", ["~/Sidekick"]))
        self.state = "queued"
        self.steps: list[str] = []
        self.result: str | None = None
        self.started = datetime.now().isoformat(timespec="seconds")
        self.policy = PermissionPolicy()
        self.messages: list[ChatMessage] = []
        self.tool_calls = 0
        self.task_handle: asyncio.Task | None = None
        self.done = asyncio.Event()
        self.drive_active = False
        self.capture: dict[str, Any] | None = None  # last screenshot: elements, geometry, full image
        self.killed = False

    # ------------------------------------------------------------- status
    async def update(self, state: str | None = None, step: str | None = None) -> None:
        """Change state and/or add a step, then refresh the shell's job card.

        Calls: Brain.send(JobUpdate). Needs: nothing else.
        """
        if state:
            self.state = state
        if step:
            self.steps.append(step)
        await self.m.b.send(P.JobUpdate(job_id=self.id, title=self.title, state=self.state, steps=self.steps[-12:], result=self.result))

    # ----------------------------------------------------- shell-backed tools
    async def _capture(self) -> dict[str, Any]:
        """Ask the shell for a screenshot + AX snapshot and build the model image and geometry.

        Calls: AgentManager.shell_request(CaptureRequest), vision.images.decode_jpeg_b64 /
            make_model_image, vision.coords.TurnGeometry, ImagePart.from_pil.
        Needs: the agent model spec (image size) and Screen Recording permission.
        """
        res = await self.m.shell_request(P.CaptureRequest(request_id="cap_" + uuid.uuid4().hex[:8], want_image=True), timeout=20)
        if res.error or res.full is None or res.display is None:
            raise ToolError(res.error or "screenshot failed (Screen Recording permission?)")
        full = await asyncio.to_thread(decode_jpeg_b64, res.full.jpeg_b64)
        spec = self.m.b.models.spec("agent")
        mimg = await asyncio.to_thread(make_model_image, full, spec.max_image_side, spec.image_multiple)
        geom = C.TurnGeometry(C.Size(mimg.width, mimg.height), C.Size(full.width, full.height),
                              C.Size(res.display.size_pt[0], res.display.size_pt[1]), "norm1000")
        self.capture = {"elements": [e.model_dump() for e in res.elements], "geom": geom, "full": full,
                        "display_id": res.display.id, "image": ImagePart.from_pil(mimg),
                        "app": res.frontmost_app.name, "window": res.window_title}
        return self.capture

    def _element_lines(self, elements: list[dict], limit: int = 60) -> str:
        """Format elements as '#id role "label" @ x,y' with x,y on the 0-1000 grid.

        Calls: vision.coords.display_point_to_model. Needs: a capture (self.capture).
        """
        geom = self.capture["geom"]
        rows = []
        for e in elements[:limit]:
            label = e.get("title") or e.get("description") or e.get("value") or ""
            x, y, w, h = e["frame"]
            xm, ym = C.display_point_to_model(x + w / 2, y + h / 2, geom)
            rows.append(f"#{e['id']} {e['role'].removeprefix('AX').lower()} \"{label[:50]}\" @ {int(xm)},{int(ym)}")
        return "\n".join(rows)

    async def screenshot(self):
        """The screenshot tool: a description, clickable labelled elements and the image.

        Calls: _capture, _element_lines. Needs: the shell connected.
        """
        cap = await self._capture()
        interactive = [e for e in cap["elements"] if e["role"] not in ("AXStaticText", "AXImage", "AXRow", "AXCell")
                       and (e.get("title") or e.get("description") or e.get("value"))]
        text = (f"Screenshot of {cap['app']} ({cap['window']}). Image coordinates are 0 to 1000.\n"
                f"Clickable elements (#id role \"label\" @ x,y):\n{self._element_lines(interactive)}")
        return [TextPart(text), cap["image"]]

    async def ax_find(self, query: str, role: str | None):
        """The ax_find tool: fuzzy-match elements by label (score >= 60), best 15.

        Calls: _capture (if no recent capture), rapidfuzz, _element_lines. Needs: the shell connected.
        """
        from rapidfuzz import fuzz

        cap = self.capture or await self._capture()
        q = query.lower()
        scored = []
        for e in cap["elements"]:
            label = " ".join(str(e.get(k) or "") for k in ("title", "description", "value"))
            if role and role.lower() not in e["role"].lower():
                continue
            s = fuzz.WRatio(q, label.lower()) if label else 0
            if s >= 60:
                scored.append((s, e))
        scored.sort(key=lambda t: -t[0])
        if not scored:
            return f"No element matches '{query}'. Try screenshot to look."
        return self._element_lines([e for _, e in scored[:15]])

    async def drive(self, action: str, args: dict) -> str:
        """Drive-mode tools (click / type_text / key / scroll): send a drive.action and wait.

        Clicks by element id become AX presses; coordinate clicks are zoom-refined first.

        Calls: Brain.send(DriveSessionMsg) on first use, _capture, vision.coords
            model_point_to_display, _zoom_refine, AgentManager.shell_request(DriveAction).
        Needs: the shell's DriveSession.swift; stops if the user took over (killed).
        """
        if not self.drive_active:
            self.drive_active = True
            await self.m.b.send(P.DriveSessionMsg(active=True, job_id=self.id))
        msg = P.DriveAction(request_id="drv_" + uuid.uuid4().hex[:8], action="key")
        if action == "click":
            el = None
            if args.get("target_id") is not None and self.capture:
                el = next((e for e in self.capture["elements"] if e["id"] == int(args["target_id"])), None)
                if el is None:
                    raise ToolError("unknown target_id; call screenshot or ax_find again")
            cap = self.capture or await self._capture()
            if el is not None:
                x, y, w, h = el["frame"]
                msg = P.DriveAction(request_id=msg.request_id, action="press", display_id=cap["display_id"],
                                    x=x + w / 2, y=y + h / 2, ax_id=el["id"])
            elif args.get("x") is not None and args.get("y") is not None:
                xd, yd = C.model_point_to_display(float(args["x"]), float(args["y"]), cap["geom"])
                ref = await self._zoom_refine(xd, yd, args.get("label") or "the target")
                if ref:
                    xd, yd = ref
                msg = P.DriveAction(request_id=msg.request_id, action="click", display_id=cap["display_id"], x=xd, y=yd)
            else:
                raise ToolError("click needs target_id or x and y")
        elif action == "type_text":
            msg = P.DriveAction(request_id=msg.request_id, action="type_text", text=str(args.get("text", "")))
        elif action == "key":
            msg = P.DriveAction(request_id=msg.request_id, action="key", combo=str(args.get("combo", "")))
        elif action == "scroll":
            msg = P.DriveAction(request_id=msg.request_id, action="scroll", dx=float(args.get("dx", 0)), dy=float(args.get("dy", 0)))
        res = await self.m.shell_request(msg, timeout=15)
        if self.killed:
            raise ToolError("the user took over the mouse and keyboard; stop now")
        if not res.ok:
            raise ToolError(res.error or "action failed")
        self.capture = None  # the screen changed
        await asyncio.sleep(0.4)
        return f"{action} done via {res.method}"

    async def _zoom_refine(self, xd: float, yd: float, label: str) -> tuple[float, float] | None:
        """BUILD.md 11.3 / 17.4: before a coordinate click, re-ask on a 512x512 crop.

        Accepts the refined point only within 200 F pixels of the original.

        Calls: vision.coords display_to_full / crop_model_point_to_display,
            vision.images.centered_crop, the agent engine's complete, parse.tags.
        Needs: a recent capture (full image and geometry).
        """
        cap = self.capture
        g, full = cap["geom"], cap["full"]
        xf, yf = C.display_to_full(xd, yd, g.full, g.display)
        crop, tf = centered_crop(full, xf, yf, 512)
        eng = self.m.b.models.engine("agent")
        q = (f"This is a zoomed part of the screen. Point at '{label}'. x and y are integers from 0 to 1000 relative "
             "to this image. Reply only with [POINT:x,y:label].")
        try:
            out = await eng.complete([ChatMessage("user", [ImagePart.from_pil(crop), TextPart(q)])],
                                     GenParams(temperature=0.0, top_p=1.0, top_k=0, max_tokens=30, timeout_s=15))
        except Exception:  # noqa: BLE001
            return None
        from ..parse.tags import Tag, parse_all, parse_tag

        for ev in parse_all(out):
            if isinstance(ev, Tag) and ev.name == "POINT":
                p = parse_tag(ev)
                if p and len(p.numbers) == 2:
                    nx, ny = C.crop_model_point_to_display(p.numbers[0], p.numbers[1], "norm1000", tf, g.full, g.display)
                    nxf, nyf = C.display_to_full(nx, ny, g.full, g.display)
                    if ((nxf - xf) ** 2 + (nyf - yf) ** 2) ** 0.5 <= 200:
                        return nx, ny
        return None


class AgentManager:
    """All jobs, MCP tools, routines, and the request/answer plumbing with the shell.

    Calls: Job, MCPHub, Routines, builtin_tools. Needs: server.Brain.
    """

    def __init__(self, brain: "Brain") -> None:
        """Set up MCP and routines (routines.json in the data folder). Calls: MCPHub(), Routines(). Needs: the Brain."""
        self.b = brain
        self.jobs: dict[str, Job] = {}
        self.mcp = MCPHub()
        self.routines = Routines(self, brain.root / "routines.json")
        self._pending_shell: dict[str, asyncio.Future] = {}
        self._permission_waits: dict[str, tuple[asyncio.Future, Job]] = {}
        self._routine_confirm: dict[str, str] | None = None
        self._started = False

    async def start(self) -> None:
        """Start the routine scheduler and connect MCP servers (once).

        Calls: Routines.start, MCPHub.connect. Needs: agents.mcp_servers setting.
        """
        if self._started:
            return
        self._started = True
        self.routines.start()
        await self.mcp.connect(self.b.settings.get("agents.mcp_servers", []) or [])

    # -------------------------------------------------------------- tools
    def tools(self) -> dict[str, Tool]:
        """Built-in tools plus MCP tools. Calls: builtin_tools. Needs: agents.web_fetch setting."""
        t = builtin_tools(web_fetch=bool(self.b.settings.get("agents.web_fetch", False)))
        t.update(self.mcp.tools)
        return t

    def jobs_summary(self) -> list[dict]:
        """Last 20 jobs, newest first (Home > Routines and jobs). Calls: nothing. Needs: nothing."""
        return [{"id": j.id, "title": j.title, "state": j.state, "started": j.started, "result": j.result}
                for j in list(self.jobs.values())[-20:]][::-1]

    # ----------------------------------------------------- shell plumbing
    async def shell_request(self, msg: P.Msg, timeout: float = 15):
        """Send a request message to the shell and await its reply with the same request_id.

        Calls: Brain.send. Needs: the shell to answer (on_shell_message resolves the future).
        """
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._pending_shell[msg.request_id] = fut
        await self.b.send(msg)
        try:
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            raise ToolError("the Sidekick app did not answer (is it running with permissions?)") from None
        finally:
            self._pending_shell.pop(msg.request_id, None)

    async def on_shell_message(self, msg: P.Msg) -> None:
        """Route capture/drive replies, permission answers, kill switch and job-card buttons.

        Calls: _resolve_permission, _killed, _control. Needs: messages routed by Brain.handle.
        """
        if msg.type in ("capture.result", "drive.result"):
            fut = self._pending_shell.get(msg.request_id)
            if fut and not fut.done():
                fut.set_result(msg)
        elif msg.type == "permission.response":
            self._resolve_permission(msg.request_id, msg.decision)
        elif msg.type == "drive.killed":
            await self._killed(msg.reason)
        elif msg.type == "job.control":
            await self._control(msg)

    async def on_interrupt(self) -> None:
        """Interrupts need no action here. Calls: nothing. Needs: nothing."""
        pass  # the shell's kill switch reports drive.killed itself

    async def _killed(self, reason: str) -> None:
        """The user took over: stop every driving job and say "Okay, you've got it."

        Calls: Job.update, Brain.speak. Needs: drive.killed from the shell.
        """
        for j in self.jobs.values():
            if j.drive_active and j.state == "running":
                j.killed = True
                j.drive_active = False
                for fut in self._pending_shell.values():
                    if not fut.done():
                        fut.set_result(P.DriveResult(request_id="", ok=False, error="killed"))
                if j.task_handle:
                    j.task_handle.cancel()
                j.result = "Stopped because you took over."
                await j.update("stopped", "You took over the mouse and keyboard")
        await self.b.speak("Okay, you've got it.")

    async def _control(self, m: P.JobControl) -> None:
        """Job card buttons: stop, retry (continue), or a typed follow-up.

        Calls: Job.update, _launch. Needs: job.control from the shell.
        """
        j = self.jobs.get(m.job_id)
        if j is None:
            return
        if m.action == "stop":
            if j.task_handle and not j.task_handle.done():
                j.task_handle.cancel()
            j.result = j.result or "Stopped."
            await j.update("stopped", "Stopped by you")
        elif m.action == "retry":
            j.killed = False
            j.messages.append(ChatMessage("user", "Continue the task from where you stopped."))
            self._launch(j)
        elif m.action == "follow_up" and m.text.strip():
            j.messages.append(ChatMessage("user", m.text.strip()))
            j.steps.append(f"You: {m.text.strip()}")
            if j.task_handle is None or j.task_handle.done():
                self._launch(j)

    # -------------------------------------------------------- permissions
    async def _ask(self, job: Job, title: str, detail: str, allow_always: bool) -> str:
        """Show a permission prompt and wait up to 20 minutes for the answer.

        Calls: Job.update, Brain.send(PermissionRequest / PermissionDismiss).
        Needs: an answer by click (permission.response) or voice (answer_by_voice).
        """
        rid = "perm_" + uuid.uuid4().hex[:8]
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._permission_waits[rid] = (fut, job)
        await job.update("waiting", f"Asked: {title}")
        await self.b.send(P.PermissionRequest(request_id=rid, title=title, detail=detail, allow_always=allow_always))
        try:
            decision = await asyncio.wait_for(fut, WAIT_ANSWER_S)
        except asyncio.TimeoutError:
            await self.b.send(P.PermissionDismiss(request_id=rid))
            raise
        finally:
            self._permission_waits.pop(rid, None)
        await job.update("running")
        return decision

    def _resolve_permission(self, rid: str, decision: str) -> None:
        """Complete a waiting permission prompt. Calls: nothing. Needs: nothing."""
        w = self._permission_waits.get(rid)
        if w and not w[0].done():
            w[0].set_result(decision)

    def pending_question(self) -> bool:
        """True while a permission prompt or routine confirmation waits for an answer.

        Calls: nothing. Needs: nothing; turn.py checks it before treating speech as a question.
        """
        return bool(self._permission_waits) or self._routine_confirm is not None

    async def answer_by_voice(self, text: str) -> bool:
        """A talk turn while a question is pending: yes / always / no. Returns True if handled.

        Calls: permissions.parse_voice_answer, Brain.send(PermissionDismiss),
            _resolve_permission, Routines.add, Brain.speak.
        Needs: the transcript from turn.py.
        """
        ans = parse_voice_answer(text)
        if ans is None:
            return False
        if self._permission_waits:
            rid = next(reversed(self._permission_waits))
            await self.b.send(P.PermissionDismiss(request_id=rid))
            self._resolve_permission(rid, ans)
            return True
        if self._routine_confirm is not None:
            spec, self._routine_confirm = self._routine_confirm, None
            if ans == "deny":
                await self.b.speak("Okay, I won't set that up.")
            else:
                r = self.routines.add(spec)
                await self.b.speak(f"Done. {r.title} is scheduled.")
            return True
        return False

    # -------------------------------------------------------------- entry
    async def handle_request(self, text: str, source: str = "talk") -> None:
        """An [AGENT:...] tag or an 'agent, ...' typed question.

        Routine-like requests are parsed and confirmed by voice; others start a job.

        Calls: scheduler.looks_like_routine, Routines.parse_request, Brain.speak, Job, _launch.
        Needs: agents.enabled.
        """
        if not self.b.settings.get("agents.enabled", False):
            await self.b.speak("Agents are turned off. You can turn them on in Settings.")
            return
        if looks_like_routine(text):
            try:
                spec = await self.routines.parse_request(text)
            except Exception as exc:  # noqa: BLE001
                log.warning("routine parse failed: %s", exc)
                await self.b.speak("I couldn't work out that schedule. Try saying the day and time again.")
                return
            self._routine_confirm = spec
            await self.b.speak(f"I'll {spec['task'][0].lower() + spec['task'][1:]} {spec['when']}. Okay?")
            return
        job = Job(self, text, source=source)
        self.jobs[job.id] = job
        self._launch(job)

    def _launch(self, job: Job) -> None:
        """Run the job loop as a background task. Calls: _run. Needs: nothing."""
        job.task_handle = asyncio.create_task(self._run(job))

    async def run_job_and_wait(self, task: str, title: str | None = None, source: str = "routine") -> Job:
        """Start a job and wait until it ends (used by routines). Calls: Job, _launch. Needs: nothing."""
        job = Job(self, task, title=title, source=source)
        self.jobs[job.id] = job
        self._launch(job)
        await job.done.wait()
        return job

    # --------------------------------------------------------------- loop
    async def _wait_for_talk(self) -> None:
        """Pause while a talk turn or reply is active (talk has priority).

        Calls: nothing. Needs: Brain.turns (TurnOrchestrator).
        """
        o = self.b.turns
        while (o.turn is not None and not o.turn.finished) or o.replying is not None:
            await asyncio.sleep(0.3)

    def _params(self) -> GenParams:
        """Agent sampling: temperature 0.6, presence 0; low reasoning effort on the OpenAI-compatible engine.

        Calls: ModelManager.spec, GenParams.from_sampling. Needs: the agent model spec.
        """
        spec = self.b.models.spec("agent")
        p = GenParams.from_sampling(spec.sampling, max_tokens=1200, presence_penalty=0.0, temperature=0.6)
        if spec.engine == "openai_compat":  # Qwen3.8: low reasoning effort for the agent role
            p.enable_thinking, p.reasoning_effort = True, "low"
        return p

    async def _maybe_quality(self) -> bool:
        """agents.quality_when_idle: swap to the 27B when the user is idle (BUILD.md 17.1).

        Calls: ModelManager.switch_profile("quality") (refused under memory pressure).
        Needs: the setting, the Balanced profile, and 2 minutes without a turn.
        """
        if not self.b.settings.get("agents.quality_when_idle", False) or self.b.models.profile != "balanced":
            return False
        if time.monotonic() - self.b.turns.last_activity < IDLE_FOR_QUALITY_S:
            return False
        try:
            await self.b.models.switch_profile("quality")
            return True
        except Exception as exc:  # noqa: BLE001
            log.info("quality_when_idle not possible: %s", exc)
            return False

    async def _run(self, job: Job) -> None:
        """The tool loop: ask the model, run its tool calls, repeat until it answers without a call.

        Calls: _maybe_quality, tools, engine.chat_tools, _call, _trim_images, _deliver,
            Job.update, Brain.send(DriveSessionMsg off), switch_profile("balanced") after a swap.
        Needs: a loaded agent engine; limits MAX_TOOL_CALLS and MAX_SECONDS.
        """
        swapped = False
        t0 = time.monotonic()
        try:
            swapped = await self._maybe_quality()
            tools = self.tools()
            specs = [t.schema for t in tools.values()]
            if not job.messages:
                now = datetime.now()
                job.messages = [
                    ChatMessage("system", AGENT_SYSTEM.format(
                        now=now.strftime("%A %Y-%m-%d %H:%M"), folder=job.folder, folders=", ".join(job.allowed_folders),
                        example=now.replace(hour=10, minute=0).strftime("%Y-%m-%dT%H:%M"))),
                    ChatMessage("user", job.task),
                ]
            await job.update("running", "Started")
            while True:
                if job.tool_calls >= MAX_TOOL_CALLS or time.monotonic() - t0 > MAX_SECONDS:
                    job.result = "I hit the job limit before finishing."
                    await job.update("failed", "Limit reached")
                    break
                await self._wait_for_talk()
                eng = self.b.models.engine("agent")
                text, calls = await eng.chat_tools(job.messages, specs, self._params())
                text = text.replace("—", ", ").strip()
                job.messages.append(ChatMessage("assistant", text, tool_calls=calls or None))
                if not calls:
                    job.result = text or "Done."
                    failed = job.result.lower().lstrip().startswith(FAILURE_STARTS)
                    await job.update("failed" if failed else "done", "Could not finish" if failed else "Finished")
                    break
                for call in calls:
                    job.tool_calls += 1
                    result = await self._call(job, tools, call)
                    job.messages.append(ChatMessage("tool", result, tool_call_id=call.id))
                self._trim_images(job)
            await self._deliver(job)
        except asyncio.CancelledError:
            if job.state not in ("stopped", "failed"):
                job.result = job.result or "Stopped."
                await job.update("stopped")
        except asyncio.TimeoutError:
            job.result = "I stopped waiting for your answer. Press Retry to continue."
            await job.update("stopped", "No answer for 20 minutes")
        except Exception as exc:  # noqa: BLE001
            log.exception("job failed")
            job.result = f"Something went wrong: {str(exc)[:160]}"
            await job.update("failed", "Error")
        finally:
            if job.drive_active:
                job.drive_active = False
                await self.b.send(P.DriveSessionMsg(active=False, job_id=job.id))
            if swapped:
                try:
                    await self.b.models.switch_profile("balanced")
                except Exception:  # noqa: BLE001
                    log.exception("could not swap back to balanced")
            job.done.set()

    async def _call(self, job: Job, tools: dict[str, Tool], call) -> Any:
        """Run one tool call through the permission gate; errors become text for the model.

        Calls: Tool.tier / describe / run, PermissionPolicy.needs_prompt / record, _ask,
            Job.update, _step_text.
        Needs: the tool call parsed by the engine.
        """
        tool = tools.get(call.name)
        if tool is None:
            return f"Unknown tool {call.name}. Available: {', '.join(tools)}"
        args = call.arguments if isinstance(call.arguments, dict) else {}
        tier = tool.tier(args)
        title, detail, target = tool.describe(args)
        verdict = job.policy.needs_prompt(tool.name, tier, target)
        if verdict == "deny":
            return "The user declined this recently. Do not ask again; find another way or stop."
        if verdict == "ask":
            decision = await self._ask(job, title, detail, allow_always=tier != "always")
            if not job.policy.record(tool.name, tier, decision, target):
                await job.update(step=f"Declined: {title}")
                return "The user declined."
        await job.update(step=self._step_text(tool.name, args))
        try:
            res = await tool.run(job, args)
        except ToolError as exc:
            return f"Error: {exc}"
        except Exception as exc:  # noqa: BLE001
            log.exception("tool %s failed", tool.name)
            return f"Error: {str(exc)[:300]}"
        return res if isinstance(res, list) else str(res)

    @staticmethod
    def _step_text(name: str, args: dict) -> str:
        """Short human step line for the job card. Calls: nothing. Needs: nothing."""
        brief = {"add_reminder": lambda a: f"Adding reminder \"{a.get('title', '')}\"",
                 "create_note": lambda a: f"Creating note \"{a.get('title', '')}\"",
                 "write_file": lambda a: f"Writing {a.get('path', '')}",
                 "make_folder": lambda a: f"Creating folder {a.get('path', '')}",
                 "click": lambda a: f"Clicking {a.get('label') or a.get('target_id') or ''}",
                 "type_text": lambda a: "Typing",
                 "shell": lambda a: f"Running {a.get('cmd', '')[:40]}"}
        f = brief.get(name)
        return f(args) if f else f"Using {name.replace('mcp__', '').replace('__', ' ')}"

    @staticmethod
    def _trim_images(job: Job) -> None:
        """Keep only the newest screenshot image in the job conversation.

        Calls: nothing. Needs: nothing.
        """
        seen = False
        for m in reversed(job.messages):
            if m.role == "tool" and isinstance(m.content, list) and any(isinstance(p, ImagePart) for p in m.content):
                if seen:
                    m.content = [p for p in m.content if not isinstance(p, ImagePart)] + [TextPart("(older screenshot removed)")]
                seen = True

    async def _deliver(self, job: Job) -> None:
        """Show the result card, and speak the first sentence if the user is not mid-turn.

        Calls: Brain.send(CardShow), Brain.speak. Needs: Brain.turns for the mid-turn check.
        """
        card_id = "card_" + uuid.uuid4().hex[:8]
        await self.b.send(P.CardShow(turn_id=job.id, idx=0, card_id=card_id, title=job.title[:60],
                                     body=" ".join((job.result or "").split()[:60]), kind="result"))
        o = self.b.turns
        mid_turn = (o.turn is not None and not o.turn.finished) or o.replying is not None
        if not mid_turn and job.result:
            await self.b.speak(job.result.split(". ")[0].rstrip(".") + ".")
