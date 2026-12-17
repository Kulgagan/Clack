"""Built-in agent tools (BUILD.md 17.2).

Each tool has a schema, a permission tier (possibly dependent on arguments),
a human description for the permission prompt, and an async implementation
that receives the job context.

Tools: screenshot, ax_find, read_file, list_dir, write_file, make_folder,
applescript, add_reminder, list_reminders, create_note, calendar_today, shell,
click, type_text, key, scroll, and (only when enabled) web_fetch.
Several are macOS-only (AppleScript through `osascript`).

Calls: osascript (macOS AppleScript runner), asyncio subprocesses (shell tool),
    httpx (web_fetch), llm.engine.tool_schema, agents.permissions
    (applescript_tier, shell_denied), and Job methods (screenshot, ax_find, drive).
Needs: the running agents.loop.Job (working folder, allowed folders from the
    agents.allowed_folders setting, and the shell for screenshots and drive mode).
Used by: agents/loop.py (builtin_tools), agents/tools/mcp_client.py (Tool, ToolError).
"""

from __future__ import annotations

import asyncio
import html
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from ...llm.engine import tool_schema
from ..permissions import applescript_tier, shell_denied

if TYPE_CHECKING:
    from ..loop import Job


@dataclass
class Tool:
    """An agent tool: schema, tier function, prompt description function, implementation.

    Calls: nothing. Needs: nothing; agents/loop.py calls tier/describe/run.
    """

    name: str
    schema: dict
    tier: Callable[[dict], str]  # args -> tier
    describe: Callable[[dict], tuple[str, str, str]]  # args -> (title, detail, target)
    run: Callable[["Job", dict], Awaitable[Any]]


class ToolError(Exception):
    """A tool failure reported back to the model as the tool result. Calls: nothing. Needs: nothing."""

    pass


# ----------------------------------------------------------------- helpers
def expand(p: str) -> Path:
    """Expand ~ and resolve to an absolute path. Calls: nothing. Needs: nothing."""
    return Path(os.path.expanduser(p)).resolve()


def inside_allowed(job: "Job", p: str) -> Path:
    """Resolve a path (relative = job folder) and refuse it outside the allowed folders.

    Calls: expand. Needs: job.folder and job.allowed_folders (agents.allowed_folders setting).
    """
    path = expand(p) if os.path.isabs(os.path.expanduser(p)) else (job.folder / p).resolve()
    roots = [expand(r) for r in job.allowed_folders] + [job.folder.resolve()]
    if not any(path == r or r in path.parents for r in roots):
        raise ToolError(f"{path} is outside the allowed folders: {', '.join(str(r) for r in roots)}")
    return path


