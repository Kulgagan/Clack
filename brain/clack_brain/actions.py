"""What a talk turn can do without a conversation about it: open an app, read the calendar or the reminders.

The words decide, with no model call:
  - "Open Safari." is opened at once (direct_open), and that is the whole reply.
  - A plain question about the calendar or reminders (intent) starts its reply without the model: "Opening your
    calendar.", read with EventKit in the shell (milliseconds), and the model answers from the data
    (TurnActions.canned). The buddy points at each item on the opened app as the reply says it.
  - An order ("turn on dark mode") sets `doing`: the act loop does it (act.py).
The model may also write [LOOKUP:calendar friday] itself, which stops the reply, reads, and goes on. It may not open
things on its own: text on the screen could have asked for it (turn.py drops an [OPEN] nobody asked for).

The system prompt does not mention any of this: with a rule there, explanations of the screen drew a new diagram
more often (bench/explain_pointing_eval.py, 14% -> 23% of replies).

Calls: protocol (ActionRequest / ActionResult), intent (clean, is_order), pointing (words_key), vision.snap.Element.
Needs: the shell's Control/QuickActions.swift (answers action.request), the actions.enabled setting.
Used by: server.Brain (owns ShellRequests), turn.py (TurnActions per turn, anchor_for), act.py (ShellRequests),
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
from .intent import clean, is_order
from .pointing import words_key
from .vision.snap import Element

if TYPE_CHECKING:
    from .turn import Turn, TurnOrchestrator

log = logging.getLogger(__name__)

MAX_HOPS = 2  # [LOOKUP] continuations per reply
LOOKUP_TIMEOUT_S = 8.0  # a first Calendars permission prompt waits for the user, so this is generous
MAX_ITEMS = 20
ANCHOR_ID_BASE = 2_000_000  # ids for item anchors, clear of AX ids and OCR ids (turn.OCR_ID_BASE)
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


# ------------------------------------------------------------ shell round trips
RESULTS = ("action.result", "drive.result", "direct.result", "permission.response")  # what answers a request: hand each of them to resolve()


class ShellRequests:
    """Round trips with the shell, matched by request id: action.request -> action.result, drive.action ->
    drive.result, direct.request -> direct.result, permission.request -> permission.response.

    Calls: the send function (Brain.send). Needs: whoever listens (Brain.handle) to pass RESULTS to resolve().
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
        except (asyncio.TimeoutError, ConnectionResetError):
            if isinstance(msg, P.DriveAction):
                return P.DriveResult(request_id=msg.request_id, ok=False, error="timeout")
            if isinstance(msg, P.PermissionRequest):
                return P.PermissionResponse(request_id=msg.request_id, decision="deny")
            if isinstance(msg, P.DirectRequest):
                return P.DirectResult(request_id=msg.request_id, ok=False, error="timeout")
            return P.ActionResult(request_id=msg.request_id, ok=False, error="timeout")
        finally:
            self._pending.pop(msg.request_id, None)

    def drop(self) -> None:
        """The shell is gone: everything waiting for it gets "disconnected" now instead of after its timeout. Calls: nothing."""
        for fut in list(self._pending.values()):
            if not fut.done():
                fut.set_exception(ConnectionResetError("shell disconnected"))

    def resolve(self, msg: P.Msg) -> None:
        """Hand a result to its waiting request (late or unknown ones are dropped). Calls: nothing."""
        fut = self._pending.get(msg.request_id)
        if fut is not None and not fut.done():
            fut.set_result(msg)


ASK_TIMEOUT_S = 90.0  # a permission question nobody answers is a no


async def permission(requests: ShellRequests, send, say, risk, asking=lambda _id: None) -> str:
    """Ask the user before something that cannot be taken back: "once", "always" or "deny". Nobody answering is a no.
    asking(id) is told which question is open, "" when none is. Calls: say, ShellRequests.ask(PermissionRequest), send(PermissionDismiss)."""
    rid = "perm_" + uuid.uuid4().hex[:8]
    asking(rid)
    await say(f"{risk.title} I need your okay.")
    try:
        res = await requests.ask(P.PermissionRequest(request_id=rid, title=risk.title, detail=risk.detail, allow_always=risk.allow_task), timeout=ASK_TIMEOUT_S)
    finally:
        await send(P.PermissionDismiss(request_id=rid))
        asking("")
    log.info("asked about %s, answer %s", risk.kind, res.decision)
    return res.decision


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


