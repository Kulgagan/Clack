"""A Mac that takes its time, for the simulated apps of act_eval.py and long_eval.py.

Both simulators used to answer at once: an action's effect was on the screen before the next look. Real apps react
50 ms to seconds later, pages load in stages, and Accessibility answers late, half or not at all. LaggyShell puts that
between the act loop and a simulated app. The app itself changes at once (it handles events in order); what can be
*seen* of it follows later. Looks wait and read the way Capture/ScreenReader.swift does (reaction.py has its rules);
old=True waits the way it did until 2026-12-22, for comparing.

Time is virtual (Clock): 3 s of lag cost nothing to simulate, and every run is the same for the same seed.

Calls: protocol, reaction (Judge, Restless). Needs: a simulated shell with ask() (act_eval.FakeShell, long_eval.Shell).
Used by: bench/policy_eval.py, bench/act_eval.py and bench/long_eval.py (--lag), brain/tests/test_lag.py.
"""

from __future__ import annotations

import random
import re
import time
import zlib
from dataclasses import dataclass, field

from clack_brain import protocol as P
from reaction import CONFIRMED, NOTHING, Judge, Limits, Restless, Sample

GRAB_MS = 35.0  # one capture of the display
SAMPLE_MS = 50.0  # the pause between two captures
FLIGHT_MS = 250.0  # the buddy flies ahead of a click
TILES = 4590  # of a 1920 x 1080 display (Core/FrameGrid.swift)
STILL = 0.004  # until 2026-12-22: up to this share of tiles may differ and the screen counts as settled
AX_LIMIT, AX_BUDGET_MS = 1500, 700.0  # AXSnapshot.capture, as ScreenReader.look calls it
OLD_AX_LIMIT, OLD_AX_BUDGET_MS = 600, 350.0
AX_ITEM_MS = 0.4  # reading one element
PRESSED_MS = 30.0  # a button looks pressed and takes the keyboard this soon, long before what it does shows (seen in Chrome, 2026-12-22)
AX_TRIES = 4  # an app that does not answer is asked again
AX_BEHIND_MS = 700.0  # the picture changed and the elements did not: wait this long for them to follow
NATIVE_FILL_MS = 600.0  # a native window is complete this long after it appears, however slow web pages are


@dataclass
class Lag:
    """How slow this Mac is. Calls: nothing."""

    react_ms: float = 0.0  # an action shows on the screen this much later
    jitter: float = 0.0  # each time up to this share more or less
    page_ms: float = 0.0  # a new page or window: complete after this, in stages (empty, half, all)
    ax_late_ms: float = 0.0  # Accessibility follows the picture this much later
    ax_empty: float = 0.0  # share of Accessibility reads the app does not answer in time
    mute: bool = False  # the app sends no Accessibility notifications
    crowd: int = 0  # this many more things on every screen
    ticking: bool = False  # something on the screen never stops moving
    seed: int = 1


@dataclass
class Clock:
    """Virtual milliseconds. Calls: nothing."""

    now: float = 0.0

    def pass_(self, ms: float) -> None:
        self.now += ms


@dataclass
class Frame:
    """What can be seen from `at` on: the look a shell would give, and whether the page says it is still loading.
    Calls: nothing."""

    at: float
    look: P.ActionResult
    ids: dict = field(default_factory=dict)
    loading: bool = False


def things(r: P.ActionResult) -> list[tuple]:
    """Everything a look shows, comparable; the frame comes last. Calls: nothing."""
    return [(e.role, e.title, e.description, e.value, e.enabled, tuple(e.frame)) for e in r.elements if e.role != "AXWebArea"] + [
        (t.text, tuple(t.frame)) for t in r.screen_text] + [("looks pressed", tuple(f)) for f in r.moved if len(f) == 5]


def tiles(a: P.ActionResult, b: P.ActionResult) -> set[int]:
    """The tiles of the display that differ between two looks: 4 for a switch that flipped, hundreds for another app.
    Calls: things."""
    out: set[int] = set()
    for x in set(things(a)) ^ set(things(b)):
        k = zlib.crc32(repr(x[-1]).encode()) % 900_000
        out |= {k, k + 1, k + 2, k + 3}
    if a.window_title != b.window_title:
        out |= set(range(1_000_000, 1_000_012))
    if a.app.name != b.app.name:
        out |= set(range(1_100_000, 1_100_400))
    return out


