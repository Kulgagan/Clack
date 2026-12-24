"""The screen as text for the act loop: what is there, numbered, and what changed after each step.

The shell looks at the screen in about 0.1 to 0.3 s (Capture/ScreenReader.swift): the front app's Accessibility
elements and the text Vision read. Each has holes: Accessibility misses most of web pages and Electron apps and
gives icons no name, and text alone does not say what is a button or a switch. Merged they cover each other:
  - a control without a name takes the words inside it, or says what it is next to;
  - text that belongs to a control is not listed twice; other text can still be clicked;
  - several controls with one name ("Delete" on every row) say what they are next to.

The list keeps the window's structure: grouped by area (what is open on top, the main content, sidebar, toolbar), one line per row
with the controls that belong to it ("Priya Shah, "Re: apartment lease", 13:49: #40 Archive, #41 Delete"). Sorted by height
alone, sidebar and content came interleaved, and ten "Archive" buttons did not say whose they were. On a busy page
whole rows are chosen by the goal's words, within a budget (BUDGET). What is behind a dialog is not offered.

A control keeps its number for the whole task, so "#12" in an older list never means something else. After a step
the model reads only what is new, changed or gone (tens of tokens instead of hundreds): faster, and it says plainly
when nothing happened.

Calls: vision.snap.Element. Needs: an action.result from the shell ("controls" or "open").
Used by: act.ActLoop, guard.py (Item), bench/act_eval.py, tests.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import intent, when
from . import protocol as P

BUDGET = 440  # tokens of a full list, by tokens(); [FIND] reaches the rest
BUDGET_NEW = 260  # of what is new after a step
MAIN_SHARE = 0.75  # of the budget, for rows of the main content the goal does not name: the search field and the sidebar are worth knowing about too
AREAS = {"menu": "Open menu", "dialog": "In front, to be answered first", "popover": "Open on top", "main": "Main", "": "", "sidebar": "Sidebar", "toolbar": "Toolbar", "footer": "Footer"}

KINDS = {
    "AXButton": "button", "AXCheckBox": "checkbox", "AXSwitch": "switch", "AXRadioButton": "option", "AXPopUpButton": "menu button",
    "AXMenuButton": "menu button", "AXMenuItem": "menu item", "AXMenuBarItem": "menu", "AXLink": "link", "AXTextField": "field",
    "AXSearchField": "search field", "AXTextArea": "text area", "AXComboBox": "field", "AXTab": "tab",
    "AXDisclosureTriangle": "disclosure", "AXSlider": "slider", "AXRow": "row", "AXCell": "cell", "AXIncrementor": "stepper",
    "AXColorWell": "color", "AXDockItem": "dock item", "AXSegmentedControl": "tabs", "AXImage": "image", "AXHeading": "text",
    "AXStaticText": "text",
}
# A key of an on-screen keyboard or keypad: one character or a key's name, maybe with a state ("e present", "add a").
_KEY = re.compile(r"^(?:add )?([\w+\-−×÷*/=.,%]|enter|return|space|backspace|delete|del|clear|ac|c|⌫|⏎|equals|plus|minus|times|divide(?:d by)?|multiply|add|subtract)"
                  r"((?:,? (?:absent|present|correct|used|unused|selected|disabled)[\w ]*)?)$", re.IGNORECASE)
_KEY_NAMES = {"⌫": "backspace", "⏎": "enter", "return": "enter", "del": "delete", "equals": "=", "plus": "+", "add": "+", "minus": "-", "subtract": "-", "−": "-",
              "times": "*", "multiply": "*", "×": "*", "÷": "/", "divide": "/", "divided by": "/", "ac": "clear"}
_BAR = {"back"}
FIELDS = {"field", "search field", "text area"}
# When two things share a name and a place, the one that says most about what it does is kept.
_RANK = {"row": 2, "cell": 3, "image": 4, "text": 5}
# Words of a goal that name a kind of thing or an action, not something to look for.
_GENERIC = {"email", "emails", "file", "files", "folder", "called", "named", "saying", "says", "start", "create", "make", "add", "send", "move", "delete", "rename",
            "archive", "scroll", "down", "close", "play", "one", "first", "last", "next", "off", "mode", "right", "double", "drag", "type", "write", "search",
            "find", "app", "window", "page", "button", "select", "set", "change", "put", "remove", "show", "hide", "turn", "mac", "mac's", "there", "goto", "all", "subject", "but", "don't", "not", "buy", "cheapest", "this", "game", "win", "try", "against", "computer", "fill", "finish", "sort", "until", "sure", "want", "you", "are", "was", "how", "it's", "then", "just", "please", "about",
            "those", "these", "them", "everything", "anything", "both", "each", "which", "who", "what", "where", "when", "why", "does", "did", "has", "have", "had", "can", "could", "would", "should", "instead", "again", "now", "too", "only", "some", "any", "very", "ones", "least", "much", "many", "yet", "didn't", "doesn't", "won't", "rid", "mean", "look", "take", "get", "give", "let"}
_STOP = {"the", "and", "for", "with", "that", "this", "from", "into", "open", "click", "turn", "then", "called", "named", "says", "my", "please", "new"}


# What sort of thing it is, not which one: a mail list does not say "message" anywhere.
_SORTS = set("""result results video videos picture photo image item items post article song track message messages conversation thread mail link website site document entry row line thing things note notes event reminder
             evening morning afternoon noon night today tonight tomorrow weekend early late class room seat table ticket place spot copy version""".split())


def key(s: str) -> str:
    """Lower-case words of a label. Calls: nothing."""
    return " ".join(re.findall(r"\w+", s.lower()))


def tokens(s: str) -> float:
    """About how many tokens a line is to Qwen: each digit is one, a word one and a bit, a mark nearly one (within 10% on
    bench/screen_eval.py's screens). Calls: nothing."""
    return sum(c.isdigit() for c in s) + 1.15 * len(re.findall(r"[^\W\d_]+", s)) + 0.7 * len(re.findall(r"[^\w\s]", s)) + 1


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
    was: str = ""  # what it said before, when only its value changed
    area: str = ""  # the part of the window it is in (protocol.ScreenArea.kind)
    row: int = 0  # the row, card or list entry it belongs to
    by_row: bool = False  # it has no name but the row's
    bar: bool = False  # the browser's own (address bar, tabs, bookmarks), not the page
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
        if self.bar and self.kind in FIELDS:
            what = f'{self.kind} "{self.label}" [leaves this page]'
        extra = ", ".join(x for x in (f'near "{self.near}"' if self.near else "", f'was "{self.was}"' if self.was else "", self.state, "typing goes here" if self.focused else "") if x)
        return f"#{self.n} {what}" + (f" ({extra})" if extra else "")


def _overlap(a, b) -> bool:
    """Do two frames share a fair part of the smaller one? Calls: nothing."""
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return w > 0 and h > 0 and w * h >= 0.4 * min(a[2] * a[3], b[2] * b[3])


def _inside(p, f) -> bool:
    """Is a point in a frame? Calls: nothing."""
    return f[0] <= p[0] <= f[0] + f[2] and f[1] <= p[1] <= f[1] + f[3]


class _Bands:
    """Things by height, so that a neighbour is looked for among the few on the same lines instead of among all of them:
    a page with 900 things took 0.8 s to compare everything with everything, at every look. Calls: nothing."""

    STEP = 40.0

    def __init__(self, items=(), frame=lambda i: i.frame) -> None:
        self.frame, self.rows, self.n = frame, {}, 0
        for i in items:
            self.add(i)

    def add(self, i) -> None:
        """Put a thing on every band it reaches into. Calls: nothing."""
        f = self.frame(i)
        for b in range(int(f[1] // self.STEP), int((f[1] + f[3]) // self.STEP) + 1):
            self.rows.setdefault(b, []).append((self.n, i))
        self.n += 1

    def between(self, y1: float, y2: float) -> list:
        """What reaches into the lines from y1 to y2, each once, in the order added (of two equally near things the first
        one counts). Calls: nothing."""
        found = {n: i for b in range(int(y1 // self.STEP), int(y2 // self.STEP) + 1) for n, i in self.rows.get(b, ())}
        return [found[n] for n in sorted(found)]


def merge(elements: list[P.AXElement], text: list[P.ScreenTextItem], window: list[float] | None = None,
          focused: P.FocusInfo | None = None, areas: list[P.ScreenArea] = ()) -> list[Item]:  # type: ignore[assignment]
    """Accessibility elements and lines of text as one list of things, by area and then top to bottom, not numbered yet.
    With a dialog in front, only what is in it (and open menus). Calls: _overlap, _inside, _near, _rows. Needs: frames in points of the same display."""
    front = [a for a in areas if a.kind == "dialog"]
    if front:  # what is behind it cannot be used, and its text is not what the user is asked about
        ok = {n + 1 for n, a in enumerate(areas) if a.kind in ("dialog", "menu", "popover")}
        elements = [e for e in elements if e.area in ok]
        text = [t for t in text if len(t.frame) == 4 and any(_inside((t.frame[0] + t.frame[2] / 2, t.frame[1] + t.frame[3] / 2), a.frame) for a in areas if a.kind in ("dialog", "menu", "popover"))]
    lines = [t for t in text if len(t.frame) == 4 and len(re.sub(r"\W", "", t.text)) >= 2]
    if window:  # other windows, the menu bar and the Dock are not what the steps are about; open menus are elements
        lines = [t for t in lines if _inside((t.frame[0] + t.frame[2] / 2, t.frame[1] + t.frame[3] / 2), window)]
    big = 0.25 * window[2] * window[3] if window else 250_000
    at = _Bands(lines, lambda t: t.frame)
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
            label = " ".join(t.text.strip() for t in at.between(f[1], f[1] + f[3]) if _inside((t.frame[0] + t.frame[2] / 2, t.frame[1] + t.frame[3] / 2), f))[:60]
        if kind in ("checkbox", "switch", "option") and e.value in ("0", "1", "2"):
            state = {"0": "off", "1": "on", "2": "partly on"}[e.value]
        elif kind in FIELDS or kind in ("menu button", "slider"):
            v = e.value.strip()
            if v and v != label:
                state = _now(v)
        if not e.enabled:
            state = "greyed out"
        label = label or e.hint.strip()
        if not label and kind in ("row", "cell", "image", "text"):
            continue
        items.append(Item(kind, " ".join(label.split())[:60], f, e.role, e.id, raw[:60], state, unnamed=not label and kind not in FIELDS,  # type: ignore[arg-type]
                          area=areas[e.area - 1].kind if 0 < e.area <= len(areas) else "", row=e.row))
    items += [Item("text", t.text.strip()[:60], tuple(t.frame), "AXStaticText", None, t.text.strip()[:60], area=_area_at(t.frame, areas)) for t in lines]  # type: ignore[arg-type]

    # one thing, one line: a row, its cell and its text all say "Appearance"
    items.sort(key=lambda i: _RANK.get(i.kind, 0))
    kept: list[Item] = []
    bands = _Bands()
    for i in items:
        k = key(i.label)
        if k and any(_overlap(i.frame, o.frame) and (key(o.label) == k or (i.kind == "text" and k in key(o.label))) for o in bands.between(i.frame[1], i.frame[1] + i.frame[3])):
            continue
        kept.append(i)
        bands.add(i)
    _rows(kept, bands)
    for i in kept:
        if focused is not None and focused.frame and i.kind in FIELDS and all(abs(a - b) < 3 for a, b in zip(i.frame, focused.frame)):
            i.focused = True
            if focused.value and not i.state and focused.value != i.label:
                i.state = _now(focused.value.strip())
        if i.kind in FIELDS and not i.label:
            i.near = _near(i, _around(bands, i))
            i.label = i.kind
    names: dict[tuple[str, str], int] = {}
    for i in kept:
        names[(i.kind, key(i.label))] = names.get((i.kind, key(i.label)), 0) + 1
    repeated = {k for (_, k), n in names.items() if n > 1}
    said = _row_names(kept)
    for i in kept:
        if i.unnamed and i.kind in ("checkbox", "switch", "option", "slider", "stepper", "field", "menu button") and said.get(i.row) and sum(o.row == i.row and o.unnamed and o.kind == i.kind for o in _around(bands, i)) == 1:
            i.label, i.unnamed, i.by_row = said[i.row], False, True  # "Allow when mirroring" and its switch are two things to Accessibility
        elif i.unnamed and not i.row and i.kind in ("checkbox", "switch", "option", "slider", "stepper", "menu button") and _beside(i, _around(bands, i)):
            i.label, i.unnamed, i.by_row = _beside(i, _around(bands, i)), False, True
        elif i.unnamed or names[(i.kind, key(i.label))] > 1:
            i.near = said.get(i.row, "") if said.get(i.row, i.label) != i.label else ""
            i.near = i.near or _near(i, _around(bands, i), repeated)
    values = [i for i in kept if i.kind in ("text", "cell") and not i.row and _VALUE.match(i.label)]
    if len(values) > 1:  # several prices or counts: a list read line by line gives all the names, then all the prices
        for i in values:
            i.near = _owner(i, [o for o in _around(bands, i, 260) if o.label and not o.unnamed and re.search(r"[^\W\d]{2}", o.label) and not _VALUE.match(o.label)]) or i.near
    top: dict[int, float] = {}
    for i in kept:  # a row stays together, where its first thing is
        if i.row:
            top[i.row] = min(top.get(i.row, 1e9), i.center[1])
    order = list(AREAS)
    kept.sort(key=lambda i: (order.index(i.area), round(top.get(i.row, i.center[1]) / 10), i.row, round(i.center[1] / 10), i.frame[0]))
    return kept


def _beside(i: Item, others: list[Item]) -> str:
    """The label of a control on its own line: the nearest text to its left ("Allow notifications ......... [switch]"), or right after a
    small box ("[ ] Remember me"). "" when another control is nearer to that text. Calls: nothing."""
    line = [o for o in others if o is not i and abs(o.center[1] - i.center[1]) < 12]
    texts = [o for o in line if o.kind == "text" and re.search(r"[^\W\d]{2}", o.label)]
    if i.kind in ("checkbox", "option"):
        after = [o for o in texts if 0 <= o.frame[0] - (i.frame[0] + i.frame[2]) < 24]
        if after:
            return after[0].label
    left = [o for o in texts if o.frame[0] + o.frame[2] <= i.frame[0] + 4]
    if not left:
        return ""
    best = max(left, key=lambda o: o.frame[0] + o.frame[2])
    between = any(o.kind not in ("text", "image") and best.frame[0] < o.frame[0] < i.frame[0] for o in line)
    return "" if between else best.label


def _area_at(frame, areas) -> str:
    """The smallest area a line of text is in, "" for none. Calls: _inside."""
    c = (frame[0] + frame[2] / 2, frame[1] + frame[3] / 2)
    hits = [a for a in areas if _inside(c, a.frame)]
    return min(hits, key=lambda a: a.frame[2] * a.frame[3]).kind if hits else ""


def _rows(items: list[Item], bands: "_Bands") -> None:
    """Text read off the screen joins the row it lies in, and a page that does not say what its rows are gets them by
    their looks: at least two lines with the same buttons, each once. Side by side cards (the same button several times on a line) are not rows.
    Calls: _Bands.between."""
    known: dict[int, list[Item]] = {}
    for i in items:
        if i.row:
            known.setdefault(i.row, []).append(i)
    for r, own in known.items():
        x1, y1 = min(i.frame[0] for i in own), min(i.frame[1] for i in own)
        x2, y2 = max(i.frame[0] + i.frame[2] for i in own), max(i.frame[1] + i.frame[3] for i in own)
        for i in bands.between(y1, y2):
            if not i.row and i.ax_id is None and _inside(i.center, (x1, y1, x2 - x1, y2 - y1)):
                i.row = r
    named = {i.area for own in known.values() for i in own}
    n = _like_a_table(items, named)
    lines: dict[tuple, list[Item]] = {}
    for i in items:
        if i.area not in named and i.kind in ("button", "checkbox", "switch", "link") and i.label:
            lines.setdefault((i.area, round(i.center[1] / 6)), []).append(i)
    alike: dict[tuple, list[list[Item]]] = {}
    for own in lines.values():
        names = tuple(sorted(key(i.label) for i in own if i.kind in ("button", "checkbox", "switch")))
        if names and len(set(names)) == len(names):
            alike.setdefault(names, []).append(own)
    for same in alike.values():
        if len(same) < 2:
            continue
        for own in same:
            if any(i.row for i in own):
                continue
            y, n = own[0].center[1], n + 1
            for i in bands.between(y - 14, y + 14):
                if abs(i.center[1] - y) < 14 and i.area == own[0].area:
                    i.row = -n  # made up here, never one of the shell's


def _same_build(a: list[str], b: list[str]) -> bool:
    """Two lines of a table: the same kinds of things, or as many, after a name ("14:00 taken" where the other line has a button). Calls: nothing."""
    return a == b or len(a) == len(b) > 2 and a[0] == b[0] == "text"


def _like_a_table(items: list[Item], named: set[str]) -> int:
    """Rows by their build: neighbouring lines, evenly spaced, that start at the same place and have the same kinds of things in the same order
    (text, text, button). As single lines "14:12", "Airport", "Platform 7" belonged to nothing. Not cards: there the names are on one line and the
    prices on the next, close below. Returns how many rows it made. Calls: nothing."""
    lines: dict[str, list[list[Item]]] = {}
    for i in sorted((i for i in items if not i.row and i.area not in named and i.label), key=lambda i: (i.area, i.center[1], i.frame[0])):
        own = lines.setdefault(i.area, [])
        if own and abs(own[-1][0].center[1] - i.center[1]) < 7:
            own[-1].append(i)
        else:
            own.append([i])
    n = 0
    for area in lines.values():
        for line in area:
            line.sort(key=lambda i: i.frame[0])
        k = 0
        while k < len(area):
            end, kinds = k + 1, [i.kind for i in area[k]]
            step = area[end][0].center[1] - area[k][0].center[1] if end < len(area) else 0
            while end < len(area) and _same_build([i.kind for i in area[end]], kinds) and abs(area[end][0].frame[0] - area[k][0].frame[0]) < 5 and abs(area[end][0].center[1] - area[end - 1][0].center[1] - step) < 5:
                end += 1
            rows = area[k:end]
            if len(rows) > 1 and len(kinds) > 1 and "text" in kinds and 26 <= step <= 90 and not any(all(_VALUE.match(i.label) for i in r) for r in rows):
                for r in rows:
                    n += 1
                    for i in r:
                        i.row = -n
            k = end
    return n


def _row_names(items: list[Item]) -> dict[int, str]:
    """What each row is called: its first words, and a second part if the first alone is on other rows too. Calls: nothing."""
    own: dict[int, list[Item]] = {}
    for i in items:
        if i.row and i.label and not i.unnamed and i.kind in ("text", "link", "row", "cell") and re.search(r"[^\W\d]{2}", i.label):
            own.setdefault(i.row, []).append(i)
    names = {r: [i.label for i in sorted(v, key=lambda i: (round(i.center[1] / 10), i.frame[0]))] for r, v in own.items()}
    count: dict[str, int] = {}
    for v in names.values():
        count[v[0]] = count.get(v[0], 0) + 1
    return {r: (v[0] if count[v[0]] == 1 or len(v) == 1 else f"{v[0]}, {v[1]}")[:60] for r, v in names.items()}


def _around(bands: _Bands, i: Item, above: float = 80) -> list[Item]:
    """What is on the same lines as a thing or up to `above` points over it, in the order of the list. Calls: _Bands.between."""
    return bands.between(i.frame[1] - above, i.frame[1] + i.frame[3] + 20)


_VALUE = re.compile(r"^\W*(?:from |now |usd |us)?[$€£¥₹]?\s*\d[\d.,:]*\s*(?:[%$€£¥₹]|stars?|kr|usd|eur)?\W*$", re.IGNORECASE)


def _owner(i: Item, others: list[Item]) -> str:
    """What a bare value belongs to: the name to its left on the same row, else the nearest name above it in its own
    column. The 9B put a $19 mug in a cart as the cheapest: it had matched the names and the prices by their order.
    Calls: nothing."""
    x, y, w, h = i.frame
    row = [(x - (o.frame[0] + o.frame[2]), o.label) for o in others if abs(o.center[1] - i.center[1]) < max(10, h / 2) and o.frame[0] + o.frame[2] <= x + 4]
    above = [(y - (o.frame[1] + o.frame[3]), o.label) for o in others if o.center[1] < y and min(x + w, o.frame[0] + o.frame[2]) - max(x, o.frame[0]) > 0]
    if above and min(above)[0] < 60 and not (row and min(row)[0] < 40):
        return min(above)[1][:40]
    if row and min(row)[0] < 700:
        return min(row)[1][:40]
    return min(above)[1][:40] if above and min(above)[0] < 200 else ""


def _now(value: str) -> str:
    """What a field holds: its end, and how long it is, so that the same text typed twice is a change. Calls: nothing."""
    return f"now: {value}" if len(value) <= 40 else f"now, {len(value)} characters: {value[:25]} ... {value[-25:]}"


def _near(i: Item, others: list[Item], repeated: set[str] = frozenset()) -> str:  # type: ignore[assignment]
    """The name of what is beside (first) or right above something. Not a name that is on every row itself: "Move down"
    beside "Move up" says nothing about which row. Calls: nothing."""
    x, y = i.center
    best, dist = "", 1e9
    for o in others:
        if o is i or o.unnamed or not o.label or key(o.label) == key(i.label) or key(o.label) in repeated:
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


def _digits_out(s: str) -> str:
    """A label with its numbers blanked. Calls: nothing."""
    return re.sub(r"\d+(?:[.,]\d+)?", "#", s.lower())


def goal_words(goal: str) -> list[str]:
    """The words of a goal worth looking for on the screen. Calls: nothing."""
    return [w for w in re.findall(r"[\w'-]{3,}", goal.lower()) if w not in _STOP]


def _one(word: str) -> str:
    """"passes" -> "pass", "rooms" -> "room". Calls: nothing."""
    return re.sub(r"(?:(?<=ss|sh|ch)es|(?<=x)es|(?<!s)s)$", "", word)


def relevance(label: str, words: list[str]) -> int:
    """How many of the goal's words a label has (by their first letters: "reminders" finds "Reminder").
    Calls: nothing."""
    ls = re.findall(r"\w+", label.lower())
    return sum(any(a[:5] == w[:5] or _one(a) == _one(w) or (len(w) > 4 and w in label.lower()) for a in ls) for w in words)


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
    _unlisted: set[int] = field(default_factory=set)  # the numbers scene() left out
    moved: list = field(default_factory=list)  # where the picture changed, on the page (display points)
    shapes: list[Item] = field(default_factory=list)  # numbered on the last picture only
    below: list[str] = field(default_factory=list)  # further down, out of sight
    page: tuple | None = None  # where the web page is, in a browser
    focused: P.FocusInfo | None = None
    how: str = ""  # how the last action went (protocol.ActionResult.outcome)
    signs: list[str] = field(default_factory=list)  # what reacted to it
    waited_ms: int = 0
    cut: str = ""  # why the controls are not all of them, "" when they are
    _numbers: dict[tuple, int] = field(default_factory=dict)
    _before: dict[int, str] = field(default_factory=dict)
    _where: tuple = ()
    seen: set[str] = field(default_factory=set)  # every word that was on a screen of this task
    _told_below: list = field(default_factory=list)
    _old: list = field(default_factory=list)
    _order: list = field(default_factory=list)

    def look(self, res: P.ActionResult) -> None:
        """Take in a new look at the screen. Calls: merge, _number."""
        self._before = {i.n: i.line() for i in self.items}
        self._order = [i.n for i in self.items if not i.bar]
        self._old = list(self.items)
        self._where = (self.app, self.window)
        self.app, self.bundle, self.pid = res.app.name, res.app.bundle_id, res.app.pid
        self.window, self.window_frame = res.window_title, res.window_frame
        self.display_id = res.display_id if res.display_id is not None else self.display_id
        self.focused = res.focused
        self.how, self.signs, self.waited_ms, self.cut = res.outcome, res.signs, res.waited_ms or 0, res.cut
        if res.menus or self._where[0] != self.app:
            self.menus = res.menus
        self.items = merge(res.elements, res.screen_text, res.window_frame, res.focused, res.areas)
        self.below = [f'{KINDS.get(b.split(" ", 1)[0], "text")} "{b.split(" ", 1)[1]}"' for b in res.below if " " in b]
        areas = [tuple(e.frame) for e in res.elements if e.role == "AXWebArea" and e.frame[2] > 200 and e.frame[3] > 150]
        self.page = max(areas, key=lambda f: f[2] * f[3]) if areas else None
        for i in self.items:
            i.bar = self.page is not None and i.kind != "menu item" and not _inside(i.center, self.page)
        area = self.page or self.window_frame
        self.moved = [m for m in res.moved if len(m) == 4 and (area is None or _inside((m[0] + m[2] / 2, m[1] + m[3] / 2), area))]
        self._number()
        self.seen.update(re.findall(r"\w+", " ".join([self.app, self.window, *self.menus, *self.below, *(f"{i.label} {i.state}" for i in self.items)]).lower()))

    def _number(self) -> None:
        """Give each thing its number: the one it had, or the next free one. Calls: nothing."""
        # A readout that moved on ("17°" -> "18°", "Cart: 0 items" -> "Cart: 1 items") is the same thing with a new value. As
        # a new thing with a new number, the model took that number for the button it had just pressed.
        labels = {key(i.label) for i in self.items}
        gone = [o for o in self._old if key(o.label) not in labels and re.search(r"\d", o.label)]
        for i in self.items:
            i.was = ""
            if gone and i.kind == "text" and re.search(r"\d", i.label):
                o = next((o for o in gone if o.kind == i.kind and _digits_out(o.label) == _digits_out(i.label)
                          and abs(o.center[1] - i.center[1]) < 6 and abs(o.center[0] - i.center[0]) < 40), None)
                if o is not None and self._numbers.get((self.app, i.kind, key(i.label), i.near, 0)) is None:
                    i.was = o.label
                    self._numbers[(self.app, i.kind, key(i.label), i.near, 0)] = o.n
        seen: dict[tuple, int] = {}
        for i in self.items:
            base = (self.app, i.kind, key(i.label), i.near)
            k = seen[base] = seen.get(base, -1) + 1
            i.n = self._numbers.setdefault((*base, k), len(self._numbers) + 1)

    @property
    def no_effect(self) -> bool:
        """Did the last action do nothing, as far as can be seen? A button that only looks pressed felt the click; what it does may still
        be on its way. That holds even if the list has something new: with a slow app that is the effect of the action before (tried
        2026-12-22: believing the list led to doubled clicks and false "done" at 3 s of lag). Calls: nothing."""
        return self.how == "nothing" or self.how == "changed" and set(self.signs) <= {"target"}

    @property
    def in_field(self) -> bool:
        """Would typing go into a text field now? Calls: nothing."""
        return self.focused is not None and (self.focused.role in ("AXTextField", "AXTextArea", "AXComboBox", "AXSearchField", "AXWebArea")
                                             or any(i.focused for i in self.items))

    @property
    def search_field(self) -> bool:
        """Is that field a search box or an address bar? Calls: nothing."""
        return any(i.focused and (i.kind == "search field" or re.search(r"search|address|url|find", i.label + i.near, re.IGNORECASE)) for i in self.items)

    def state(self) -> str:
        """The page as one string, without the browser around it. Calls: Item.line."""
        return "\n".join(i.line() for i in self.items if not i.bar)

    @property
    def in_bar(self) -> bool:
        """Would typing go into the browser's address bar rather than the page? Calls: nothing."""
        return any(i.focused and i.bar for i in self.items)

    def fields(self) -> list[Item]:
        """The text fields of the page (or the window): never the browser's own. Calls: nothing."""
        return [i for i in self.items if i.kind in FIELDS and not i.bar]

    def keys(self) -> dict[str, Item]:
        """On-screen keys, if this looks like a keyboard or a keypad: {"q": item, "enter": item}. A key may carry its
        state ("e present"). Calls: nothing."""
        out: dict[str, Item] = {}
        for i in self.items:
            if i.bar or i.kind not in ("button", "text", "cell"):
                continue
            m = _KEY.match(i.label)
            if m:
                out.setdefault(_KEY_NAMES.get(m.group(1).lower(), m.group(1).lower()), i)
        return out if sum(len(k) == 1 for k in out) >= 10 else {}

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

    def _units(self, items: list[Item]) -> list[list[Item]]:
        """Things as they are listed: a row with everything in it, or a thing by itself. In the order of the list. In a grid the price is below
        the name, and with each on a line of its own "the cheapest blue mug" was the lowest price of all, a red one. Calls: nothing."""
        out: list[list[Item]] = []
        at: dict[int, list[Item]] = {}
        names = [i.label[:30] for i in items if i.kind == "link" and not i.row]
        cards: dict[str, list[Item]] = {}
        for i in items:
            if i.kind == "link" and not i.row and names.count(i.label[:30]) == 1:
                out.append([i])
                cards[i.label[:30]] = out[-1]
            elif i.kind == "text" and not i.row and i.near in cards and len(i.label) < 30:
                cards[i.near].append(i)
            elif i.row and i.row in at:
                at[i.row].append(i)
            else:
                out.append([i])
                if i.row:
                    at[i.row] = out[-1]
        return out

    @staticmethod
    def _write(unit: list[Item]) -> str:
        """One line for a row: what it is, then what can be done with it: 'Priya Shah, #38 "Re: apartment lease", 13:49: #40 Archive'.
        Its words need no number while something else in the row can be clicked. Calls: Item.line."""
        if len(unit) == 1:
            return unit[0].line()
        does = [i for i in unit if i.kind not in ("text", "image", "link", "row", "cell")]
        links = [i for i in unit if i.kind in ("link", "row", "cell")]
        name = next((i.label for i in unit if i not in does), "")
        words = [(f'#{i.n} "{i.label}"' if i in links or not links and n == 0 else i.label) + (f" (was {i.was})" if i.was else "")
                 for n, i in enumerate(i for i in unit if i not in does)]

        def control(i: Item) -> str:
            """A button is its name; anything else says what it is and how it stands."""
            what = i.kind if i.unnamed else "" if i.by_row or i.label == name else i.label
            kind = "" if i.kind == "button" or i.unnamed else i.kind
            state = ", ".join(x for x in (i.state, "typing goes here" if i.focused else "") if x)
            return " ".join(x for x in (f"#{i.n}", kind, what) if x) + (f" ({state})" if state else "")

        return ", ".join(words) + (": " if words and does else "") + ", ".join(control(i) for i in does)

    def _choose(self, units: list[list[Item]], budget: int, words: list[str]) -> list[list[Item]]:
        """The rows and things most worth listing within a budget of tokens, in their order: open menus, where the keyboard is, what
        the goal's words name, controls, then text. Of equals the higher one: "the first" is on the list. Calls: relevance, _write."""
        said = [" ".join(i.label for i in u) for u in units]
        # "archive" is on every row of a mailbox: a word most of them have does not tell them apart
        words = [w for w in words if len(units) < 8 or sum(relevance(x, [w]) for x in said) <= len(units) / 2]

        def score(n: int, u: list[Item]) -> float:
            one = max(6 * (i.kind == "menu item") + 5 * i.focused + 2 * (i.kind not in ("text", "image")) + (i.kind in FIELDS) - 1.5 * i.unnamed for i in u)
            return one + 4 * min(3, relevance(said[n], words)) + 1.5 * (u[0].area in ("main", "dialog")) - 0.02 * max(0, len(u[0].label) - 25) - 0.01 * n

        best, left = set(), float(budget)
        others = any(u[0].area not in ("main", "") for u in units)
        spare = budget * MAIN_SHARE if others else budget
        for n, u in sorted(enumerate(units), key=lambda x: -score(*x)):
            cost = tokens(self._write(u))
            plain = u[0].area in ("main", "") and not relevance(said[n], words)
            if (cost <= left and (not plain or cost <= spare)) or not best:
                best.add(n)
                left -= cost
                spare -= cost * plain
            elif left < 6:
                break
        return [u for n, u in enumerate(units) if n in best]

    def _listed(self, units: list[list[Item]], heads: bool = True) -> list[str]:
        """The chosen rows and things as lines, under the name of their area; small ones of a sidebar or a toolbar share a line. Calls: _write, _lines."""
        out: list[str] = []
        several = heads and len({u[0].area for u in units}) > 1
        for kind, title in AREAS.items():
            own = [u for u in units if u[0].area == kind]
            if not own:
                continue
            if several and title:
                out.append(f"{title}:")
            if kind in ("sidebar", "toolbar", "footer") and all(len(u) == 1 for u in own):
                out.append("; ".join(self._write(u) for u in own))
                continue
            single: list[Item] = []
            for u in own:
                if len(u) == 1:
                    single.append(u[0])
                    continue
                out += self._lines(single)
                single = []
                out.append("- " + self._write(u))
            out += self._lines(single)
        return out

    def full(self) -> str:
        """The whole screen, with the goal known: what to list is chosen for it. Calls: _scene, _for_goal."""
        text, left = self._scene(goal_words(self.goal))
        return "\n".join([text, *self._for_goal(left)])

    def scene(self) -> str:
        """The whole screen without a goal: read while the user is still saying it (turn.TurnOrchestrator._read_ahead). aside() then adds
        what the goal makes important. Calls: _scene."""
        text, left = self._scene([])
        self._unlisted = {i.n for i in left}
        return text

    def aside(self) -> str:
        """After scene(), with the goal known: what it names and the list left out, what it names and is not there, and menu commands.
        Calls: _choose, _for_goal."""
        words = goal_words(self.goal)
        left = [i for i in self.items if i.n in self._unlisted]  # by number: there may have been another look since
        named = [u for u in self._units(left) if relevance(" ".join(i.label for i in u), words)]
        more = self._listed(self._choose(named, BUDGET_NEW // 2, words), heads=False) if named else []
        return "\n".join((["Also on this screen:", *more] if more else []) + self._for_goal(left))

    def _for_goal(self, left: list[Item]) -> list[str]:
        """The goal's own words that nothing here has, how much is not listed, and menu commands that match. Calls: missing, _menu_lines."""
        out, missing = [], [] if any(i.kind == "field" and not i.bar for i in self.items) else self.missing()  # with a form in front of it, the word may be what to type
        if missing:
            listed = self.below or sum(not i.bar and (i.kind in ("cell", "row") or i.row != 0) for i in self.items) > 2
            out.append("Nowhere on this screen: " + ", ".join(f'"{w}"' for w in missing) + (  # in a list it took the receipt for the invoice; on the first page of a form it went looking for what the third one asks
                f". Do not settle for something similar: SCROLL:down or FIND it{self._next_page()}." if listed else ". It may come on a later page, or be somewhere else; something similar is not it."))
        out += self._clock()
        if left:
            out.append(f"({len(left)} more things not listed; [FIND:words] looks through them)")
        return out + self._menu_lines()

    def _scene(self, words: list[str]) -> tuple[str, list[Item]]:
        """The app and window and the numbered things most worth listing, given the goal's words; and what was left out.
        Calls: _choose, _listed."""
        keys = {id(i) for i in self.keys().values()}
        rest = [i for i in self.items if id(i) not in keys]
        units = self._choose(self._units([i for i in rest if not i.bar]), BUDGET, words)
        shown = [i for u in units for i in u]
        bar = [i for i in rest if i.bar and (i.kind in FIELDS or key(i.label) in _BAR)][:5]
        out = [f"On screen: {self._place()}"]
        if self.page is not None:
            out.append("The page:")
        out += self._listed(units) or ["(nothing could be read here)"]
        if self.cut:
            out.append("(This is not everything: the app " + ("did not answer in time." if self.cut == "no answer" else "has more than could be read at once.") + " [WAIT:1] or [SCROLL:down] if something is missing.)")
        out += self._key_line()
        if self.below:
            out.append("Further down, reached with [SCROLL:down]: " + "; ".join(self.below[:10]))
        if bar:
            out.append("The browser around the page: " + "; ".join(i.line() for i in bar))
        listed = {id(i) for i in shown + bar}
        self._told_below = self.below
        return "\n".join(out), [i for i in self.items if id(i) not in listed and id(i) not in keys and not i.bar]

    @staticmethod
    def _lines(items: list[Item]) -> list[str]:
        """One line each; plain things that repeat many times (30 empty squares) are one line with a count.
        Calls: Item.line."""
        same: dict[str, int] = {}
        for i in items:
            if i.kind in ("text", "image", "cell"):
                same[key(re.sub(r"\d+(?:st|nd|rd|th)?", "", i.label))] = same.get(key(re.sub(r"\d+(?:st|nd|rd|th)?", "", i.label)), 0) + 1
        out, told = [], set()
        for i in items:
            k = key(re.sub(r"\d+(?:st|nd|rd|th)?", "", i.label))
            if i.kind in ("text", "image", "cell") and same[k] > 6:
                if k not in told:
                    told.add(k)
                    out.append(f"{i.line()} and {same[k] - 1} more like it")
                continue
            out.append(i.line())
        return out

    def _key_line(self) -> list[str]:
        """The on-screen keyboard as one line. Calls: keys."""
        ks = self.keys()
        if not ks:
            return []
        names = [k + (f"({m.group(2).strip(' ,')})" if (m := _KEY.match(i.label)) and m.group(2) else "") for k, i in ks.items()]
        return ["On-screen keys: " + " ".join(names) + ". Press them with [KEYS:...], for example [KEYS:" + next(iter(ks)) + "], not by clicking a place."]

    def missing(self) -> list[str]:
        """The goal's own words that nothing here has: the thing may need scrolling to or finding. Without this
        the model took the nearest thing it could see ("archive the invoice email" -> a receipt).
        Calls: goal_words, relevance."""
        goal = re.sub(r"\([^)]*\)", "", intent.order_part(self.goal) or self.goal)
        goal = re.sub(r"[\s,]+(?:but|without|before|until|so that)\b.*$", "", goal, flags=re.IGNORECASE)  # "... but stop before paying"
        goal = re.sub(r"\b(?:called|named|titled|saying|says|as|to|with the (?:name|subject|title))\s+.*$", "", goal, flags=re.IGNORECASE)  # "rename it to X", "save it as X": X is new
        return [w for w in self._things(goal) if not when.digits(w).isdigit() and not relevance(self.window, [w]) and not any(relevance(i.label, [w]) for i in self.items) and not any(relevance(m, [w]) for m in self.menus)][:5]

    @staticmethod
    def _things(goal: str) -> list[str]:
        """The words of a goal that name something: not what to do with it ("mark it" sent it looking for a thing called "mark"). Calls: goal_words."""
        return [w for w in goal_words(goal.strip().partition(" ")[2]) if w not in _GENERIC]

    def _next_page(self) -> str:
        """", or go on to the next page: #23 "Next"", when the list goes on there. Calls: nothing."""
        hit = next((i for i in self.items if not i.bar and i.kind in ("button", "link") and re.match(r"(?:next|older|more|load more|show more)\b", i.label, re.IGNORECASE)), None)
        return f', or look on the next page: #{hit.n} "{hit.label}"' if hit else ""

    def _clock(self) -> list[str]:
        """"Two o'clock" where the screen writes 14:00: said, not left to the model. It booked 15:00 for two o'clock. Calls: when.digits."""
        there = {x for i in self.items if not i.bar for x in re.findall(r"\b\d{2}:\d{2}\b", i.label)}
        if not any(x >= "13:00" for x in there):
            return []
        out = []
        for m in re.finditer(r"\b(?:(at|for|by|around) )?(\d{1,2})(?::(\d{2}))?(?: ?([ap])\.?m\b\.?| (o'?clock))?(?![\d:])", when.digits(self.goal.lower())):
            before, h, mins, half, oclock = m.groups()
            if not (before or half or oclock or mins) or not 1 <= int(h) <= 12:
                continue
            ways = [f"{int(h) % 12 + 12 * k:02}:{mins or '00'}" for k in ((0,) if half == "a" else (1,) if half == "p" else (0, 1))]
            fits = [w for w in ways if w in there] or (ways if half else [])
            if len(fits) == 1 and fits[0] not in self.goal:
                said = m.group(0).strip()
                out.append(f'On this screen "{said.removeprefix(before or "").strip()}" is {fits[0]}.')
        return out[:2]

    def never_seen(self) -> list[str]:
        """The things the goal names that have not been on any screen of this task, nor in a menu or a title. Calls: _things, relevance."""
        goal = re.sub(r"[\s,]+(?:but|except|other than|instead|without|before|until|so that|to|as|called|named|if|when|because|for)\b.*$", "", intent.order_part(self.goal) or self.goal, flags=re.IGNORECASE)
        return [w for w in self._things(goal) if not when.digits(w).isdigit() and w not in _SORTS and _one(w) not in _SORTS and not relevance(" ".join(self.seen), [w])]

    def names_one(self) -> bool:
        """Do the goal's words point to exactly one thing here that can be pressed or typed into, or to one menu command, and are they all here? Then
        there is nothing to think about. A name that is said in full ("click next recipe") counts more than a word of it. Calls: missing, _units, relevance."""
        things, said = self._things(self.goal), set(key(self.goal).split())

        def points(label: str, words: list[str]) -> int:
            own = key(label).split()
            return relevance(label, words) + 2 * (bool(own) and set(own) <= said)

        here = [max(points(i.label, things) for i in u) + relevance(" ".join(i.label for i in u), things) for u in self._units([i for i in self.items if not i.bar]) if any(i.kind not in ("text", "image") for i in u)]
        menus = [points(m.rsplit(">", 1)[1], goal_words(self.goal)) for m in self.menus if ">" in m]
        hits = sorted(here if any(here) else menus, reverse=True)
        return bool(hits) and hits[0] > 0 and (len(hits) == 1 or hits[0] > hits[1]) and not self.missing()

    def better_line(self, item: Item) -> str:
        """The line of the list that the goal's words fit better than the one this is in: "Oak" for a button in the line of "Birch". "" when there is none, or
        when the goal is about all of them, or the others. Calls: _things, relevance."""
        if not item.row or re.search(r"\b(?:all|every\w*|each|both|except|but|others?|rest|not|any)\b", self.goal, re.IGNORECASE):
            return ""
        lines: dict[int, list[Item]] = {}
        for i in self.items:
            if i.row and i.area == item.area:
                lines.setdefault(i.row, []).append(i)
        words = self._things(self.goal)
        fits = {r: relevance(" ".join(i.label for i in own), words) for r, own in lines.items()}
        best = max(fits.values())
        top = [r for r, n in fits.items() if n == best]
        return "" if fits[item.row] == best or len(top) > max(1, len(fits) // 3) else self._write(lines[top[0]])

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
        return self._where != (self.app, self.window) or self._before != {i.n: i.line() for i in self.items} or self.reordered

    @property
    def only_the_cursor(self) -> bool:
        """Is where the typing goes the only thing that changed? Calls: Item.line."""
        def still(line: str) -> str:
            return line.replace(", typing goes here", "").replace(" (typing goes here)", "")

        return self._where == (self.app, self.window) and not self.reordered and {n: still(x) for n, x in self._before.items()} == {i.n: still(i.line()) for i in self.items}

    @property
    def same_place(self) -> bool:
        """The same app and window as at the look before, with most of it still there? Calls: nothing."""
        now = {i.n for i in self.items}
        return self._where == (self.app, self.window) and len(now & set(self._before)) >= 0.6 * max(1, len(now))

    @property
    def reordered(self) -> bool:
        """The same things in another order: a row moved up a list. Calls: nothing."""
        now = [i.n for i in self.items if not i.bar]
        return now != self._order and sorted(now) == sorted(self._order)

    def _row(self, i: Item) -> str:
        """A row's name with the controls that belong to it: '"Emma" (#13 Move up, #14 Move down)'. Calls: nothing."""
        own = [f"#{o.n} {o.label}" for o in self.items if o.near and o.near == i.label[:30] and o.kind not in ("text", "image")][:5]
        return f'"{i.label}"' + (f" ({', '.join(own)})" if own else "")

    def news(self) -> int:
        """How many things on the page are new, changed or gone since the look before. Calls: Item.line."""
        now = {i.n: i.line() for i in self.items if not i.bar}
        return 2 * self.reordered + len({n for n in now if self._before.get(n) != now[n]} | {n for n in self._before if n not in {i.n for i in self.items}})

    def changes(self) -> str:
        """What the last step did to the screen: the whole list in a new place, else only what is new, changed or
        gone. Calls: full, _pick."""
        keys = {id(i) for i in self.keys().values()}
        now = {i.n: i for i in self.items if id(i) not in keys and (not i.bar or i.kind in FIELDS)}
        kept = [n for n in now if n in self._before]
        if self._where[0] != self.app or not self._before or len(kept) < 0.4 * max(1, len(now)):
            return self.full()
        if not self.changed:
            return "Nothing changed on screen."
        # A row is said whole, as it is now: in pieces, "18:30", "Yoga" and "3 places left" were in three places of the report.
        touched = {i.row for n, i in now.items() if i.row and self._before.get(n) != i.line()}
        rows = self._choose(self._units([i for i in now.values() if i.row in touched]), BUDGET_NEW, goal_words(self.goal)) if touched else []
        new = self._choose(self._units([i for i in now.values() if i.n not in self._before and i.row not in touched]), BUDGET_NEW, goal_words(self.goal))
        diff = [now[n] for n in kept if self._before[n] != now[n].line() and now[n].row not in touched]
        all_now = {i.n for i in self.items}
        gone = [n for n in self._before if n not in all_now]
        out = [f"Now in {self._place()}."] if self._where != (self.app, self.window) else []
        if self.reordered:
            out.append("The order changed. From top to bottom now: " + "; ".join(self._row(i) for i in self.items if not i.bar and i.kind in ("text", "row", "cell", "link"))[:900])
        if new:
            out.append("New:\n" + "\n".join(self._listed(new)))
        if rows:
            out.append("These lines are new or changed, and now say:\n" + "\n".join(self._listed(rows)))
        if diff:
            out.append("Changed:\n" + "\n".join(i.line() for i in diff[:12]))
        if gone and self.cut != "no answer":  # an app that did not answer has not lost its buttons
            out.append("Gone: " + ", ".join(f"#{n}" for n in gone[:15]) + (f" and {len(gone) - 15} more" if len(gone) > 15 else ""))
        out += self._key_line()
        if self.below and self.below != self._told_below:
            out.append("Further down, reached with [SCROLL:down]: " + "; ".join(self.below[:10]))
        self._told_below = self.below
        return "\n".join(out)

    def add_shapes(self, frames: list[tuple]) -> list[Item]:
        """Number the nameless things found in a picture. One in the same place keeps its number for the whole task.
        They are only shown on the picture, not in the list. Calls: nothing."""
        self.shapes = []
        for f in frames:
            cx, cy = f[0] + f[2] / 2, f[1] + f[3] / 2
            i = Item("shape", "", f)
            k = next((k for k in self._numbers if k[0] == "shape" and abs(k[1] - cx) < 12 and abs(k[2] - cy) < 12), ("shape", cx, cy))
            i.n = self._numbers.setdefault(k, len(self._numbers) + 1)
            i.label = f"shape {i.n}"
            self.shapes.append(i)
        return self.shapes

    def around(self, x: float, y: float) -> str:
        """The nearest things to a point that turned out to have nothing: '#12 button "S" (just right of it)'.
        Calls: Item.line."""
        near = sorted((i for i in self.items if not i.bar and i.label), key=lambda i: abs(i.center[0] - x) + abs(i.center[1] - y))[:3]

        def side(i: Item) -> str:
            dx, dy = i.center[0] - x, i.center[1] - y
            return ("right of" if dx > 0 else "left of") if abs(dx) > abs(dy) else ("below" if dy > 0 else "above")

        return "; ".join(f"{i.line()} is {side(i)} it" for i in near)

    def at(self, x: float, y: float) -> Item:
        """What is at a point of the display: a small thing there (or right beside it), else just the spot, for apps
        drawn as one picture. Calls: _inside."""
        near = sorted((i for i in self.items if i.kind != "image" and (_inside((x, y), i.frame) or abs(i.center[0] - x) + abs(i.center[1] - y) < 24)
                       and i.frame[2] * i.frame[3] < 40_000), key=lambda i: abs(i.center[0] - x) + abs(i.center[1] - y))
        return near[0] if near else Item("spot", f"the spot at {x:.0f}, {y:.0f}", (x - 1, y - 1, 2, 2))

    def find(self, arg: str) -> Item | None:
        """What "#12" or a name ("Dark") means on this screen. Calls: key."""
        a = arg.strip()
        m = re.match(r"^#?\s*(\d+)\b", a)
        if m:
            hit = next((i for i in self.items + self.shapes if i.n == int(m.group(1))), None)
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

    def instead(self, path: str) -> str:
        """After a menu command that does not exist: what has the same words, on the screen or in the menus, or else what that menu has.
        Calls: goal_words, relevance."""
        bare = [re.sub(r"\s*\([^()]*\+[^()]*\)$", "", m) for m in self.menus if ">" in m]
        *tops, last = [p.strip() for p in path.split(">")]
        ws = goal_words(last) or [last.lower()]
        here = [i.line() for i in sorted(self.items, key=lambda i: -relevance(i.label, ws)) if i.kind not in ("text", "image", "cell", "row") and relevance(i.label, ws)][:4]
        like = here + sorted((m for m in bare if relevance(m, ws)), key=lambda m: -relevance(m, ws))[:8]
        if like:
            return "There is: " + "; ".join(like) + "."
        own = [m.split(">", 1)[1].strip() for m in bare if tops and key(m.split(">")[0]) == key(tops[0])]
        return (f"{tops[0]} has only: {'; '.join(own[:14])}. " if own else "") + "What can be done with a thing is often in its own menu: [RIGHTCLICK:#n]."

    def search(self, words: str) -> str:
        """[FIND:words]: everything on this screen and in the menus with these words. Calls: relevance."""
        ws = goal_words(words) or [words.lower().strip()]
        hits = sorted((i for i in self.items if relevance(i.label, ws)), key=lambda i: -relevance(i.label, ws))[:12]
        menus = sorted((m for m in self.menus if ">" in m and relevance(m, ws)), key=lambda m: -relevance(m, ws))[:8]
        if not hits and not menus:
            return f"\"{words}\" is not on this screen or in the menus. Scroll, or look somewhere else."
        rows = self._units([i for i in self.items if i.row and any(i.row == h.row for h in hits)] + [h for h in hits if not h.row])
        return "\n".join([f"Found for \"{words}\":"] + [self._write(u) for u in rows[:12]] + (["Menu commands: " + "; ".join(menus)] if menus else []))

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