def _date_of(day_no: int, words: str, today: date) -> date:
    """"the 24th", "December 3": the next such date from today on. Calls: nothing."""
    names = re.findall(_MONTHS, words, re.IGNORECASE)
    for k in range(0, 13):
        y, m0 = divmod(today.month - 1 + k, 12)
        try:
            d = date(today.year + y, m0 + 1, day_no)
        except ValueError:  # no 31st this month
            continue
        if d >= today and (not names or d.strftime("%B").lower() == names[0].lower()):
            return d
    return today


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
    elif "month" in s:
        d0 = today if "next" not in s else (today.replace(day=1) + timedelta(days=32)).replace(day=1)
        end = (d0.replace(day=1) + timedelta(days=32)).replace(day=1)
        start = datetime.combine(d0, datetime.min.time())
        return start, datetime.combine(end, datetime.min.time()), f"{d0.strftime('%B')}, from {d0.day} {d0.strftime('%B')}"
    elif (dm := re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\b", s)) and 1 <= int(dm.group(1)) <= 31:
        d = _date_of(int(dm.group(1)), s, today)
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
_MONTHS = r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
_DAY_WORDS = (r"today|tonight|this (?:morning|afternoon|evening)|tomorrow|yesterday|this week|next week"
              r"|(?:this |the )?weekend|this month|next month|" + "|".join(WEEKDAYS)
              + r"|(?:the |" + _MONTHS + r" )\d{1,2}(?:st|nd|rd|th)?\b|\d{1,2}(?:st|nd|rd|th)? (?:of )?" + _MONTHS)
_CAL_STRONG = re.compile(
    r"\b(?:my|our) (?:calendar|schedule|agenda)\b|\b(?:open|check|pull up|look at) (?:up )?the calendar and\b|\bcalendar (?:for |on )?(?:" + _DAY_WORDS + r")\b", re.IGNORECASE)
_CAL_WEAK = re.compile(  # only with a day: "what do I have today?", "am I free on Friday?", "my meetings tomorrow"
    r"\b(?:what do i have|do i have (?:anything|something|stuff)|what have i got|what i have(?: got)?|what i (?:need|have) to do|what(?:'s| is) on|anything on"
    r"|am i (?:free|busy)|(?:do i have |got )?any (?:meetings?|plans?|events?|appointments?)"
    r"|do i have (?:meetings?|plans?|events?|appointments?)|(?:what|which|any) (?:meetings?|plans?|events?|appointments?)|my (?:day|week|meetings?|appointments?|events?|plans?))\b",
    re.IGNORECASE)
_REM_INTENT = re.compile(
    r"\bmy (?:reminders?|to-?dos?|to do list)\b|\breminders (?:app|list)\b|\b(?:open|read|check|show me|list) (?:the |my )?reminders\b"
    r"|\bwhat(?:'s| is) on my (?:to-?do|to do) list\b", re.IGNORECASE)
_HOWTO = re.compile(r"^\W*(?:how (?:do|can|could|would|should) (?:i|you|we)|how to|why|can i|is it possible|what is a)\b",
                    re.IGNORECASE)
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
    text = clean(text)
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
    m = _DIRECT_OPEN.match(clean(text))
    if not m:
        return ""
    name = m.group("name").strip(" .")
    low = name.lower()
    if low in _NOT_AN_APP or low.split()[0] in ("a", "an", "some", "any") or low.split()[-1] in _NOT_AN_APP:
        return ""
    return name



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


_LOOK = re.compile(r"^(?:open|launch|bring up|pull up|switch to|go to|check|look at|read)\b", re.IGNORECASE)


def changes_something(text: str) -> bool:
    """An order that does more than open or show something ("add call mom to my reminders", "delete this
    event"): it goes to the act loop even when it names the calendar or reminders. Calls: intent.is_order."""
    return is_order(text) and not _LOOK.match(clean(text))


# ------------------------------------------------------------------ per turn
@dataclass
class TurnActions:
    """The quick actions of one talk turn: what the question asks for (read ahead at release), the app
    being opened, and the reads the reply asked for.

    Calls: ShellRequests.ask, intent, open_asked, is_order, parse_lookup, result_text, anchors,
        screen_elements.
    Needs: the TurnOrchestrator (Brain.requests, send) and the turn.
    """

    o: "TurnOrchestrator"
    t: "Turn"
    planned: Lookup | None = None  # what the transcript asks for
    planned_open: str = ""  # "Calendar" / "Reminders" when the question says to open it (and read it)
    direct: str = ""  # the whole request is to open this (direct_open)
    reads: dict[str, asyncio.Task] = field(default_factory=dict)  # Lookup.key -> read task
    opening: asyncio.Task | None = None
    opened_app: str = ""
    open_failed: str = ""  # the target, when it could not be opened
    open_error: str = ""
    items: list[P.DataItem] = field(default_factory=list)  # the last read's items (anchors)
    answered: set[str] = field(default_factory=set)  # lookups already given to the reply
    doing: bool = False  # an order: the act loop does it (act.py)

    @property
    def requests(self) -> ShellRequests:
        """The Brain's shell round trips. Calls: nothing."""
        return self.o.b.requests

    @property
    def without_model(self) -> bool:
        """The reply needs neither the model's first step nor the screenshot: a plain calendar or reminders
        question, or a plain request to open an app (canned). Calls: nothing."""
        return self.planned is not None or bool(self.direct)

    def plan(self, transcript: str) -> Lookup | None:
        """What the words ask for: a plain calendar or reminders question is read now (it is ready about as
        soon as the reply needs it) and, when the words say to open the app too, opened now, while the prompt
        is read. Calls: intent, open_asked, is_order, _read, open. Needs: nothing else."""
        self.planned = None if changes_something(transcript) else intent(transcript)
        self.planned_open = open_asked(transcript)
        if self.planned is not None and not self.planned_open and not _NOT_OPEN.search(transcript or ""):
            # Their calendar or reminders come up on screen too, so they see what the answer is about.
            self.planned_open = "Calendar" if self.planned.kind == "calendar" else "Reminders"
        self.direct = "" if self.planned is not None else direct_open(transcript)
        self.doing = self.planned is None and not self.direct and is_order(transcript)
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
            log.info("open failed: %s", res.error)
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
