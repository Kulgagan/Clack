"""Built-in agent tools (BUILD.md 17.2).

Each tool has a schema, a permission tier (possibly dependent on arguments),
a human description for the permission prompt, and an async implementation
that receives the job context.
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
    name: str
    schema: dict
    tier: Callable[[dict], str]  # args -> tier
    describe: Callable[[dict], tuple[str, str, str]]  # args -> (title, detail, target)
    run: Callable[["Job", dict], Awaitable[Any]]


class ToolError(Exception):
    pass


# ----------------------------------------------------------------- helpers
def expand(p: str) -> Path:
    return Path(os.path.expanduser(p)).resolve()


def inside_allowed(job: "Job", p: str) -> Path:
    path = expand(p) if os.path.isabs(os.path.expanduser(p)) else (job.folder / p).resolve()
    roots = [expand(r) for r in job.allowed_folders] + [job.folder.resolve()]
    if not any(path == r or r in path.parents for r in roots):
        raise ToolError(f"{path} is outside the allowed folders: {', '.join(str(r) for r in roots)}")
    return path


async def osascript(script: str, timeout: float = 15) -> str:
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
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def as_date_lines(var: str, iso: str) -> str:
    """AppleScript lines that build a date without locale-dependent parsing."""
    dt = datetime.fromisoformat(iso.replace("Z", ""))
    return "\n".join([
        f"set {var} to current date", f"set day of {var} to 1", f"set year of {var} to {dt.year}",
        f"set month of {var} to {dt.month}", f"set day of {var} to {dt.day}", f"set hours of {var} to {dt.hour}",
        f"set minutes of {var} to {dt.minute}", f"set seconds of {var} to 0",
    ])


def strip_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", text)
    text = re.sub(r"(?s)<br\s*/?>|</p>|</div>|</h\d>|</li>", "\n", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


# ------------------------------------------------------------------- tools
def _screenshot() -> Tool:
    async def run(job, args):
        return await job.screenshot()

    return Tool("screenshot", tool_schema("screenshot", "Take a screenshot of the user's current display. Returns the image and a list of on-screen elements with ids.", {}),
                lambda a: "auto", lambda a: ("Take a screenshot", "", ""), run)


def _ax_find() -> Tool:
    async def run(job, args):
        return await job.ax_find(args.get("query", ""), args.get("role"))

    return Tool("ax_find", tool_schema("ax_find", "Find on-screen elements (buttons, fields, menu items) by visible text and optional role. Returns ids usable with click.",
                                       {"query": {"type": "string"}, "role": {"type": "string", "description": "optional, e.g. button"}}, ["query"]),
                lambda a: "auto", lambda a: ("Find on screen", a.get("query", ""), ""), run)


def _read_file() -> Tool:
    async def run(job, args):
        p = inside_allowed(job, args["path"])
        if not p.is_file():
            raise ToolError(f"{p} is not a file")
        data = p.read_text(errors="replace")
        return data[:20000] + ("\n...(truncated)" if len(data) > 20000 else "")

    return Tool("read_file", tool_schema("read_file", "Read a text file inside the allowed folders.", {"path": {"type": "string"}}, ["path"]),
                lambda a: "auto", lambda a: ("Read a file", a.get("path", ""), a.get("path", "")), run)


def _list_dir() -> Tool:
    async def run(job, args):
        p = inside_allowed(job, args.get("path") or str(job.folder))
        if not p.is_dir():
            raise ToolError(f"{p} is not a folder")
        items = sorted(p.iterdir())[:200]
        return "\n".join(f"{'[dir] ' if i.is_dir() else ''}{i.name}" for i in items) or "(empty)"

    return Tool("list_dir", tool_schema("list_dir", "List a folder inside the allowed folders.", {"path": {"type": "string"}}),
                lambda a: "auto", lambda a: ("List a folder", a.get("path", ""), a.get("path", "")), run)


def _write_file() -> Tool:
    async def run(job, args):
        p = inside_allowed(job, args["path"])
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(args.get("content", ""))
        return f"wrote {len(args.get('content', ''))} characters to {p}"

    def describe(a):
        p = a.get("path", "")
        exists = False
        try:
            exists = expand(p).exists()
        except Exception:  # noqa: BLE001
            pass
        verb = "Overwrite" if exists else "Create"
        return (f"{verb} a file?", f"{p}\n{(a.get('content') or '')[:160]}", p)

    def tier(a):
        try:
            return "always" if expand(a.get("path", "")).exists() else "ask"
        except Exception:  # noqa: BLE001
            return "ask"

    return Tool("write_file", tool_schema("write_file", "Write a text file inside the allowed folders (relative paths go in the job folder).",
                                          {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
                tier, describe, run)


def _make_folder() -> Tool:
    async def run(job, args):
        p = inside_allowed(job, args["path"])
        p.mkdir(parents=True, exist_ok=True)
        return f"created {p}"

    return Tool("make_folder", tool_schema("make_folder", "Create a folder inside the allowed folders.", {"path": {"type": "string"}}, ["path"]),
                lambda a: "ask", lambda a: ("Create a folder?", a.get("path", ""), a.get("path", "")), run)


def _applescript() -> Tool:
    async def run(job, args):
        return await osascript(args["script"]) or "(no output)"

    return Tool("applescript", tool_schema("applescript", "Run AppleScript for Notes, Calendar, Reminders or Finder. Prefer the dedicated tools when they fit.",
                                           {"script": {"type": "string"}}, ["script"]),
                lambda a: applescript_tier(a.get("script", "")), lambda a: ("Run AppleScript?", a.get("script", "")[:300], ""), run)


def _add_reminder() -> Tool:
    async def run(job, args):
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
    async def run(job, args):
        script = ('tell application "Reminders"\nset out to ""\nrepeat with r in (reminders whose completed is false)\n'
                  'set out to out & name of r\ntry\nset out to out & " (due " & (due date of r as string) & ")"\nend try\n'
                  'set out to out & linefeed\nend repeat\nreturn out\nend tell')
        return (await osascript(script, timeout=20))[:6000] or "(no open reminders)"

    return Tool("list_reminders", tool_schema("list_reminders", "List open reminders.", {}), lambda a: "auto",
                lambda a: ("Read reminders", "", ""), run)


def _create_note() -> Tool:
    async def run(job, args):
        body = "<h1>" + html.escape(args["title"]) + "</h1>" + "".join(f"<div>{html.escape(l) or '<br>'}</div>" for l in args.get("body", "").split("\n"))
        await osascript(f'tell application "Notes" to make new note with properties {{body:{as_string(body)}}}')
        return f"Created note '{args['title']}'"

    return Tool("create_note", tool_schema("create_note", "Create a note in Apple Notes.", {"title": {"type": "string"}, "body": {"type": "string"}}, ["title"]),
                lambda a: "ask", lambda a: ("Create a note?", a.get("title", ""), ""), run)


def _calendar_today() -> Tool:
    async def run(job, args):
        script = ('set s to current date\nset hours of s to 0\nset minutes of s to 0\nset seconds of s to 0\nset e to s + 1 * days\n'
                  'set out to ""\ntell application "Calendar"\nrepeat with c in calendars\n'
                  'repeat with ev in (every event of c whose start date >= s and start date < e)\n'
                  'set out to out & (summary of ev) & " at " & time string of (start date of ev) & linefeed\nend repeat\nend repeat\nend tell\nreturn out')
        return (await osascript(script, timeout=25))[:6000] or "(no events today)"

    return Tool("calendar_today", tool_schema("calendar_today", "Read today's calendar events.", {}), lambda a: "auto",
                lambda a: ("Read today's calendar", "", ""), run)


def _shell() -> Tool:
    async def run(job, args):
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


def _click() -> Tool:
    async def run(job, args):
        return await job.drive("click", args)

    return Tool("click", tool_schema("click", "Click an on-screen element. Prefer target_id from ax_find or screenshot; otherwise x,y in 0-1000 screen coordinates.",
                                     {"target_id": {"type": "integer"}, "x": {"type": "number"}, "y": {"type": "number"}, "label": {"type": "string"}}),
                lambda a: "ask_once", lambda a: ("Let Sidekick use your mouse and keyboard?", "It will click and type in your apps until this job ends. Move the mouse or press Esc to take over.", ""), run)


def _type_text() -> Tool:
    async def run(job, args):
        return await job.drive("type_text", args)

    return Tool("type_text", tool_schema("type_text", "Type text into the focused field.", {"text": {"type": "string"}, "target_id": {"type": "integer"}}, ["text"]),
                lambda a: "ask_once", lambda a: ("Let Sidekick use your mouse and keyboard?", "It will click and type in your apps until this job ends.", ""), run)


def _key() -> Tool:
    async def run(job, args):
        return await job.drive("key", args)

    return Tool("key", tool_schema("key", "Press a key combination, e.g. cmd+n or return.", {"combo": {"type": "string"}}, ["combo"]),
                lambda a: "ask_once", lambda a: ("Let Sidekick use your mouse and keyboard?", "It will click and type in your apps until this job ends.", ""), run)


def _scroll() -> Tool:
    async def run(job, args):
        return await job.drive("scroll", args)

    return Tool("scroll", tool_schema("scroll", "Scroll by dx, dy pixels (negative dy scrolls down).", {"dx": {"type": "number"}, "dy": {"type": "number"}}),
                lambda a: "ask_once", lambda a: ("Let Sidekick use your mouse and keyboard?", "It will click and type in your apps until this job ends.", ""), run)


def _web_fetch() -> Tool:
    async def run(job, args):
        import httpx

        async with httpx.AsyncClient(timeout=20, follow_redirects=True, headers={"User-Agent": "Sidekick/0.1 (local assistant)"}) as c:
            r = await c.get(args["url"])
        text = strip_html(r.text) if "html" in r.headers.get("content-type", "") else r.text
        return f"HTTP {r.status_code}\n" + text[:12000]

    return Tool("web_fetch", tool_schema("web_fetch", "Fetch a web page and return its text.", {"url": {"type": "string"}}, ["url"]),
                lambda a: "ask", lambda a: ("Fetch a web page?", a.get("url", ""), a.get("url", "")), run)


def builtin_tools(web_fetch: bool = False) -> dict[str, Tool]:
    tools = [_screenshot(), _ax_find(), _read_file(), _list_dir(), _write_file(), _make_folder(), _applescript(),
             _add_reminder(), _list_reminders(), _create_note(), _calendar_today(), _shell(), _click(), _type_text(), _key(), _scroll()]
    if web_fetch:
        tools.append(_web_fetch())
    return {t.name: t for t in tools}