async def osascript(script: str, timeout: float = 15) -> str:
    """Run AppleScript with `osascript -e` and return stdout (macOS only).

    Calls: the macOS `osascript` tool. Needs: Automation permission for the target app.
    """
    proc = await asyncio.create_subprocess_exec("osascript", "-e", script, stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        raise ToolError("AppleScript timed out after 15 s") from None
    if proc.returncode != 0:
        raise ToolError(err.decode().strip()[:500] or "AppleScript failed")
    return out.decode().strip()


def as_string(s: str) -> str:
    """Quote a Python string as an AppleScript string literal. Calls: nothing. Needs: nothing."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def as_date_lines(var: str, iso: str) -> str:
    """AppleScript lines that build a date without locale-dependent parsing.

    Calls: nothing. Needs: an ISO 8601 date-time from the model.
    """
    dt = datetime.fromisoformat(iso.replace("Z", ""))
    return "\n".join([
        f"set {var} to current date", f"set day of {var} to 1", f"set year of {var} to {dt.year}",
        f"set month of {var} to {dt.month}", f"set day of {var} to {dt.day}", f"set hours of {var} to {dt.hour}",
        f"set minutes of {var} to {dt.minute}", f"set seconds of {var} to 0",
    ])


def strip_html(text: str) -> str:
    """Rough HTML-to-text for web_fetch results. Calls: html.unescape. Needs: nothing."""
    text = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", text)
    text = re.sub(r"(?s)<br\s*/?>|</p>|</div>|</h\d>|</li>", "\n", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


async def read_local(job: "Job", lookup) -> str | None:
    """Read the calendar or reminders through the shell (EventKit: fast, repeating events included) and
    format them as the talk reply gets them. None when the shell could not read them (no access, or no
    shell), so the caller falls back to AppleScript.

    Calls: actions.ShellRequests.ask, actions.format_calendar / format_reminders. Needs: Brain.requests.
    """
    from ...actions import format_calendar, format_reminders

    requests = getattr(job.m.b, "requests", None)
    if requests is None:
        return None
    res = await requests.ask(lookup.request(), timeout=10)
    if not res.ok:
        return None
    now = datetime.now()
    return format_calendar(lookup, res.items, now) if lookup.kind == "calendar" else format_reminders(res.items, now)


# ------------------------------------------------------------------- tools
def _screenshot() -> Tool:
    """screenshot (auto): image of the current display plus clickable element ids.

    Calls: Job.screenshot (asks the shell for a capture). Needs: Screen Recording permission.
    """
    async def run(job, args):
        """Calls: Job.screenshot. Needs: the shell connected."""
        return await job.screenshot()

    return Tool("screenshot", tool_schema("screenshot", "Take a screenshot of the user's current display. Returns the image and a list of on-screen elements with ids.", {}),
                lambda a: "auto", lambda a: ("Take a screenshot", "", ""), run)


def _ax_find() -> Tool:
    """ax_find (auto): find on-screen elements by text and role.

    Calls: Job.ax_find. Needs: Accessibility permission (AX snapshot from the shell).
    """
    async def run(job, args):
        """Calls: Job.ax_find(query, role). Needs: the shell connected."""
        return await job.ax_find(args.get("query", ""), args.get("role"))

    return Tool("ax_find", tool_schema("ax_find", "Find on-screen elements (buttons, fields, menu items) by visible text and optional role. Returns ids usable with click.",
                                       {"query": {"type": "string"}, "role": {"type": "string", "description": "optional, e.g. button"}}, ["query"]),
                lambda a: "auto", lambda a: ("Find on screen", a.get("query", ""), ""), run)


def _read_file() -> Tool:
    """read_file (auto): read a text file inside the allowed folders (max 20,000 chars).

    Calls: inside_allowed. Needs: the allowed folders.
    """
    async def run(job, args):
        """Calls: inside_allowed, Path.read_text. Needs: args["path"]."""
        p = inside_allowed(job, args["path"])
        if not p.is_file():
            raise ToolError(f"{p} is not a file")
        data = p.read_text(errors="replace")
        return data[:20000] + ("\n...(truncated)" if len(data) > 20000 else "")

    return Tool("read_file", tool_schema("read_file", "Read a text file inside the allowed folders.", {"path": {"type": "string"}}, ["path"]),
                lambda a: "auto", lambda a: ("Read a file", a.get("path", ""), a.get("path", "")), run)


def _list_dir() -> Tool:
    """list_dir (auto): list a folder inside the allowed folders (max 200 entries).

    Calls: inside_allowed. Needs: the allowed folders.
    """
    async def run(job, args):
        """Calls: inside_allowed, Path.iterdir. Needs: optional args["path"] (default: job folder)."""
        p = inside_allowed(job, args.get("path") or str(job.folder))
        if not p.is_dir():
            raise ToolError(f"{p} is not a folder")
        items = sorted(p.iterdir())[:200]
        return "\n".join(f"{'[dir] ' if i.is_dir() else ''}{i.name}" for i in items) or "(empty)"

    return Tool("list_dir", tool_schema("list_dir", "List a folder inside the allowed folders.", {"path": {"type": "string"}}),
                lambda a: "auto", lambda a: ("List a folder", a.get("path", ""), a.get("path", "")), run)


def _write_file() -> Tool:
    """write_file: ask for new files, "always" ask for overwriting an existing one.

    Calls: inside_allowed, expand. Needs: the allowed folders.
    """
    async def run(job, args):
        """Calls: inside_allowed, Path.write_text. Needs: args["path"], args["content"]."""
        p = inside_allowed(job, args["path"])
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(args.get("content", ""))
        return f"wrote {len(args.get('content', ''))} characters to {p}"

    def describe(a):
        """Permission prompt text: Create or Overwrite, path and a content preview. Calls: expand."""
        p = a.get("path", "")
        exists = False
        try:
            exists = expand(p).exists()
        except Exception:  # noqa: BLE001
            pass
        verb = "Overwrite" if exists else "Create"
        return (f"{verb} a file?", f"{p}\n{(a.get('content') or '')[:160]}", p)

    def tier(a):
        """"always" if the file exists (overwrite), else "ask". Calls: expand."""
        try:
            return "always" if expand(a.get("path", "")).exists() else "ask"
        except Exception:  # noqa: BLE001
            return "ask"

    return Tool("write_file", tool_schema("write_file", "Write a text file inside the allowed folders (relative paths go in the job folder).",
                                          {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
                tier, describe, run)


def _make_folder() -> Tool:
    """make_folder (ask): create a folder inside the allowed folders.

    Calls: inside_allowed. Needs: the allowed folders.
    """
    async def run(job, args):
        """Calls: inside_allowed, Path.mkdir. Needs: args["path"]."""
        p = inside_allowed(job, args["path"])
        p.mkdir(parents=True, exist_ok=True)
        return f"created {p}"

    return Tool("make_folder", tool_schema("make_folder", "Create a folder inside the allowed folders.", {"path": {"type": "string"}}, ["path"]),
                lambda a: "ask", lambda a: ("Create a folder?", a.get("path", ""), a.get("path", "")), run)


def _applescript() -> Tool:
    """applescript: tier from the script (auto for reads, ask for writes, always for outward actions).

    Calls: osascript, agents.permissions.applescript_tier. Needs: macOS.
    """
    async def run(job, args):
        """Calls: osascript. Needs: args["script"]."""
        return await osascript(args["script"]) or "(no output)"

    return Tool("applescript", tool_schema("applescript", "Run AppleScript for Notes, Calendar, Reminders or Finder. Prefer the dedicated tools when they fit.",
                                           {"script": {"type": "string"}}, ["script"]),
                lambda a: applescript_tier(a.get("script", "")), lambda a: ("Run AppleScript?", a.get("script", "")[:300], ""), run)


def _add_reminder() -> Tool:
    """add_reminder (ask): create an Apple Reminders item with an optional due date, notes and list.

    Calls: osascript, as_string, as_date_lines. Needs: macOS Reminders and Automation permission.
    """
    async def run(job, args):
        """Build the AppleScript from a template and run it. Calls: as_date_lines, as_string, osascript."""
        title = args["title"]
        lines = []
        props = f"name:{as_string(title)}"
        if args.get("due"):
            lines.append(as_date_lines("d", args["due"]))
            props += ", due date:d, remind me date:d"
        if args.get("notes"):
            props += f", body:{as_string(args['notes'])}"
        lst = args.get("list")
        target = f"list {as_string(lst)}" if lst else "default list"
        lines.append(f'tell application "Reminders" to make new reminder at end of {target} with properties {{{props}}}')
        await osascript("\n".join(lines))
        return f"Added reminder '{title}'" + (f" due {args['due']}" if args.get("due") else "")

    return Tool("add_reminder", tool_schema("add_reminder", "Add a reminder in Apple Reminders.",
                                            {"title": {"type": "string"}, "due": {"type": "string", "description": "local date-time ISO 8601, e.g. 2026-11-24T10:00"},
                                             "notes": {"type": "string"}, "list": {"type": "string"}}, ["title"]),
                lambda a: "ask", lambda a: ("Add a reminder?", f"\"{a.get('title', '')}\"" + (f" due {a.get('due')}" if a.get("due") else ""), ""), run)


def _list_reminders() -> Tool:
    """list_reminders (auto): list open Apple Reminders with due dates.

    Calls: read_local (the shell's EventKit read), else osascript.
    Needs: Reminders access (EventKit), or Automation permission for the AppleScript fallback.
    """
    async def run(job, args):
        """Calls: read_local (EventKit), else osascript (20 s timeout). Needs: nothing else."""
        from ...actions import Lookup

        local = await read_local(job, Lookup("reminders", span="", label="open reminders"))
        if local is not None:
            return local
        script = ('tell application "Reminders"\nset out to ""\nrepeat with r in (reminders whose completed is false)\n'
                  'set out to out & name of r\ntry\nset out to out & " (due " & (due date of r as string) & ")"\nend try\n'
                  'set out to out & linefeed\nend repeat\nreturn out\nend tell')
        return (await osascript(script, timeout=20))[:6000] or "(no open reminders)"

    return Tool("list_reminders", tool_schema("list_reminders", "List open reminders.", {}), lambda a: "auto",
                lambda a: ("Read reminders", "", ""), run)


def _create_note() -> Tool:
    """create_note (ask): create an Apple Notes note (title as heading, body as lines).

    Calls: osascript, as_string. Needs: macOS Notes and Automation permission.
    """
    async def run(job, args):
        """Calls: html.escape, as_string, osascript. Needs: args["title"], optional args["body"]."""
        body = "<h1>" + html.escape(args["title"]) + "</h1>" + "".join(f"<div>{html.escape(l) or '<br>'}</div>" for l in args.get("body", "").split("\n"))
        await osascript(f'tell application "Notes" to make new note with properties {{body:{as_string(body)}}}')
        return f"Created note '{args['title']}'"

    return Tool("create_note", tool_schema("create_note", "Create a note in Apple Notes.", {"title": {"type": "string"}, "body": {"type": "string"}}, ["title"]),
                lambda a: "ask", lambda a: ("Create a note?", a.get("title", ""), ""), run)


def _calendar_today() -> Tool:
    """calendar_today (auto): today's events from every calendar.

    Calls: read_local (the shell's EventKit read, repeating events included), else osascript (slow, and it
        misses repeating events). Needs: Calendars access (EventKit), or Automation for the fallback.
    """
    async def run(job, args):
        """Calls: read_local (EventKit), else osascript (25 s timeout). Needs: nothing else."""
        from ...actions import Lookup, span_range

        start, end, label = span_range("today", datetime.now())
        local = await read_local(job, Lookup("calendar", span="today", start=start, end=end, label=label))
        if local is not None:
            return local
        script = ('set s to current date\nset hours of s to 0\nset minutes of s to 0\nset seconds of s to 0\nset e to s + 1 * days\n'
                  'set out to ""\ntell application "Calendar"\nrepeat with c in calendars\n'
                  'repeat with ev in (every event of c whose start date >= s and start date < e)\n'
                  'set out to out & (summary of ev) & " at " & time string of (start date of ev) & linefeed\nend repeat\nend repeat\nend tell\nreturn out')
        return (await osascript(script, timeout=25))[:6000] or "(no events today)"

    return Tool("calendar_today", tool_schema("calendar_today", "Read today's calendar events.", {}), lambda a: "auto",
                lambda a: ("Read today's calendar", "", ""), run)


def _shell() -> Tool:
    """shell: run a command in the job folder (ask; "always" ask for rm / mv; deny list enforced).

    Calls: agents.permissions.shell_denied, asyncio.create_subprocess_shell. Needs: the job folder.
    """
    async def run(job, args):
        """Calls: shell_denied, create_subprocess_shell (60 s timeout). Needs: args["cmd"]."""
        cmd = args["cmd"]
        bad = shell_denied(cmd)
        if bad:
            raise ToolError("that command is not allowed")
        proc = await asyncio.create_subprocess_shell(cmd, cwd=str(job.folder), stdout=asyncio.subprocess.PIPE,
                                                     stderr=asyncio.subprocess.STDOUT)
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), 60)
        except asyncio.TimeoutError:
            proc.kill()
            raise ToolError("command timed out after 60 s") from None
        return f"exit {proc.returncode}\n" + out.decode(errors="replace")[-8000:]

    return Tool("shell", tool_schema("shell", "Run a shell command in the job folder (60 s timeout, no sudo).", {"cmd": {"type": "string"}}, ["cmd"]),
                lambda a: "always" if re.search(r"\b(rm|mv)\b", a.get("cmd", "")) else "ask",
                lambda a: ("Run a command?", a.get("cmd", ""), a.get("cmd", "")), run)


DRIVE_ASK = "Let Clack use your mouse and keyboard?"
DRIVE_DETAIL = "It will click and type in your apps until this job ends."


def _drive(name: str, description: str, params: dict, required: list[str] | None = None,
           detail: str = DRIVE_DETAIL) -> Tool:
    """A drive-mode tool (ask once per job): click, type_text, key or scroll.

    Calls: Job.drive(name, args). Needs: the shell's DriveSession.swift.
    """
    async def run(job, args):
        """Calls: Job.drive(name, args). Needs: the shell connected."""
        return await job.drive(name, args)

    return Tool(name, tool_schema(name, description, params, required), lambda a: "ask_once",
                lambda a: (DRIVE_ASK, detail, ""), run)


def _drive_tools() -> list[Tool]:
    """click (an element id or a 0-1000 point), type_text, key, scroll. Calls: _drive. Needs: nothing."""
    return [
        _drive("click", "Click an on-screen element. Prefer target_id from ax_find or screenshot; otherwise x,y in 0-1000 screen coordinates.",
               {"target_id": {"type": "integer"}, "x": {"type": "number"}, "y": {"type": "number"}, "label": {"type": "string"}},
               detail=DRIVE_DETAIL.replace("this job ends.", "this job ends. Move the mouse or press Esc to take over.")),
        _drive("type_text", "Type text into the focused field.", {"text": {"type": "string"}, "target_id": {"type": "integer"}}, ["text"]),
        _drive("key", "Press a key combination, e.g. cmd+n or return.", {"combo": {"type": "string"}}, ["combo"]),
        _drive("scroll", "Scroll by dx, dy pixels (negative dy scrolls down).", {"dx": {"type": "number"}, "dy": {"type": "number"}}),
    ]


def _web_fetch() -> Tool:
    """web_fetch (ask): fetch a URL and return its text (only when agents.web_fetch is on).

    Calls: httpx, strip_html. Needs: network access.
    """
    async def run(job, args):
        """Calls: httpx.AsyncClient.get, strip_html. Needs: args["url"]."""
        import httpx

        async with httpx.AsyncClient(timeout=20, follow_redirects=True, headers={"User-Agent": "Clack/0.1 (local assistant)"}) as c:
            r = await c.get(args["url"])
        text = strip_html(r.text) if "html" in r.headers.get("content-type", "") else r.text
        return f"HTTP {r.status_code}\n" + text[:12000]

    return Tool("web_fetch", tool_schema("web_fetch", "Fetch a web page and return its text.", {"url": {"type": "string"}}, ["url"]),
                lambda a: "ask", lambda a: ("Fetch a web page?", a.get("url", ""), a.get("url", "")), run)


def builtin_tools(web_fetch: bool = False) -> dict[str, Tool]:
    """All built-in tools by name (web_fetch only when enabled).

    Calls: every tool factory above. Needs: the agents.web_fetch setting (agents/loop.py).
    """
    tools = [_screenshot(), _ax_find(), _read_file(), _list_dir(), _write_file(), _make_folder(), _applescript(),
             _add_reminder(), _list_reminders(), _create_note(), _calendar_today(), _shell(), *_drive_tools()]
    if web_fetch:
        tools.append(_web_fetch())
    return {t.name: t for t in tools}
