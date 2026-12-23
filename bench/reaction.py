"""Did that do anything? The shell's waiting rules (shell/Clack/Core/Reaction.swift), again in Python for the simulators.

Both files must decide alike: protocol/fixtures/reaction_traces.json holds recorded samples with the right answer, and
brain/tests/test_lag.py and ClackTests/ReactionTests.swift play the same ones.

Calls: nothing. Needs: nothing. Used by: bench/lag.py, protocol/gen_fixtures.py, brain/tests/test_lag.py.
"""

from __future__ import annotations

from dataclasses import dataclass, field

CONFIRMED, CHANGED, LOADING, NOTHING = "confirmed", "changed", "loading", "nothing"
PAGE = {"title", "window", "app"}  # signs that another page or window came up


@dataclass
class Limits:
    """How long to wait, in ms since the action. Calls: nothing."""

    react: float = 2200.0  # nothing at all in this time: nothing happened
    quiet: float = 100.0  # no change for this long: it has settled
    page_quiet: float = 350.0  # the same after another page or window came up: those fill in piece by piece
    rest: bool = False  # the expected effect has to come to rest too (a page), not only be there (a switch)
    grace: float = 600.0  # it reacted, but not as expected: this much longer for the expected effect
    load: float = 8000.0  # still loading after this: say so
    most: float = 3500.0  # it reacted and never came to rest (counted from when it stopped loading)


@dataclass
class Sample:
    """The screen at one moment, compared with just before the action. Calls: nothing."""

    t: float  # ms since the wait began (right after the action; for a second look at the same one, since then)
    tiles: int = 0  # tiles that differ from before the action, away from the target, without what always moves
    near: bool = False  # the target itself looks different or took the keyboard: it felt the click, which is no effect yet
    moving: int = 0  # tiles that differ from the sample before, without what always moves
    signs: tuple[str, ...] = ()  # what Accessibility reported since the action: value, focus, title, window, menu, layout, app
    loading: bool = False  # the page says it is still loading
    met: bool | None = None  # the expected effect is there; None: none is known for this action


@dataclass
class Judge:
    """Takes samples until it can say how the action went. Calls: nothing."""

    limits: Limits = field(default_factory=Limits)
    first: float | None = None  # when something away from the target first differed
    last_move: float = 0.0
    told: int = 0  # signs seen so far
    loaded: float = 0.0  # when it last said it was loading

    def add(self, s: Sample) -> str | None:
        """None: keep waiting. The order matters: what is confirmed is never waited for."""
        lim = self.limits
        if s.met and not s.loading and not lim.rest:
            return CONFIRMED
        if s.moving > 0 or len(s.signs) > self.told or s.loading:
            self.last_move = s.t
        self.told = len(s.signs)
        if self.first is None and (s.tiles > 0 or s.signs):
            self.first = s.t
        if s.loading:
            self.loaded = s.t
            return LOADING if s.t >= lim.load else None
        quiet = s.t - self.last_move >= (lim.page_quiet if PAGE & set(s.signs) or s.met and lim.rest else lim.quiet)
        if s.met and quiet:
            return CONFIRMED
        if self.first is not None:
            if quiet and (s.met is None or s.t >= self.first + lim.grace):
                return CHANGED
            return (CONFIRMED if s.met else CHANGED) if s.t - self.loaded >= lim.most else None
        if s.t >= lim.react:
            return CHANGED if s.near else NOTHING
        return None


@dataclass
class Restless:
    """Tiles that move by themselves: a video, a spinner, a clock, a blinking caret. Not a reaction, and nothing to wait for.
    A tile is one once it has differed between samples for `long` ms without a rest of `rest` ms, or when it moved before
    the action was even done. Calls: nothing."""

    long: float = 700.0
    rest: float = 250.0
    since: dict[int, float] = field(default_factory=dict)  # tile -> when this run of changes began
    last: dict[int, float] = field(default_factory=dict)
    known: set[int] = field(default_factory=set)

    def before(self, changed: set[int]) -> None:
        """Tiles that differed between two looks before the action."""
        self.known |= changed

    def seen(self, changed: set[int], t: float) -> set[int]:
        """Tiles that differ from the last sample; returns those that count as movement."""
        for k in changed:
            if k not in self.last or t - self.last[k] > self.rest:
                self.since[k] = t
            self.last[k] = t
            if t - self.since[k] >= self.long:
                self.known.add(k)
        return changed - self.known