def under(frame) -> set[int]:
    """The tiles of one frame, as tiles() numbers them. Calls: nothing."""
    k = zlib.crc32(repr(tuple(frame)).encode()) % 900_000
    p = zlib.crc32(repr((*frame, 1.0)).encode()) % 900_000
    return {k, k + 1, k + 2, k + 3, p, p + 1, p + 2, p + 3}


@dataclass
class Before:
    """What the shell remembers from just before an action. Calls: nothing."""

    id: str
    t0: float
    pixels: P.ActionResult
    ax: P.ActionResult
    target: P.DriveAction | None
    restless: Restless


class LaggyShell:
    """ShellRequests stand-in: a simulated app behind slow glass. Calls: the inner shell, Clock, Judge."""

    def __init__(self, inner, lag: Lag, old: bool = False, thinking: bool = False):
        """thinking: a real model decides between two actions, and the app goes on meanwhile. Calls: _frame."""
        self.inner, self.lag, self.old, self.clock = inner, lag, old, Clock()
        self.thinking, self.answered = thinking, time.monotonic()
        self.rng = random.Random(lag.seed)
        self.frames: list[Frame] = [self._frame(0.0)]
        self.told: P.ActionResult | None = None  # the last look the brain was given
        self.before: Before | None = None
        self.waited: list[tuple[str, float]] = []  # (outcome, virtual ms) of each look
        self._diffs: dict[tuple[int, int], set[int]] = {}
        self.reacted: list[str] = []

    @property
    def w(self):
        return self.inner.w

    @property
    def asked(self):
        return self.inner.asked

    # ---------------------------------------------------------------- what can be seen, and when
    def _now(self) -> P.ActionResult:
        """The app as it really is. Calls: World.look / Page.look."""
        w = self.inner.w
        try:
            r = w.look("sim", False)
        except TypeError:
            r = w.look("sim")
        if self.lag.crowd:  # in front of the rest, as a long sidebar comes before the page
            r.elements = [P.AXElement(id=100_000 + i, role=("AXStaticText", "AXLink", "AXButton")[i % 3], title=f"Filler {i} {'abcdefgh'[i % 8]}",
                                      frame=[240 + 90 * (i % 8), 700 + 3 * (i // 8), 80, 3]) for i in range(self.lag.crowd)] + r.elements
        return r

    def _frame(self, at: float) -> Frame:
        r = self._now()
        return Frame(at, r, dict(getattr(self._page(), "ids", {})))

    def _page(self):
        """Whatever holds the ids of the last look: the world, or a Web's current page. Calls: nothing."""
        return getattr(self.inner.w, "cur", self.inner.w)

    def _changed(self) -> None:
        """The app has just changed: when each stage of that can be seen. Calls: _frame."""
        delay = max(0.0, self.lag.react_ms * (1 + self.rng.uniform(-self.lag.jitter, self.lag.jitter)))
        before, t = self.frames[-1].look, max(self.clock.now + delay, self.frames[-1].at)  # an app handles its events in order
        new = self._frame(t)
        if things(new.look) == things(before) and (new.look.window_title, new.look.app.name, new.look.focused) == (before.window_title, before.app.name, before.focused):
            return
        if (new.look.window_title != before.window_title or new.look.app.name != before.app.name) and self.lag.page_ms > 0:
            web = any(e.role == "AXWebArea" for e in new.look.elements) or new.look.app.name in ("Safari", "Google Chrome")
            full = self.lag.page_ms if web else min(self.lag.page_ms, NATIVE_FILL_MS)
            area = [e for e in new.look.elements if e.role == "AXWebArea"]
            rest = [e for e in new.look.elements if e.role != "AXWebArea"]
            for share in (0.0, 0.5):
                part = new.look.model_copy(update={"elements": area + rest[: int(len(rest) * share)], "focused": None,
                                                   "screen_text": new.look.screen_text[: int(len(new.look.screen_text) * share)]})
                self.frames.append(Frame(t + full * share, part, new.ids, loading=web))
            new.at = t + full
        self.frames.append(new)

    def _tiles(self, a: P.ActionResult, b: P.ActionResult) -> set[int]:
        """tiles(), once per pair of frames (they never change once made, and all are kept). Calls: tiles."""
        k = (id(a), id(b))
        if k not in self._diffs:
            self._diffs[k] = set() if a is b else tiles(a, b)
        return self._diffs[k]

    def seen(self, late: float = 0.0) -> Frame:
        """What can be seen now (late: by something that lags behind the picture). Calls: nothing."""
        t = self.clock.now - late
        return next((f for f in reversed(self.frames) if f.at <= t), self.frames[0])

    def ax(self) -> Frame:
        """What Accessibility says now. Calls: seen."""
        return self.seen(self.lag.ax_late_ms)

    def read_ax(self) -> tuple[list[P.AXElement], str]:
        """One read of the Accessibility tree, as AXSnapshot.capture does it. Calls: ax."""
        limit, budget = (OLD_AX_LIMIT, OLD_AX_BUDGET_MS) if self.old else (AX_LIMIT, AX_BUDGET_MS)
        for _ in range(1 if self.old else AX_TRIES):
            if self.rng.random() >= self.lag.ax_empty:
                break
            self.clock.pass_(50 if self.old else 120)
        else:
            return [], "" if self.old else "no answer"
        els = self.ax().look.elements
        n = min(len(els), limit, int(budget / AX_ITEM_MS))
        self.clock.pass_(10 + n * AX_ITEM_MS)
        return els[:n], "" if n == len(els) or self.old else "count" if n == limit else "time"

    # ---------------------------------------------------------------- the shell's side
    async def ask(self, msg, timeout: float = 8.0):
        """One round trip. Calls: _ask."""
        if self.thinking:
            self.clock.pass_((time.monotonic() - self.answered) * 1000)
        try:
            return await self._ask(msg)
        finally:
            self.answered = time.monotonic()

    async def _ask(self, msg):
        """Calls: the inner shell, _look, _open, _act."""
        if isinstance(msg, P.PermissionRequest):
            return await self.inner.ask(msg)
        if isinstance(msg, P.DriveAction):
            return await self._act(msg)
        res = await self._open(msg) if msg.kind == "open" else self._old_look(msg, msg.settle_ms) if self.old else await self._look(msg)
        self.told = res if res.ok else self.told
        return res

    def _remember(self, rid: str, target: P.DriveAction | None, flight: float) -> None:
        """The screen just before an action, and what moves on it by itself. Calls: seen, Restless."""
        r = Restless()
        if self.lag.ticking:
            r.before({-1})
        self.clock.pass_(flight or GRAB_MS)
        self.before = Before(rid, self.clock.now, self.seen().look, self.ax().look, target, r)

    async def _act(self, msg: P.DriveAction) -> P.DriveResult:
        """Control/DriveSession.swift: fly there, check that everything is still as the brain saw it, do it.
        Calls: the inner shell, _remember."""
        def fail(e: str) -> P.DriveResult:
            return P.DriveResult(request_id=msg.request_id, ok=False, error=e)

        aimed = msg.action in ("press", "click", "double_click", "right_click", "drag")
        self._remember(msg.request_id, msg, FLIGHT_MS if aimed else 0)
        now = self.ax().look
        if aimed and msg.label:
            names = {n for e in now.elements for n in (e.title, e.description, e.value) if n} | {t.text for t in self.seen().look.screen_text}
            if msg.label not in names and not any(n.startswith(msg.label) for n in names):
                return fail("it is not there any more")
        if not self.old and not msg.force and self.told is not None:
            state = {"0": "off", "1": "on"}.get(self._value(now, msg) or "", "")
            if (re.sub(r"\d+", "", now.window_title) != re.sub(r"\d+", "", self.told.window_title) or msg.was and state and state != msg.was
                    or msg.action in ("type_text", "key", "keys") and _at(now) != _at(self.told)):
                return fail("changed")
        res = await self.inner.ask(msg)
        self.before.t0 = self.clock.now
        if msg.action in ("press", "click") and msg.ax_id and self.lag.react_ms > PRESSED_MS:
            self._pressed(msg)
        self._changed()
        return res

    def _pressed(self, msg: P.DriveAction) -> None:
        """The control answers to the click itself at once: it looks pressed and has the keyboard. Calls: nothing."""
        now = self.frames[-1].look
        hit = next((e for e in now.elements if e.role == msg.role and msg.label in (e.title, e.description) and abs(e.frame[1] + e.frame[3] / 2 - (msg.y or 0)) < 4), None)
        if hit is None or self.frames[-1].at > self.clock.now:
            return
        # only the picture shows it: a frame of five numbers in `moved` is this simulator's mark for "looks pressed"
        look = now.model_copy(update={"focused": P.FocusInfo(role=hit.role, frame=hit.frame), "moved": [[*hit.frame, 1.0]]})
        self.frames.append(Frame(self.clock.now + PRESSED_MS, look, self.frames[-1].ids))

    @staticmethod
    def _value(look: P.ActionResult, m: P.DriveAction | None) -> str | None:
        """The value of an action's target now. Calls: nothing."""
        if m is None:
            return None
        hits = [e for e in look.elements if e.role == m.role and m.label in (e.title, e.description)]
        return min(hits, key=lambda e: abs(e.frame[1] + e.frame[3] / 2 - (m.y or 0)) + abs(e.frame[0] + e.frame[2] / 2 - (m.x or 0))).value if hits else None

    def _met(self, msg: P.ActionRequest, b: Before) -> bool | None:
        """Is the expected effect there? None when none was named. Calls: ax, _value."""
        now, e = self.ax().look, msg.expect
        if e == "toggled":
            v = self._value(now, b.target)
            return v is not None and v != self._value(b.ax, b.target)
        if e == "chosen":
            return self._value(now, b.target) in ("1", "selected")
        if e == "focused":
            return now.focused is not None and now.focused.frame is not None and abs(now.focused.frame[1] + now.focused.frame[3] / 2 - (b.target.y or 0)) < 4
        if e == "text":
            want = "".join(msg.expect_text.split()).lower()
            return now.focused is not None and want in "".join(now.focused.value.split()).lower()
        if e == "menu":
            return any(x.role == "AXMenuItem" for x in now.elements)
        if e == "page":
            return now.window_title != b.ax.window_title
        return None

    def _signs(self, b: Before) -> list[str]:
        """What Accessibility has reported since the action. Calls: ax."""
        now, was = self.ax().look, b.ax
        asked = [n for n, differs in (("app", now.app.name != was.app.name), ("title", now.window_title != was.window_title),
                                      ("focus", _at(now) != _at(was) and not self._felt(b))) if differs]
        return asked if self.lag.mute else asked + [n for n, differs in (  # the first three are asked for, these are notifications
            ("value", sorted(e.value for e in now.elements) != sorted(e.value for e in was.elements)), ("layout", len(now.elements) != len(was.elements))) if differs]

    def _felt(self, b: Before) -> bool:
        """The keyboard went to the very thing that was clicked: it felt the click, no more. Calls: ax."""
        f = self.ax().look.focused
        return (b.target is not None and b.target.action in ("press", "click") and f is not None and bool(f.frame)
                and abs(f.frame[0] + f.frame[2] / 2 - (b.target.x or 0)) < 4 and abs(f.frame[1] + f.frame[3] / 2 - (b.target.y or 0)) < 4)

    def _wait(self, met, limits: Limits) -> str:
        """ScreenReader.wait: sample the screen until the judge can say how it went. Calls: Judge.add, Restless.seen."""
        b, judge, t0 = self.before, Judge(limits), self.clock.now
        last, spot = b.pixels, under([(b.target.x or 0), (b.target.y or 0), 0, 0]) if b.target else set()
        if b.target is not None:
            hit = min((e for e in b.ax.elements if e.role == b.target.role and b.target.label in (e.title, e.description, e.value)), default=None,
                      key=lambda e: abs(e.frame[1] + e.frame[3] / 2 - (b.target.y or 0)) + abs(e.frame[0] + e.frame[2] / 2 - (b.target.x or 0)))  # of ten "Archive", this one
            spot = under(hit.frame) if hit is not None else spot
        while True:
            self.clock.pass_(GRAB_MS)
            now, t = self.seen(), self.clock.now - t0
            moving = b.restless.seen(self._tiles(last, now.look) | ({-1} if self.lag.ticking else set()), t)
            diff = self._tiles(b.pixels, now.look) - b.restless.known
            last = now.look
            how = judge.add(Sample(t, len(diff - spot), bool(diff & spot) or self._felt(b), len(moving), tuple(self._signs(b)), now.loading, met()))
            if how is not None:
                self.reacted = self._signs(b) + (["picture"] if diff - spot else []) + (["target"] if diff & spot or self._felt(b) else [])
                return how
            self.clock.pass_(SAMPLE_MS)

    async def _look(self, msg: P.ActionRequest) -> P.ActionResult:
        """ScreenReader.look: after an action, wait for its effect; then read everything. Calls: _wait, _read."""
        t0, how = self.clock.now, ""
        if msg.after and self.before is not None and self.before.id == msg.after:
            how = self._wait(lambda: self._met(msg, self.before), Limits(rest=msg.expect == "page"))
        else:
            self.clock.pass_(GRAB_MS)
        return await self._read(msg, how, t0)

    async def _read(self, msg: P.ActionRequest, how: str, t0: float) -> P.ActionResult:
        """Everything on the screen now. If the picture changed and the elements are still the old ones, they are read
        again until they follow. Calls: read_ax."""
        b = self.before
        els, cut = self.read_ax()
        if how and how not in (NOTHING, CONFIRMED) and self._tiles(b.pixels, self.seen().look):
            end = self.clock.now + AX_BEHIND_MS
            while els == b.ax.elements and self.clock.now < end:
                self.clock.pass_(100)
                els, cut = self.read_ax()
        shown, ax = self.seen(), self.ax()
        self.waited.append((how, self.clock.now - t0))
        self._page().ids = dict(ax.ids)  # the ids drive.action presses are this look's
        out = ax.look.model_copy(update={"request_id": msg.request_id, "elements": els, "screen_text": shown.look.screen_text, "outcome": how, "cut": cut,
                                         "waited_ms": round(self.clock.now - t0), "signs": self.reacted if how else [], "moved": []})
        if msg.with_image:  # drawn as the app is now: by the time a picture is wanted, everything has long shown
            drawn = await self.inner.ask(msg)
            out.image, out.image_frame, out.moved = drawn.image, drawn.image_frame, drawn.moved
        return out

    async def _open(self, msg: P.ActionRequest) -> P.ActionResult:
        """QuickActions.open: open it, wait until it is in front and shows what was asked for. Calls: _wait, _read."""
        t0 = self.clock.now
        self._remember(msg.request_id, None, 0)
        res = await self.inner.ask(msg)
        if not res.ok:
            return res
        was = self.seen().look.app.name
        self._changed()
        if self.old:
            if res.app.name != was:  # it waited for the app to be in front with a window
                self.clock.now = max(self.clock.now, next(f.at for f in self.frames if f.look.app.name == res.app.name))
            return self._old_look(msg, 2500 if msg.target.startswith("http") else 1200)
        self.before.t0 = self.clock.now

        def there() -> bool:
            """The asked page or app is what the front window shows (its title or address says so), with something in it."""
            now = self.ax().look
            return (now.app.name, now.window_title) == (res.app.name, res.window_title) and any(e.role not in ("AXWebArea",) for e in now.elements)

        how = self._wait(there, Limits(react=5000, grace=2500, rest=res.app.name != was or msg.target.startswith("http")))
        return await self._read(msg, how, t0)

    # ---------------------------------------------------------------- as it was until 2026-12-22
    def _old_look(self, msg: P.ActionRequest, settle: float) -> P.ActionResult:
        """ScreenReader.look with settled(): two captures in a row that match end the wait, whether or not anything has
        reacted yet. Calls: seen, read_ax."""
        t0 = self.clock.now
        self.clock.pass_(GRAB_MS)
        shot = self.seen()
        while self.clock.now < t0 + settle:
            self.clock.pass_(SAMPLE_MS + GRAB_MS)
            nxt = self.seen()
            moved = len(tiles(shot.look, nxt.look)) / TILES
            shot = nxt
            if moved <= STILL:
                break
        els, _ = self.read_ax()
        ax = self.ax()
        self.waited.append(("", self.clock.now - t0))
        self._page().ids = dict(ax.ids)
        return ax.look.model_copy(update={"request_id": msg.request_id, "elements": els, "screen_text": shot.look.screen_text})


def _at(look: P.ActionResult) -> tuple | None:
    """Where the keyboard is. Calls: nothing."""
    return tuple(look.focused.frame or ()) if look.focused is not None else None
