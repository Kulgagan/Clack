"""Quick actions inside a talk turn: open an app or website, read the calendar or the reminders.

The talk model asks for them with tags in its reply: [OPEN:Calendar] opens an app (it never waits for
the model), and [LOOKUP:calendar today] stops the reply, reads the data on the Mac (EventKit in the
shell, milliseconds) and continues the same reply with the result added to the conversation as a tool
response, so only the new lines are read. Nothing looks at the screen again: after an [OPEN] the shell
sends the new screen's Accessibility elements and text (no image), and the buddy points at each item
by name as the reply says it. These actions only open things and read; anything that changes data
stays with the agents (agents/loop.py) and their permission prompts.

The system prompt does not mention them: with a rule there, explanations of the screen drew a new diagram
more often (bench/explain_pointing_eval.py, 14% -> 23% of replies). Instead the words decide (no model call):
a plain question about the calendar or reminders (intent) starts its reply without the model, "Let me check
your calendar." [LOOKUP:...], and the model answers from the data (TurnActions.canned); words that ask to
open something (asks_to_open) get a one-line note naming [OPEN]. Every other turn reads exactly what it did
before.

Calls: protocol (ActionRequest / ActionResult), pointing (words_key, named_element), vision.snap.Element.
Needs: the shell's Control/QuickActions.swift (answers action.request), the actions.enabled setting.
Used by: server.Brain (owns ShellRequests, routes action.result), turn.py (TurnActions per turn,
    intent, anchor_for), agents/tools/builtin.py (calendar_today reads through ShellRequests),
    bench/quick_action_eval.py.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from . import protocol as P
from .pointing import words_key
from .vision.snap import Element

if TYPE_CHECKING:
    from .turn import Turn, TurnOrchestrator

log = logging.getLogger(__name__)

MAX_HOPS = 2  # [LOOKUP] continuations per reply
MAX_ACT_STEPS = 8  # clicks, keys, typing and opens per reply in the act loop
SETTLE_S = 0.5  # after a click or key, before the window is read again (menus and panes animate)
MAX_CONTROLS = 40  # controls listed per step (about 10 tokens each)
STEP_TAGS = {"OPEN", "CLICK", "TYPE", "WRITE", "KEY"}  # the act loop's steps ([WRITE] = [TYPE:text])
LOOKUP_TIMEOUT_S = 8.0  # a first Calendars permission prompt waits for the user, so this is generous
MAX_ITEMS = 20
ANCHOR_ID_BASE = 2_000_000  # ids for item anchors, clear of AX ids and OCR ids (turn.OCR_ID_BASE)
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


# ------------------------------------------------------------ shell round trips
class ShellRequests:
    """Round trips with the shell, matched by request id: action.request -> action.result, and the act loop's
    drive.action -> drive.result.

    Calls: the send function (Brain.send). Needs: Brain.handle to pass every action.result, and each
    drive.result this owns (owns()), to resolve().
    """

    def __init__(self, send: Callable[[P.Msg], Awaitable[None]]) -> None:
        """Keep the send function. Calls: nothing. Needs: nothing."""
        self._send = send
        self._pending: dict[str, asyncio.Future] = {}

    async def ask(self, msg: P.Msg, timeout: float = LOOKUP_TIMEOUT_S):
        """Send a request and wait for its result; a timeout (no shell, or a hung app) comes back as a
        failed result of the same kind instead of an exception. Calls: send. Needs: a connected shell."""
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._pending[msg.request_id] = fut
        try:
            await self._send(msg)
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            if isinstance(msg, P.DriveAction):
                return P.DriveResult(request_id=msg.request_id, ok=False, error="timeout")
            return P.ActionResult(request_id=msg.request_id, ok=False, error="timeout")
        finally:
            self._pending.pop(msg.request_id, None)

    def owns(self, request_id: str) -> bool:
        """True while a request with this id waits here. Calls: nothing."""
        return request_id in self._pending

    def resolve(self, msg: P.Msg) -> None:
        """Hand a result to its waiting request (late or unknown ones are dropped). Calls: nothing."""
        fut = self._pending.get(msg.request_id)
        if fut is not None and not fut.done():
            fut.set_result(msg)


def new_request(kind: str, **kw: Any) -> P.ActionRequest:
    """An action.request with a fresh id. Calls: nothing. Needs: nothing."""
    return P.ActionRequest(request_id="act_" + uuid.uuid4().hex[:8], kind=kind, **kw)


# ------------------------------------------------------------------- lookups
@dataclass
class Lookup:
    """What to read: the calendar over a span of days, or the open reminders.

    Calls: nothing. Needs: built by parse_lookup / intent.
    """

    kind: str  # "calendar" | "reminders"
    span: str = "today"  # today | tomorrow | yesterday | week | next week | weekend | a weekday | YYYY-MM-DD
    start: datetime | None = None
    end: datetime | None = None
    label: str = ""  # "today, Wednesday 16 December"

    @property
    def key(self) -> str:
        """Identity for reusing a prefetched read. Calls: nothing."""
        return f"{self.kind}:{self.start.isoformat() if self.start else ''}:{self.end.isoformat() if self.end else ''}"

    @property
    def view(self) -> str:
        """The Calendar view that shows this span: "day" for one day, else "week". Calls: nothing."""
        return "day" if self.start and self.end and self.end - self.start <= timedelta(days=1) else "week"

    def request(self) -> P.ActionRequest:
        """The action.request that reads it. Calls: new_request, wire_time. Needs: nothing."""
        if self.kind == "reminders":
            return new_request("reminders")
        return new_request("calendar", start=wire_time(self.start), end=wire_time(self.end))


def wire_time(dt: datetime | None) -> str:
    """Local "YYYY-MM-DDTHH:MM" as the protocol carries times. Calls: nothing."""
    return dt.strftime("%Y-%m-%dT%H:%M") if dt else ""


def parse_wire_time(s: str) -> datetime | None:
    """The reverse of wire_time ("" or garbage: None). Calls: datetime.fromisoformat."""
    try:
        return datetime.fromisoformat(s) if s else None
    except ValueError:
        return None


def _day_label(d: date, today: date) -> str:
    """"today, Wednesday 16 December", "tomorrow, Thursday 17 December" or "Friday 18 December". Calls: nothing."""
    name = f"{d.strftime('%A')} {d.day} {d.strftime('%B')}"
    rel = {0: "today", 1: "tomorrow", -1: "yesterday"}.get((d - today).days)
    return f"{rel}, {name}" if rel else name


def span_range(span: str, now: datetime) -> tuple[datetime, datetime, str]:
    """The start, end and spoken label of a span of days ("today", "friday", "week", "2026-12-18", ...).
    A weekday is the next one (today if it is today); "week" is today and the 6 days after it.
    Calls: _day_label. Needs: nothing.
    """
    today = now.date()
    s = span.lower().strip()
    m = re.search(r"\d{4}-\d{2}-\d{2}", s)
    if m:
        try:
            d = date.fromisoformat(m.group(0))
        except ValueError:
            d = today
    elif "next week" in s:
        d0 = today + timedelta(days=7 - today.weekday())  # next Monday
        start = datetime.combine(d0, datetime.min.time())
        return start, start + timedelta(days=7), f"next week, {d0.day} to {(d0 + timedelta(days=6)).day} {(d0 + timedelta(days=6)).strftime('%B')}"
    elif "weekend" in s:
        d0 = today + timedelta(days=(5 - today.weekday()) % 7) if today.weekday() < 6 else today
        start = datetime.combine(d0, datetime.min.time())
        days = 2 if d0.weekday() == 5 else 1
        return start, start + timedelta(days=days), "this weekend"
    elif "week" in s or "7 days" in s or "seven days" in s:
        start = datetime.combine(today, datetime.min.time())
        last = today + timedelta(days=6)
        return start, start + timedelta(days=7), f"the next 7 days, {today.day} to {last.day} {last.strftime('%B')}"
    elif "tomorrow" in s:
        d = today + timedelta(days=1)
    elif "yesterday" in s:
        d = today - timedelta(days=1)
    else:
        wd = next((i for i, n in enumerate(WEEKDAYS) if re.search(rf"\b{n}\b", s)), None)
        d = today + timedelta(days=(wd - today.weekday()) % 7) if wd is not None else today
    start = datetime.combine(d, datetime.min.time())
    return start, start + timedelta(days=1), _day_label(d, today)


def parse_lookup(arg: str, now: datetime | None = None) -> Lookup | None:
    """A [LOOKUP:...] argument as a Lookup: "calendar today", "calendar friday", "calendar week",
    "reminders". None for anything else. Calls: span_range. Needs: nothing.
    """
    now = now or datetime.now()
    a = arg.lower().strip()
    if re.search(r"\b(?:reminders?|to-?dos?|to do)\b", a):
        return Lookup("reminders", span="", label="open reminders")
    if re.search(r"\b(?:calendar|schedule|agenda|events?|meetings?)\b", a):
        span = re.sub(r"\b(?:calendar|schedule|agenda|events?|meetings?|my|the|for|on|of|'s)\b", " ", a).strip(" :,;") or "today"
        start, end, label = span_range(span, now)
        return Lookup("calendar", span=span, start=start, end=end, label=label)
    return None


# What a question asks for, read from the transcript as the reply starts (no model call). A match starts the
# reply without the model: Clack says "Let me check your calendar.", reads it, and the model answers from the
# data (TurnActions.canned). So only plain questions about their own calendar or reminders match: not a plain
# mention ("how do I add a calendar widget?", "explain the calendar in this screenshot", "my day was long"),
# nor a how-to question ("how do I share my calendar?").
_DAY_WORDS = (r"today|tonight|this (?:morning|afternoon|evening)|tomorrow|yesterday|this week|next week"
              r"|(?:this |the )?weekend|" + "|".join(WEEKDAYS))
_CAL_STRONG = re.compile(
    r"\b(?:my|our) (?:calendar|schedule|agenda)\b|\bcalendar (?:for |on )?(?:" + _DAY_WORDS + r")\b", re.IGNORECASE)
_CAL_WEAK = re.compile(  # only with a day: "what do I have today?", "am I free on Friday?", "my meetings tomorrow"
    r"\b(?:what do i have|what have i got|what i have(?: got)?|what i (?:need|have) to do|what(?:'s| is) on|anything on"
    r"|am i (?:free|busy)|(?:do i have |got )?any (?:meetings?|plans?|events?|appointments?)"
    r"|do i have (?:meetings?|plans?|events?|appointments?)|my (?:day|week|meetings?|appointments?|events?|plans?))\b",
    re.IGNORECASE)
_REM_INTENT = re.compile(
    r"\bmy (?:reminders?|to-?dos?|to do list)\b|\breminders (?:app|list)\b|\b(?:open|read|check|show me|list) (?:the |my )?reminders\b"
    r"|\bwhat(?:'s| is) on my (?:to-?do|to do) list\b", re.IGNORECASE)
_HOWTO = re.compile(r"^\W*(?:how (?:do|can|could|would|should) (?:i|you|we)|how to|why|can i|is it possible|what is a)\b",
                    re.IGNORECASE)
# A request to open an app or website starts with the verb ("open Spotify", "can you launch Notes?", "go to
# github.com"); a how-to question ("how do I open Terminal?") is not one.
_OPEN_ASK = re.compile(
    r"^\W*(?:(?:hey|ok|okay),? )?(?:clack,? )?(?:(?:can|could|would|will) you |please |go ahead and |just )*"
    r"(?:open|launch|bring up|pull up|switch to|go to (?=\S+\.[a-z]{2,}))\b", re.IGNORECASE)
# Only opening it: "open my calendar" does not ask what is in it.
_ONLY_OPEN = re.compile(
    r"^\W*(?:(?:can|could|would|will) you |please |just )*(?:open|launch|bring up|pull up|switch to) (?:up )?"
    r"(?:my |the )?(?:apple )?(?:calendar|reminders)(?: app)?(?: (?:please|for me))?\W*$", re.IGNORECASE)
# The whole request is "open <name>" ("Open Safari.", "can you launch the Notes app please"): Clack opens it
# without the model, which once wrote [OPEN:https://www.apple.com/safari/] for "Open Safari." (fake_shell).
_DIRECT_OPEN = re.compile(
    r"^\W*(?:(?:hey|ok|okay),? )?(?:clack,? )?(?:(?:can|could|would|will) you |please |just )*"
    r"(?:open|launch|bring up|pull up|switch to) (?:up )?(?:the |my )?(?P<name>[\w.&'+-]+(?: [\w.&'+-]+){0,2}?)"
    r"(?: app| application)?(?: for me| please| now)*[\s.!?]*$", re.IGNORECASE)
_NOT_AN_APP = {"it", "this", "that", "them", "these", "those", "up", "file", "folder", "link", "menu", "tab", "window",
               "new tab", "new window", "a new tab", "a new window", "settings menu", "page", "door", "doors"}
_OPEN_DATA_APP = re.compile(r"\bopen (?:up )?(?:my |the |apple )?(calendar|reminders)\b", re.IGNORECASE)
_SPAN_WORDS = re.compile(r"\b(?:" + _DAY_WORDS + r"|(?:next|this) \d+ days|\d{4}-\d{2}-\d{2})\b", re.IGNORECASE)


def intent(text: str, now: datetime | None = None) -> Lookup | None:
    """The calendar or reminders read a question will need, if it plainly asks for one ("open my calendar
    and tell me what I have today", "what's on my schedule tomorrow?", "read my reminders"). Only for
    reading ahead, the right Calendar day, and starting the reply without the model (TurnActions.canned).
    Calls: span_range.
    """
    now = now or datetime.now()
    if not text or _ONLY_OPEN.match(text) or _HOWTO.match(text):
        return None
    if _REM_INTENT.search(text) and not re.search(r"\bcalendar\b", text, re.IGNORECASE):
        return Lookup("reminders", span="", label="open reminders")
    m = _SPAN_WORDS.search(text)
    if _CAL_STRONG.search(text) or (m is not None and _CAL_WEAK.search(text)):
        span = m.group(0) if m else "today"
        start, end, label = span_range(span, now)
        return Lookup("calendar", span=span, start=start, end=end, label=label)
    return None


_NOT_OPEN = re.compile(r"\b(?:don'?t|do not|no need to|without)\b[^.?!]*\bopen", re.IGNORECASE)


def open_asked(text: str) -> str:
    """"Calendar" or "Reminders" when the question says to open that app ("open my calendar and ..."),
    else "" (also for "don't open my calendar, just tell me"). Calls: nothing."""
    m = _OPEN_DATA_APP.search(text or "")
    return m.group(1).capitalize() if m and not _NOT_OPEN.search(text) else ""


def direct_open(text: str) -> str:
    """The app or website when the whole request is to open it ("Open Safari." -> "Safari"), else "" (longer
    requests, and "open it", "open a new tab", "open the file"). Calls: nothing."""
    m = _DIRECT_OPEN.match(text or "")
    if not m:
        return ""
    name = m.group("name").strip(" .")
    low = name.lower()
    if low in _NOT_AN_APP or low.split()[0] in ("a", "an", "some", "any") or low.split()[-1] in _NOT_AN_APP:
        return ""
    return name


def asks_to_open(text: str) -> bool:
    """True when the words ask to open an app or website. Calls: nothing."""
    return bool(_OPEN_ASK.match(text or ""))


# The note at the end of the prompt when the words ask to open an app or website, the only place the talk
# model learns about [OPEN] (about 30 tokens).
OPEN_NOTE = ("\n[note] You can open apps and websites on their Mac: say so in a few words and write "
             "[OPEN:app name] or [OPEN:https://address].")


# ------------------------------------------------------------------ formatting
def clock(dt: datetime) -> str:
    """A time as it is said: "9 am", "12:30 pm", "12 pm". Calls: nothing."""
    h = dt.hour % 12 or 12
    mm = f":{dt.minute:02d}" if dt.minute else ""
    return f"{h}{mm} {'am' if dt.hour < 12 else 'pm'}"


def duration(s: datetime, e: datetime | None) -> str:
    """How long an event lasts: "30 minutes", "1 hour", "1 hour 30 minutes", "" for none. Calls: nothing."""
    if e is None or e <= s:
        return ""
    mins = int((e - s).total_seconds() // 60)
    h, m = divmod(mins, 60)
    parts = ([f"{h} hour{'s' if h != 1 else ''}"] if h else []) + ([f"{m} minutes"] if m else [])
    return " ".join(parts)


def format_calendar(lu: Lookup, items: list[P.DataItem], now: datetime) -> str:
    """The calendar read as plain lines the model can talk from: the span, the time now, then one event
    per line, its start time first as it is said and then how long it lasts ("- 9 am: Standup (Work),
    30 minutes, at Room 4"), past ones today marked as over. The 9B misread "9:00 to 9:30 am" ranges
    when it put several events in one sentence (quick_action_eval), so there are none.
    Calls: parse_wire_time, clock, duration. Needs: items from the shell (in time order, all-day first).
    """
    multi = lu.view == "week"
    if not items:
        return f"Calendar for {lu.label}: no events."
    # The time now only when the span includes today: with it, "Friday" answers said an event was "already
    # passed since it's Wednesday evening" (quick_action_eval).
    has_today = lu.start is not None and lu.end is not None and lu.start <= now < lu.end
    when_now = f" It is {clock(now)} now." if has_today else ""
    lines = [f"Calendar for {lu.label}.{when_now} {len(items)} event{'s' if len(items) != 1 else ''}:"]
    for it in items[:MAX_ITEMS]:
        s, e = parse_wire_time(it.start), parse_wire_time(it.end)
        when = "all day" if it.all_day or s is None else clock(s)
        if multi and s is not None:
            when = f"{s.strftime('%A')} {s.day}, {when}"
        line = f"- {when}: {it.title.strip() or 'Untitled event'}" + (f" ({it.source})" if it.source else "")
        long = "" if it.all_day or s is None else duration(s, e)
        line += "".join(f", {x}" for x in (long, f"at {it.location[:60]}" if it.location else "") if x)
        if has_today and not it.all_day and e is not None and e <= now:
            line += " (already over)"
        lines.append(line)
    if len(items) > MAX_ITEMS:
        lines.append(f"- and {len(items) - MAX_ITEMS} more")
    return "\n".join(lines)


def format_reminders(items: list[P.DataItem], now: datetime) -> str:
    """Open reminders as lines: "- Call the dentist, due tomorrow at 10:00 am (Personal)", overdue marked.
    Calls: parse_wire_time, clock. Needs: items from the shell (due ones first).
    """
    if not items:
        return "Reminders: none open."
    # Not "Open reminders, 3": after "Opening Reminders." the 9B took that for done and said nothing.
    lines = [f"{len(items)} reminder{'s' if len(items) != 1 else ''} still to do. It is {clock(now)} on "
             f"{now.strftime('%A %d %B')} now:"]
    for it in items[:MAX_ITEMS]:
        due = ""
        d = parse_wire_time(it.start)
        if d is not None:
            days = (d.date() - now.date()).days
            day = {0: "today", 1: "tomorrow", -1: "yesterday"}.get(days, f"{d.strftime('%A')} {d.day} {d.strftime('%B')}")
            overdue = days < 0 if it.all_day else d < now
            due = f", due {day}" + ("" if it.all_day else f" at {clock(d)}") + (" (overdue)" if overdue else "")
        src = f" ({it.source})" if it.source else ""
        lines.append(f"- {it.title.strip() or 'Untitled'}{due}{src}")
    if len(items) > MAX_ITEMS:
        lines.append(f"- and {len(items) - MAX_ITEMS} more")
    return "\n".join(lines)


ERRORS = {
    "access_denied": ("Clack is not allowed to read their {what}. Tell them to turn on {setting} for Clack in "
                      "System Settings, Privacy and Security, then ask again."),
    "timeout": "Their {what} could not be read just now. Tell them so, briefly.",
}


def result_text(lu: Lookup, res: P.ActionResult, now: datetime, opened: str = "") -> str:
    """What goes back to the model after a [LOOKUP]: the data (or why there is none), where it is on
    screen, and how to talk about it. Calls: format_calendar, format_reminders. Needs: nothing.
    """
    what = "calendar" if lu.kind == "calendar" else "reminders"
    if not res.ok:
        tpl = ERRORS.get(res.error or "", ERRORS["timeout"])
        return tpl.format(what=what, setting="Calendars" if lu.kind == "calendar" else "Reminders")
    body = format_calendar(lu, res.items, now) if lu.kind == "calendar" else format_reminders(res.items, now)
    # The 9B sometimes answered "no meetings on Friday" over an event not called a meeting, or wrote the
    # [LOOKUP] tag again instead of answering (quick_action_eval), hence the last two sentences.
    tail = ["Now answer their question from this list. Any item listed counts, whatever they called it (a meeting, "
            "a plan, an event). Use short spoken sentences: one item per sentence, each item's name exactly as "
            "written, the time said simply (\"at nine\", \"from noon to one\"). Items already over get a few "
            "words each, still by name (\"Standup at nine is done.\"). No dates in full, lists, brackets or tags, "
            "except [SEEN] at the end."]
    if opened:
        tail.insert(0, f"{opened} is opening on their screen; the cursor points at each item as you name it.")
    return body + "\n" + " ".join(tail)


def tool_message(text: str):
    """The result as a user message wrapped in <tool_response>, which Qwen's chat template renders the
    same as a tool message (and an OpenAI-compatible server accepts without a tool call id).
    Calls: llm.engine.ChatMessage. Needs: nothing.
    """
    from .llm.engine import ChatMessage

    return ChatMessage("user", f"<tool_response>\n{text}\n</tool_response>")


# ------------------------------------------------------- pointing at the items
def anchors(items: list[P.DataItem], screen: list[Element]) -> list[Element]:
    """Elements named exactly like the items, placed on the screen text or element that shows each
    title ("9:00 AM Standup" holds "Standup"); the top-most when several do. Titles two items share
    are left out (which one the reply means is unclear). Calls: words_key. Needs: the new screen's elements.
    """
    keys = [words_key(it.title) for it in items]
    out: list[Element] = []
    for i, (it, k) in enumerate(zip(items, keys)):
        if len(k) < 3 or keys.count(k) > 1:
            continue
        hits = [e for e in screen if f" {k} " in f" {words_key(e.title or e.description or e.value)} "]
        if not hits:
            continue
        e = min(hits, key=lambda h: (h.frame[1], h.frame[0]))
        out.append(Element(id=ANCHOR_ID_BASE + i, role="AXStaticText", frame=e.frame, title=it.title.strip()))
    return out


def anchor_for(sentence: str, items: list[Element], skip: set[str]) -> tuple[Element, str] | None:
    """The item a sentence names: the earliest one whose title appears in it as whole words (short titles
    like "Gym" count here, unlike general screen text). Calls: words_key. Needs: anchors().
    """
    said = f" {words_key(sentence)} "
    best = None
    for e in items:
        k = words_key(e.title)
        if not k or k in skip:
            continue
        i = said.find(f" {k} ")
        if i >= 0 and (best is None or i < best[0] or (i == best[0] and len(k) > len(best[2]))):
            best = (i, e, k)
    return (best[1], best[2]) if best else None


def screen_elements(res: P.ActionResult, ocr_base: int) -> tuple[list[Element], list[Element]]:
    """The new screen after an [OPEN]: (screen text as static-text elements, Accessibility elements),
    as turn.py keeps them for pointing. Calls: Element.from_dict. Needs: an ActionResult from open.
    """
    words = [Element(id=ocr_base + i, role="AXStaticText", frame=tuple(it.frame), title=it.text)  # type: ignore[arg-type]
             for i, it in enumerate(res.screen_text) if it.text.strip() and len(it.frame) == 4]
    ax = [Element.from_dict(e.model_dump()) for e in res.elements]
    return words, ax


# ------------------------------------------------------------------ the act loop
# A request to do something on the Mac, said as an order ("turn on dark mode", "open Notes and start a new
# note", "click the blue button", "add buy milk to my reminders"): the reply clicks through the apps itself,
# one step at a time. Questions ("how do I turn on dark mode?") still get the pointing walkthrough; drafts
# ("reply saying ...") still go into [TYPE]; "find" and "show me" are questions about the screen.
_DO = re.compile(
    r"^\W*(?:(?:hey|ok|okay|so),? )?(?:clack,? )?(?:(?:can|could|would|will) you |please |go ahead and |just |now )*"
    r"(?:open|launch|turn (?:on|off|up|down)|switch (?:on|off|to)|toggle|enable|disable|click|press|tap|hit|go to|"
    r"navigate to|go back|bring up|pull up|create|add|start|stop|pause|play|resume|mute|unmute|set|change|close|quit|"
    r"search for|look up|delete|empty|archive|select|scroll|minimize|maximize|hide|move|rename|save|print|undo|"
    r"redo|lock|connect|disconnect|share|bookmark|zoom|increase|decrease|lower|raise|sort|mark|pin|star|duplicate|"
    r"new|type)\b", re.IGNORECASE)


_LOOK = re.compile(r"^\W*(?:(?:hey|ok|okay|so),? )?(?:clack,? )?(?:(?:can|could|would|will) you |please |go ahead and |just |now )*"
                   r"(?:open|launch|bring up|pull up|switch to|go to)\b", re.IGNORECASE)


def do_intent(text: str) -> bool:
    """True when the words ask Clack to do something in the Mac's apps (an order, not a question).
    Calls: nothing."""
    return bool(_DO.match(text or "")) and not _HOWTO.match(text or "")


def changes_something(text: str) -> bool:
    """An order that does more than open or show something ("add call mom to my reminders", "delete this
    event"): it goes to the act loop even when it names the calendar or reminders. Calls: do_intent."""
    return do_intent(text) and not _LOOK.match(text or "")


# Short names for the Accessibility roles a step can act on.
_ROLE_NAMES = {
    "AXButton": "button", "AXCheckBox": "checkbox", "AXRadioButton": "option", "AXPopUpButton": "menu",
    "AXMenuButton": "menu", "AXMenuItem": "menu item", "AXMenuBarItem": "menu", "AXLink": "link",
    "AXTextField": "field", "AXSearchField": "search field", "AXTextArea": "text area", "AXComboBox": "field",
    "AXTab": "tab", "AXDisclosureTriangle": "disclosure", "AXSlider": "slider", "AXRow": "row", "AXCell": "cell",
    "AXIncrementor": "stepper", "AXColorWell": "color", "AXDockItem": "dock item",
}


@dataclass
class Control:
    """One numbered thing a step can act on: an Accessibility element (pressed through its id) or a line of
    screen text (clicked at its middle). Calls: nothing."""

    n: int
    kind: str
    label: str
    el: Element
    ax: bool  # an Accessibility element: drive.action presses it by id
    state: str = ""

    def line(self) -> str:
        """'#12 option "Dark" (on)'. Calls: nothing."""
        return f'#{self.n} {self.kind} "{self.label}"' + (f" ({self.state})" if self.state else "")


def controls_from(ax: list[Element], words: list[Element], limit: int = MAX_CONTROLS) -> list[Control]:
    """The controls a step can act on, top to bottom: labelled Accessibility controls first, then short
    static text (System Settings' sidebar is text), then, when Accessibility names few controls (web
    pages, Electron apps), lines of screen text. Labels two controls share are kept once.
    Calls: nothing. Needs: elements from the shell (turn.ax_snapshot, or an action.result)."""
    picked: list[tuple[Element, str, str, bool, str]] = []
    seen: set[str] = set()

    def add(e: Element, kind: str, label: str, is_ax: bool, state: str = "") -> None:
        key = f"{kind}:{label.lower()}"
        if not label or key in seen or e.frame[2] < 2 or e.frame[3] < 2:
            return
        seen.add(key)
        picked.append((e, kind, label, is_ax, state))

    for e in ax:
        kind = _ROLE_NAMES.get(e.role)
        if kind is None:
            continue
        label = (e.title or e.description or e.help or "").strip()[:50]
        state = ""
        if kind in ("checkbox", "option") and e.value in ("0", "1"):
            state = "on" if e.value == "1" else "off"
        elif kind in ("field", "search field", "text area", "menu", "slider") and e.value:
            state = f"now: {e.value.strip()[:30]}"
            label = label or kind
        add(e, kind, label, True, state)
    n_interactive = len(picked)
    for e in ax:
        if e.role == "AXStaticText":
            add(e, "text", (e.title or e.value or "").strip()[:50], True)
    if n_interactive < 6:
        for e in words:
            if 2 <= len(e.title.strip()) <= 50:
                add(e, "text", e.title.strip(), False)
    interactive, text = picked[:n_interactive], picked[n_interactive:]
    chosen = interactive[:limit] + text[: max(0, limit - len(interactive))]
    chosen.sort(key=lambda c: (round(c[0].frame[1] / 8), c[0].frame[0]))  # reading order, rows of about 8 pt
    return [Control(n=i + 1, kind=k, label=lab, el=e, ax=is_ax, state=st) for i, (e, k, lab, is_ax, st) in enumerate(chosen)]


def controls_text(app: str, window: str, controls: list[Control]) -> str:
    """'Now in System Settings (Appearance):' and one line per control. Calls: Control.line."""
    where = f"{app} ({window})" if window and window != app else (app or "the front app")
    if not controls:
        return f"Now in {where}. No controls could be read here."
    return f"Now in {where}:\n" + "\n".join(c.line() for c in controls)


# The 9B at first argued instead of acting ("I can't turn off Wi-Fi from the Safari controls you have open"),
# wrote [TYPE:...] for typing, and clicked the same control over and over (bench/act_eval.py: 3 of 16 done).
# Hence: it may open any app, where Mac settings live, a worked example (not one of the eval's tasks),
# [TYPE:text], and "Nothing changed on screen" in a step's result.
DO_RULES = (
    "You can open any app and click anything in it. Never say you cannot; take the first step. Work in steps, one "
    "tag per step:\n"
    "[OPEN:app name] opens an app or website. Mac settings (appearance, Wi-Fi, Bluetooth, sound, displays, battery, "
    "focus) are in System Settings: open it, click the setting's name in its list, then the switch or option.\n"
    "[CLICK:#n] clicks control n of the newest list. [TYPE:text] types into the field you clicked. [KEY:return] "
    "presses keys (return, escape, cmd+n).\n"
    "Each step: a few words, then one tag, then stop. The new controls come back to you. When the newest list "
    "shows it is done, say so in one short sentence with no tag.\n"
    "For example, for \"turn on Do Not Disturb\": Opening System Settings. [OPEN:System Settings] (its controls "
    "come back) Going to Focus. [CLICK:#6] (the Focus controls come back) Switching it on. [CLICK:#19] (the list "
    "shows checkbox \"Do Not Disturb\" (on)) Do Not Disturb is on.")
NEXT_STEP = "Next step (a few words, then one tag), or say in one sentence that it is done."
# What Clack says at once in an act reply, and the start of the model's reply text too: once its reply has
# begun "On it.", the 9B stopped opening with "I can't control your Mac" (bench/act_eval.py).
ACK = "On it. "
UNCHANGED = "Nothing changed on screen. Try a different control or way, or say it could not be done."


def find_control(arg: str, controls: list[Control]) -> Control | None:
    """The control a [CLICK] names: "#12" or "12", else a label ("Dark", "#12 Dark") matched exactly, then
    as the start of a label. Calls: nothing."""
    a = arg.strip()
    m = re.match(r"^#?\s*(\d+)\b", a)
    if m:
        n = int(m.group(1))
        return next((c for c in controls if c.n == n), None)
    want = a.strip("\"' ").lower()
    if not want:
        return None
    return (next((c for c in controls if c.label.lower() == want), None)
            or next((c for c in controls if c.label.lower().startswith(want)), None))


# ------------------------------------------------------------------ per turn
@dataclass
class TurnActions:
    """The quick actions of one talk turn: what the question asks for (read ahead at release), the app
    being opened, and the reads the reply asked for.

    Calls: ShellRequests.ask, intent, open_asked, asks_to_open, parse_lookup, result_text, anchors,
        screen_elements.
    Needs: the TurnOrchestrator (Brain.requests, send) and the turn.
    """

    o: "TurnOrchestrator"
    t: "Turn"
    planned: Lookup | None = None  # what the transcript asks for
    planned_open: str = ""  # "Calendar" / "Reminders" when the question says to open it (and read it)
    direct: str = ""  # the whole request is to open this (direct_open)
    open_ask: bool = False  # the words ask to open an app or website
    reads: dict[str, asyncio.Task] = field(default_factory=dict)  # Lookup.key -> read task
    opening: asyncio.Task | None = None
    opened_app: str = ""
    open_failed: str = ""  # the target, when it could not be opened
    open_error: str = ""
    items: list[P.DataItem] = field(default_factory=list)  # the last read's items (anchors)
    answered: set[str] = field(default_factory=set)  # lookups already given to the reply
    doing: bool = False  # the words ask Clack to do something: the reply clicks through the apps (act loop)
    controls: list[Control] = field(default_factory=list)  # what the act loop's next [CLICK] can name
    where: tuple[str, str] = ("", "")  # (app, window) the controls are in
    steps: int = 0  # act-loop steps taken
    driving: bool = False  # drive mode is on in the shell (the kill switch is armed)
    killed: bool = False  # the user took over (moved the mouse, Esc)

    @property
    def requests(self) -> ShellRequests:
        """The Brain's shell round trips. Calls: nothing."""
        return self.o.b.requests

    def is_step(self, name: str) -> bool:
        """True for a tag the act loop runs as a step now (in an act reply, within the step budget). Calls: nothing."""
        return self.doing and name in STEP_TAGS and self.steps < MAX_ACT_STEPS

    def do_note(self) -> str:
        """The note at the end of an act reply's prompt: the rules and the controls of the window now (about
        300 to 500 tokens). Calls: controls_text."""
        return ("\n[note] Do this for them now, on their Mac, by using its apps. " + DO_RULES + "\n"
                + controls_text(*self.where, self.controls))

    async def act(self, name: str, arg: str) -> str:
        """Run one act-loop step ([OPEN], [CLICK], [WRITE], [KEY]) and return what the reply learns: what was
        done, and the controls now. The buddy flies to each control before it is clicked.
        Calls: open, _drive, read_controls. Needs: drive mode in the shell (DriveSession.swift)."""
        self.steps += 1
        t = self.t
        t.metrics["act_steps"] = self.steps
        if name == "OPEN":
            self.opening = None
            self.open(arg)
            try:
                await asyncio.wait_for(asyncio.shield(self.opening), LOOKUP_TIMEOUT_S)
            except asyncio.TimeoutError:
                pass
            if self.open_failed:
                done, self.open_failed = f"Could not open {arg} ({self.open_error or 'failed'}).", ""
            else:
                done = f"Opened {arg}."
        elif name == "CLICK":
            c = find_control(arg, self.controls)
            if c is None:
                return f"There is no control {arg}. " + controls_text(*self.where, self.controls) + "\n" + NEXT_STEP
            x, y = c.el.center
            res = await self._drive(P.DriveAction(request_id="", action="press" if c.ax else "click",
                                                  display_id=t.display_id, x=x, y=y, ax_id=c.el.id if c.ax else None))
            done = f'Clicked {c.kind} "{c.label}".' if res.ok else f'Could not click "{c.label}" ({res.error}).'
        elif name in ("WRITE", "TYPE"):
            res = await self._drive(P.DriveAction(request_id="", action="type_text", text=arg))
            done = f'Typed "{arg[:60]}".' if res.ok else f"Could not type ({res.error})."
        else:  # KEY
            res = await self._drive(P.DriveAction(request_id="", action="key", combo=arg.strip().lower()))
            done = f"Pressed {arg}." if res.ok else f"Could not press {arg} ({res.error})."
        if self.killed:
            return "The user took over the mouse. Stop now."
        await asyncio.sleep(SETTLE_S)
        before = (self.where, [c.line() for c in self.controls])
        await self.read_controls()
        same = before == (self.where, [c.line() for c in self.controls]) and name != "OPEN"
        tail = NEXT_STEP if self.steps < MAX_ACT_STEPS else "No more steps: say in one sentence what is done and what is left."
        return f"{done} " + (UNCHANGED + " " if same else "") + controls_text(*self.where, self.controls) + "\n" + tail

    async def _drive(self, msg: P.DriveAction) -> P.DriveResult:
        """Arm drive mode once (the kill switch), then send one action and wait for it.
        Calls: Brain.send(DriveSessionMsg), ShellRequests.ask. Needs: the shell's DriveSession."""
        if not self.driving:
            self.driving = True
            await self.o.send(P.DriveSessionMsg(active=True, job_id=self.t.id))
        msg.request_id = "drv_" + uuid.uuid4().hex[:8]
        return await self.requests.ask(msg, timeout=LOOKUP_TIMEOUT_S)

    async def read_controls(self) -> None:
        """Read the front window's controls again (their ids become the ones the shell presses); screen text
        too when Accessibility names few. Calls: ShellRequests.ask, screen_elements, controls_from."""
        from .turn import OCR_ID_BASE

        res = await self.requests.ask(new_request("controls", display_id=self.t.display_id), timeout=5)
        words, ax = screen_elements(res, OCR_ID_BASE)
        if res.ok and sum(1 for e in ax if e.role in _ROLE_NAMES) < 6:
            more = await self.requests.ask(new_request("controls", display_id=self.t.display_id, with_text=True), timeout=5)
            if more.ok:
                res = more
                words, ax = screen_elements(res, OCR_ID_BASE)
        self.controls = controls_from(ax, words) if res.ok else []
        self.where = (res.app.name, res.window_title)

    async def stop_driving(self) -> None:
        """Turn drive mode off at the end of the reply. Calls: Brain.send(DriveSessionMsg)."""
        if self.driving:
            self.driving = False
            await self.o.send(P.DriveSessionMsg(active=False, job_id=self.t.id))

    @property
    def without_model(self) -> bool:
        """The reply needs neither the model's first step nor the screenshot: a plain calendar or reminders
        question, or a plain request to open an app (canned). Calls: nothing."""
        return self.planned is not None or bool(self.direct)

    def plan(self, transcript: str) -> Lookup | None:
        """What the words ask for: a plain calendar or reminders question is read now (it is ready about as
        soon as the reply needs it) and, when the words say to open the app too, opened now, while the prompt
        is read. Calls: intent, open_asked, asks_to_open, _read, open. Needs: nothing else."""
        self.planned = None if changes_something(transcript) else intent(transcript)
        self.planned_open = open_asked(transcript)
        if self.planned is not None and not self.planned_open and not _NOT_OPEN.search(transcript or ""):
            # Their calendar or reminders come up on screen too, so they see what the answer is about.
            self.planned_open = "Calendar" if self.planned.kind == "calendar" else "Reminders"
        self.open_ask = asks_to_open(transcript)
        self.direct = "" if self.planned is not None else direct_open(transcript)
        self.doing = self.planned is None and not self.direct and do_intent(transcript)
        if self.doing:
            # The controls of the window they are looking at, for the first step. The screen read at the start
            # of the turn is not pointed at any more: the reply is about to change it.
            t = self.t
            self.controls = controls_from(t.ax, t.screen_words)
            self.where = (t.begin.frontmost_app.name, t.begin.window_title)
            t.screen_changed = True
            t.screen_words, t.ax = [], []
            t.metrics["act"] = True
        if self.direct:  # "Open Safari.": open it now; the reply is just "Opening Safari."
            self.t.metrics["open_at_release"] = True
            self.open(self.direct)
        if self.planned is not None:
            self._read(self.planned)
            self.t.metrics["action_planned"] = self.planned.kind
            if self.planned_open:  # "open my calendar and tell me ...": open it now, while the prompt is read
                self.t.metrics["open_at_release"] = True
                self.open(self.planned_open)
        return self.planned

    def hint(self) -> str:
        """The note for the end of the prompt: the act loop's rules and controls when the words ask Clack to do
        something, OPEN_NOTE for other requests to open something, else "" (a calendar or reminders question
        needs none: its reply starts without the model). Calls: do_note."""
        if self.without_model:
            return ""
        if self.doing:
            return self.do_note()
        return OPEN_NOTE if self.open_ask else ""

    def canned(self) -> tuple[str, str, str] | None:
        """The start of the reply when the question plainly asks what is in the calendar or reminders, said by
        Clack itself the moment the words are in: (sentence to say, the reply's text with its tags, [LOOKUP]
        argument, "" when the reply only opens an app and ends there). The model then only answers from the data. Its own first step said the same sentence and
        tags at best, cost about 1.5 s, and in 2 of 32 replies declined ("I can't read your reminders right
        now") even with a note naming the tags (quick_action_eval). None for any other question.
        Calls: nothing. Needs: plan() first (it opened the app if asked to)."""
        lu = self.planned
        if lu is None and self.direct:  # just opening it: the whole reply, no model at all ("" = no [LOOKUP])
            name = self.direct
            if name.lower() in ("calendar", "ical", "reminders"):
                say = "Opening your calendar." if name.lower() != "reminders" else "Opening Reminders."
            else:
                say = f"Opening {name[0].upper() + name[1:] if name.islower() else name}."
            return say, f"{say} [OPEN:{self.direct}]", ""
        if lu is None:
            return None
        arg = "reminders" if lu.kind == "reminders" else f"calendar {lu.span or 'today'}"
        if self.planned_open:
            say = "Opening your calendar." if lu.kind == "calendar" else "Opening Reminders."
            return say, f"{say} [OPEN:{self.planned_open}] [LOOKUP:{arg}]", arg
        say = "Let me check your calendar." if lu.kind == "calendar" else "Let me check your reminders."
        return say, f"{say} [LOOKUP:{arg}]", arg

    def _read(self, lu: Lookup) -> asyncio.Task:
        """Start (or reuse) the shell read for a lookup. Calls: ShellRequests.ask."""
        task = self.reads.get(lu.key)
        if task is None:
            task = self.reads[lu.key] = asyncio.create_task(self.requests.ask(lu.request()))
        return task

    def open(self, target: str) -> None:
        """[OPEN:target]: open it now, without waiting; when it is in front the turn points on its screen.
        Calendar opens on the day (or week) the question is about. One app per turn: a second [OPEN]
        changes nothing. Calls: ShellRequests.ask, _opened."""
        target = target.strip()
        if not target or self.opening is not None:
            return
        kw: dict[str, Any] = {"target": target, "display_id": self.t.display_id}
        if re.fullmatch(r"(?:the |my |apple )?(?:calendar|ical)(?: app)?", target.lower()):
            lu = self.planned if self.planned is not None and self.planned.kind == "calendar" else None
            if lu is not None:
                kw.update(view=lu.view, day=lu.start.date().isoformat() if lu.start else "")
        self.t.mark("t_open_sent")
        self.t.metrics["actions"] = self.t.metrics.get("actions", 0) + 1
        # The screenshot is now out of date: nothing points at it any more (turn.py checks screen_changed).
        self.t.screen_changed = True
        self.t.screen_words, self.t.ax = [], []
        self.opened_app = target
        self.opening = asyncio.create_task(self._opened(target, new_request("open", **kw)))

    async def _opened(self, target: str, req: P.ActionRequest) -> None:
        """Wait for the shell to open it and keep the new screen's text and elements for pointing.
        Calls: ShellRequests.ask, screen_elements, anchors. Needs: nothing else."""
        res = await self.requests.ask(req, timeout=LOOKUP_TIMEOUT_S)
        self.t.mark("t_open_done")
        if not res.ok:
            log.info("open %r failed: %s", target, res.error)
            self.open_failed, self.open_error = target, res.error or ""
            return
        from .turn import OCR_ID_BASE

        self.t.screen_words, self.t.ax = screen_elements(res, OCR_ID_BASE)
        self._anchor()

    def _anchor(self) -> None:
        """Point anchors for the items read, on the opened app's screen. Calls: anchors."""
        if self.items and (self.t.screen_words or self.t.ax):
            self.t.anchors = anchors(self.items, self.t.screen_words + self.t.ax)
            self.t.metrics["anchors"] = len(self.t.anchors)

    def is_new(self, arg: str) -> bool:
        """False for a [LOOKUP] the reply already has the answer to: the 9B sometimes writes the tag again
        after the result, and reading it twice only repeats the reply. Calls: parse_lookup."""
        lu = parse_lookup(arg) or self.planned
        return (lu.key if lu else f"?{arg}") not in self.answered

    async def lookup(self, arg: str) -> str:
        """[LOOKUP:arg]: wait for the read (started at release if the question asked for it), then return the
        text for the model. An app still opening is not waited for: it is in front while the result is read
        and the first item written, and the cursor points at the items from then on.
        Calls: parse_lookup, _read, result_text, _anchor. Needs: nothing else."""
        now = datetime.now()
        lu = parse_lookup(arg, now) or self.planned
        self.answered.add(lu.key if lu else f"?{arg}")
        if lu is None:
            return (f"There is nothing to look up for \"{arg}\". Only the calendar and reminders can be read. "
                    "Tell them briefly.")
        self.t.metrics["prefetch_hit"] = lu.key in self.reads
        t0 = time.monotonic()
        res = await self._read(lu)
        self.t.metrics["lookup_wait_ms"] = round((time.monotonic() - t0) * 1000, 1)
        if res.ok:
            self.items = list(res.items[:MAX_ITEMS])
            self._anchor()
        return result_text(lu, res, now, self.opened_app)

    async def failure_line(self, wait_s: float = 0.6) -> str:
        """As the reply ends: a sentence to add if its [OPEN] could not open anything, else "". Waits a moment
        for an answer still on its way (an unknown app comes back at once; an app that is slow to start has
        not failed). Calls: nothing."""
        if self.opening is None:
            return ""
        if not self.opening.done():
            try:
                await asyncio.wait_for(asyncio.shield(self.opening), wait_s)
            except asyncio.TimeoutError:
                return ""
        if not self.open_failed:
            return ""
        name = self.open_failed[0].upper() + self.open_failed[1:] if self.open_failed.islower() else self.open_failed
        if self.open_error == "not_found":
            return f"I couldn't find an app called {name}."
        return f"I couldn't open {name}."

    def cancel(self) -> None:
        """The turn ended or was interrupted: drop reads nobody waits for. Calls: nothing."""
        for task in self.reads.values():
            if not task.done():
                task.cancel()
