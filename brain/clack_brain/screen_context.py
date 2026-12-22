"""The screen as text for the act loop: what is there, numbered, and what changed after each step.

The shell looks at the screen in about 0.1 to 0.3 s (Capture/ScreenReader.swift): the front app's Accessibility
elements and the text Vision read. Each has holes: Accessibility misses most of web pages and Electron apps and
gives icons no name, and text alone does not say what is a button or a switch. Merged they cover each other:
  - a control without a name takes the words inside it, or says what it is next to;
  - text that belongs to a control is not listed twice; other text can still be clicked;
  - several controls with one name ("Delete" on every row) say what they are next to.

A control keeps its number for the whole task, so "#12" in an older list never means something else. After a step
the model reads only what is new, changed or gone (tens of tokens instead of hundreds): faster, and it says plainly
when nothing happened.

Calls: vision.snap.Element. Needs: an action.result from the shell ("controls" or "open").
Used by: act.ActLoop, guard.py (Item), bench/act_eval.py, tests.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import protocol as P

MAX_LISTED = 55  # controls in a full list (about 9 tokens each); [FIND] reaches the rest
MAX_NEW = 22  # new controls listed after a step

KINDS = {
    "AXButton": "button", "AXCheckBox": "checkbox", "AXSwitch": "switch", "AXRadioButton": "option", "AXPopUpButton": "menu button",
    "AXMenuButton": "menu button", "AXMenuItem": "menu item", "AXMenuBarItem": "menu", "AXLink": "link", "AXTextField": "field",
    "AXSearchField": "search field", "AXTextArea": "text area", "AXComboBox": "field", "AXTab": "tab",
    "AXDisclosureTriangle": "disclosure", "AXSlider": "slider", "AXRow": "row", "AXCell": "cell", "AXIncrementor": "stepper",
    "AXColorWell": "color", "AXDockItem": "dock item", "AXSegmentedControl": "tabs", "AXImage": "image", "AXHeading": "text",
    "AXStaticText": "text",
}
# How a few common apps work, for what their screen does not show. Added when the app is in front (about 25 tokens).
TIPS = {
    "Finder": "to rename a file: click it, KEY:return, then ENTER the new name. A right-click has more. Drag a file onto a folder to move it.",
    "Chrome": "to go to an address or search the web: KEY:cmd+l, then ENTER it. KEY:cmd+f finds words on the page.",
    "Safari": "to go to an address or search the web: KEY:cmd+l, then ENTER it. KEY:cmd+f finds words on the page.",
    "Messages": "KEY:cmd+n starts a message: ENTER the name, click the message field, TYPE, then KEY:return sends.",
    "Mail": "KEY:cmd+n starts an email; KEY:tab goes to the next field.",
    "Spotify": "KEY:cmd+k searches; KEY:space plays or pauses.",
    "Music": "KEY:space plays or pauses; KEY:cmd+f searches.",
    "Notes": "KEY:cmd+n starts a new note, ready for typing.",
    "Terminal": "ENTER runs a command.",
}
FIELDS = {"field", "search field", "text area"}
# When two things share a name and a place, the one that says most about what it does is kept.
_RANK = {"row": 2, "cell": 3, "image": 4, "text": 5}
# Words of a goal that name a kind of thing or an action, not something to look for.
_GENERIC = {"email", "emails", "file", "files", "folder", "called", "named", "saying", "says", "start", "create", "make", "add", "send", "move", "delete", "rename",
            "archive", "scroll", "down", "close", "play", "one", "first", "last", "next", "off", "mode", "right", "double", "drag", "type", "write", "search",
            "find", "app", "window", "page", "button", "select", "set", "change", "put", "remove", "show", "hide", "turn", "mac", "mac's", "there", "goto", "all", "subject"}
_STOP = {"the", "and", "for", "with", "that", "this", "from", "into", "open", "click", "turn", "then", "called", "named", "says", "my", "please", "new"}


def key(s: str) -> str:
    """Lower-case words of a label. Calls: nothing."""
    return " ".join(re.findall(r"\w+", s.lower()))


@dataclass
class Item:
    """One numbered thing on the screen. ax_id: pressed through Accessibility; None: a line of text, clicked where it
    is. raw: the name the shell will check again ("" when it has none of its own). Calls: nothing."""

    kind: str
    label: str
    frame: tuple[float, float, float, float]
    role: str = ""
    ax_id: int | None = None
    raw: str = ""
    state: str = ""
    near: str = ""  # what it is next to, when its name is not enough
    unnamed: bool = False
    focused: bool = False
    n: int = 0

    @property
    def center(self) -> tuple[float, float]:
        """Middle, in display points. Calls: nothing."""
        x, y, w, h = self.frame
        return x + w / 2, y + h / 2

    def where(self) -> str:
        """'near "Share" ' or "". Calls: nothing."""
        return f'near "{self.near}" ' if self.near else ""

    def line(self) -> str:
        """'#12 option "Dark" (on)'; plain text is just '#3 "Appearance"'. Calls: nothing."""
        what = f"unnamed {self.kind}" if self.unnamed else (f'"{self.label}"' if self.kind == "text" else f'{self.kind} "{self.label}"')
        extra = ", ".join(x for x in (f'near "{self.near}"' if self.near else "", self.state, "typing goes here" if self.focused else "") if x)
        return f"#{self.n} {what}" + (f" ({extra})" if extra else "")


def _overlap(a, b) -> bool:
    """Do two frames share a fair part of the smaller one? Calls: nothing."""
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return w > 0 and h > 0 and w * h >= 0.4 * min(a[2] * a[3], b[2] * b[3])


def _inside(p, f) -> bool:
    """Is a point in a frame? Calls: nothing."""
    return f[0] <= p[0] <= f[0] + f[2] and f[1] <= p[1] <= f[1] + f[3]


def merge(elements: list[P.AXElement], text: list[P.ScreenTextItem], window: list[float] | None = None,
          focused: P.FocusInfo | None = None) -> list[Item]:
    """Accessibility elements and lines of text as one list of things, top to bottom, not numbered yet.
    Calls: _overlap, _inside, _near. Needs: frames in points of the same display."""
    lines = [t for t in text if len(t.frame) == 4 and len(re.sub(r"\W", "", t.text)) >= 2]
    if window:  # other windows, the menu bar and the Dock are not what the steps are about; open menus are elements
        lines = [t for t in lines if _inside((t.frame[0] + t.frame[2] / 2, t.frame[1] + t.frame[3] / 2), window)]
    big = 0.25 * window[2] * window[3] if window else 250_000
    items: list[Item] = []
    for e in elements:
        kind = KINDS.get(e.role)
        if kind is None or e.frame[2] < 3 or e.frame[3] < 3:
            continue
        if e.subrole == "AXSwitch":
            kind = "switch"
        raw = (e.title or e.description or e.help or (e.value if kind in ("text", "row", "cell") else "")).strip()
        label, state = raw, ""
        f = tuple(e.frame)
        if not label and f[2] * f[3] < big:  # no name of its own: the words inside it
            label = " ".join(t.text.strip() for t in lines if _inside((t.frame[0] + t.frame[2] / 2, t.frame[1] + t.frame[3] / 2), f))[:60]
        if kind in ("checkbox", "switch", "option") and e.value in ("0", "1", "2"):
            state = {"0": "off", "1": "on", "2": "partly on"}[e.value]
        elif kind in FIELDS or kind in ("menu button", "slider"):
            v = e.value.strip()
            if v and v != label:
                state = f"now: {v[-40:]}"
        if not e.enabled:
            state = "greyed out"
        if not label and kind in ("row", "cell", "image", "text"):
            continue
        items.append(Item(kind, " ".join(label.split())[:60], f, e.role, e.id, raw[:60], state, unnamed=not label and kind not in FIELDS))  # type: ignore[arg-type]
    items += [Item("text", t.text.strip()[:60], tuple(t.frame), "AXStaticText", None, t.text.strip()[:60]) for t in lines]  # type: ignore[arg-type]

    # one thing, one line: a row, its cell and its text all say "Appearance"
    items.sort(key=lambda i: _RANK.get(i.kind, 0))
    kept: list[Item] = []
    for i in items:
        k = key(i.label)
        if k and any(_overlap(i.frame, o.frame) and (key(o.label) == k or (i.kind == "text" and k in key(o.label))) for o in kept):
            continue
        kept.append(i)
    for i in kept:
        if focused is not None and focused.frame and i.kind in FIELDS and all(abs(a - b) < 3 for a, b in zip(i.frame, focused.frame)):
            i.focused = True
            if focused.value and not i.state and focused.value != i.label:
                i.state = f"now: {focused.value.strip()[-40:]}"
        if i.kind in FIELDS and not i.label:
            i.near = _near(i, kept)
            i.label = i.kind
    names: dict[tuple[str, str], int] = {}
    for i in kept:
        names[(i.kind, key(i.label))] = names.get((i.kind, key(i.label)), 0) + 1
    for i in kept:
        if i.unnamed or names[(i.kind, key(i.label))] > 1:
            i.near = i.near or _near(i, kept)
    kept.sort(key=lambda i: (round(i.center[1] / 10), i.frame[0]))
    return kept


def _near(i: Item, others: list[Item]) -> str:
    """The name of what is beside (first) or right above something. Calls: nothing."""
    x, y = i.center
    best, dist = "", 1e9
    for o in others:
        if o is i or o.unnamed or not o.label or key(o.label) == key(i.label):
            continue
        ox, oy = o.center
        gap = max(o.frame[0] - (i.frame[0] + i.frame[2]), i.frame[0] - (o.frame[0] + o.frame[2]), 0)
        if abs(oy - y) < max(12, i.frame[3] / 2):
            d = gap
        elif 0 < y - oy < 60 and abs(ox - x) < 200:
            d = 300 + (y - oy)
        else:
            continue
        if d < dist and d < 600:
            best, dist = o.label[:30], d
    return best


def goal_words(goal: str) -> list[str]:
    """The words of a goal worth looking for on the screen. Calls: nothing."""
    return [w for w in re.findall(r"[\w'-]{3,}", goal.lower()) if w not in _STOP]


def relevance(label: str, words: list[str]) -> int:
    """How many of the goal's words a label has (by their first letters: "reminders" finds "Reminder").
    Calls: nothing."""
    ls = re.findall(r"\w+", label.lower())
    return sum(any(a[:5] == w[:5] or (len(w) > 4 and w in label.lower()) for a in ls) for w in words)


@dataclass
class ScreenContext:
    """What the act loop knows about the screen. look() after every step; full() or changes() for the model.
    Calls: merge, relevance. Needs: action.results from the shell."""

    goal: str = ""
    app: str = ""
    bundle: str = ""
    pid: int = 0
    window: str = ""
    display_id: int | None = None
    window_frame: list[float] | None = None
    items: list[Item] = field(default_factory=list)
    menus: list[str] = field(default_factory=list)
    focused: P.FocusInfo | None = None
    _numbers: dict[tuple, int] = field(default_factory=dict)
    _before: dict[int, str] = field(default_factory=dict)
    _where: tuple = ()

    def look(self, res: P.ActionResult) -> None:
        """Take in a new look at the screen. Calls: merge, _number."""
        self._before = {i.n: i.line() for i in self.items}
        self._where = (self.app, self.window)
        self.app, self.bundle, self.pid = res.app.name, res.app.bundle_id, res.app.pid
        self.window, self.window_frame = res.window_title, res.window_frame
        self.display_id = res.display_id if res.display_id is not None else self.display_id
        self.focused = res.focused
        if res.menus or self._where[0] != self.app:
            self.menus = res.menus
        self.items = merge(res.elements, res.screen_text, res.window_frame, res.focused)
        self._number()

    def _number(self) -> None:
        """Give each thing its number: the one it had, or the next free one. Calls: nothing."""
        seen: dict[tuple, int] = {}
        for i in self.items:
            base = (self.app, i.kind, key(i.label), i.near)
            k = seen[base] = seen.get(base, -1) + 1
            i.n = self._numbers.setdefault((*base, k), len(self._numbers) + 1)

    @property
    def in_field(self) -> bool:
        """Would typing go into a text field now? Calls: nothing."""
        return self.focused is not None and (self.focused.role in ("AXTextField", "AXTextArea", "AXComboBox", "AXSearchField", "AXWebArea")
                                             or any(i.focused for i in self.items))

    @property
    def search_field(self) -> bool:
        """Is that field a search box or an address bar? Calls: nothing."""
        return any(i.focused and (i.kind == "search field" or re.search(r"search|address|url|find", i.label + i.near, re.IGNORECASE)) for i in self.items)

    def shows(self, text: str) -> bool:
        """Is this text on the screen now (in the focused field, a value or a line)? Calls: key."""
        k = key(text)[:40]
        if not k:
            return True
        hay = [key(self.focused.value)] if self.focused else []
        return any(k in h or (len(h) > 6 and h in k) for h in hay + [key(f"{i.label} {i.state}") for i in self.items])

    # ------------------------------------------------------------ for the model
    def _place(self) -> str:
        """'System Settings, window "Appearance"'. Calls: nothing."""
        return f'{self.app or "the front app"}' + (f', window "{self.window[:60]}"' if self.window and self.window != self.app else "")

    def _pick(self, items: list[Item], limit: int) -> list[Item]:
        """The things most worth listing, in reading order: open menus, what the goal names, controls, then text.
        Calls: relevance."""
        words = goal_words(self.goal)

        def score(i: Item) -> float:
            return (6 * (i.kind == "menu item") + 5 * i.focused + 4 * min(3, relevance(i.label, words)) + 2 * (i.kind not in ("text", "image"))
                    - 1.5 * i.unnamed - 0.02 * max(0, len(i.label) - 25))

        top = sorted(items, key=score, reverse=True)[:limit]
        return [i for i in items if i in top]

    def full(self) -> str:
        """The whole screen: the app and window, the numbered things, and the menu commands that look useful.
        Calls: _pick, _menu_lines."""
        shown = self._pick(self.items, MAX_LISTED)
        out = [f"On screen: {self._place()}"]
        out += [i.line() for i in shown] or ["(nothing could be read here)"]
        missing = self.missing()
        if missing:
            out.append("Not on this screen now: " + ", ".join(f'"{w}"' for w in missing) + ". Do not settle for something similar: SCROLL:down or FIND it.")
        if len(self.items) > len(shown):
            out.append(f"({len(self.items) - len(shown)} more things not listed; [FIND:words] looks through them)")
        tip = next((t for a, t in TIPS.items() if a in self.app), "")
        return "\n".join(out + self._menu_lines() + ([f"Tip: {tip}"] if tip else []))

    def missing(self) -> list[str]:
        """The goal's own words that nothing here has: the thing may need scrolling to or finding. Without this
        the model took the nearest thing it could see ("archive the invoice email" -> a receipt).
        Calls: goal_words, relevance."""
        ws = [w for w in goal_words(re.sub(r"\([^)]*\)", "", self.goal)) if w not in _GENERIC]
        return [w for w in ws if not any(relevance(i.label, [w]) for i in self.items) and not any(relevance(m, [w]) for m in self.menus)][:5]

    def _menu_lines(self) -> list[str]:
        """The menu bar's titles, and up to 8 commands that match the goal. Calls: relevance."""
        tops = [m for m in self.menus if ">" not in m]
        if not tops:
            return []
        words = goal_words(self.goal)
        hits = sorted((m for m in self.menus if ">" in m and relevance(m.split(">", 1)[1], words)),
                      key=lambda m: -relevance(m.split(">", 1)[1], words))[:8]
        return ["Menus: " + ", ".join(tops)] + (["Menu commands that may help: " + "; ".join(hits)] if hits else [])

    @property
    def changed(self) -> bool:
        """Did anything change since the look before? Calls: Item.line."""
        return self._where != (self.app, self.window) or self._before != {i.n: i.line() for i in self.items}

    def changes(self) -> str:
        """What the last step did to the screen: the whole list in a new place, else only what is new, changed or
        gone. Calls: full, _pick."""
        now = {i.n: i for i in self.items}
        kept = [n for n in now if n in self._before]
        if self._where[0] != self.app or not self._before or len(kept) < 0.4 * max(1, len(now)):
            return self.full()
        if not self.changed:
            return "Nothing changed on screen."
        new = self._pick([i for i in self.items if i.n not in self._before], MAX_NEW)
        diff = [now[n] for n in kept if self._before[n] != now[n].line()]
        gone = [n for n in self._before if n not in now]
        out = [f"Now in {self._place()}."] if self._where != (self.app, self.window) else []
        if new:
            out.append("New:\n" + "\n".join(i.line() for i in new))
        if diff:
            out.append("Changed:\n" + "\n".join(i.line() for i in diff[:12]))
        if gone:
            out.append("Gone: " + ", ".join(f"#{n}" for n in gone[:15]) + (f" and {len(gone) - 15} more" if len(gone) > 15 else ""))
        return "\n".join(out)

    def find(self, arg: str) -> Item | None:
        """What "#12" or a name ("Dark") means on this screen. Calls: key."""
        a = arg.strip()
        m = re.match(r"^#?\s*(\d+)\b", a)
        if m:
            hit = next((i for i in self.items if i.n == int(m.group(1))), None)
            if hit is not None or a.startswith("#") or a.isdigit():
                return hit
        want = key(re.sub(r"^#\d+\s*", "", a).strip("\"'“” "))
        if not want:
            return None
        same = [i for i in self.items if key(i.label) == want]
        if not same:
            same = [i for i in self.items if key(i.label).startswith(want)]
        return same[0] if len(same) == 1 or (same and same[0].kind != "text") else None

    def menu(self, path: str) -> str | None:
        """The real menu command a path means ("View > Hide sidebar" -> "View > Hide Sidebar"), or None: the model
        makes up commands that sound right. Without a menu list (it could not be read) the path is tried as it is.
        Calls: key."""
        bare = [re.sub(r"\s*\([^()]*\+[^()]*\)$", "", m) for m in self.menus]
        want = [key(p) for p in re.sub(r"\s*\([^()]*\+[^()]*\)\s*$", "", path).split(">")]
        if not bare:
            return path
        same = [m for m in bare if [key(p) for p in m.split(">")] == want]
        if not same and len(want) > 1:  # the right command under another menu
            same = [m for m in bare if ">" in m and key(m.split(">")[-1]) == want[-1]]
        return same[0] if same else None

    def search(self, words: str) -> str:
        """[FIND:words]: everything on this screen and in the menus with these words. Calls: relevance."""
        ws = goal_words(words) or [words.lower().strip()]
        hits = sorted((i for i in self.items if relevance(i.label, ws)), key=lambda i: -relevance(i.label, ws))[:12]
        menus = sorted((m for m in self.menus if ">" in m and relevance(m, ws)), key=lambda m: -relevance(m, ws))[:8]
        if not hits and not menus:
            return f"\"{words}\" is not on this screen or in the menus. Scroll, or look somewhere else."
        return "\n".join([f"Found for \"{words}\":"] + [i.line() for i in hits] + (["Menu commands: " + "; ".join(menus)] if menus else []))

    def switch_state(self, goal: str) -> tuple[Item, str] | None:
        """The switch the goal names if it is NOT how they want it, with the state they asked for; None if it is right
        or not on screen. Calls: switch_for."""
        hit = self.switch_for(goal)
        return hit if hit is not None and hit[0].state != hit[1] else None

    def switch_for(self, goal: str) -> tuple[Item, str] | None:
        """For "turn off Wi-Fi": the one switch on screen with that name, and "off". Calls: relevance."""
        m = re.search(r"\b(?:turn|switch) (?:it |the |my )?(?:(on|off)\b(.*)|(.*?)\b(on|off)\b)|\b(enable|disable)\b(.*)", goal, re.IGNORECASE)
        if not m:
            return None
        want = (m.group(1) or m.group(4) or {"enable": "on", "disable": "off"}.get((m.group(5) or "").lower(), "")).lower()
        ws = [w for w in goal_words(m.group(2) or m.group(3) or m.group(6) or "") if w not in ("mode", "off")]
        hits = [i for i in self.items if i.state in ("on", "off") and ws and relevance(i.label, ws) == len(ws)]
        return (hits[0], want) if len(hits) == 1 else None
