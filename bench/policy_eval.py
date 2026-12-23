"""The act loop with a perfect player instead of the model: what is left that goes wrong is Clack's own doing.

For every task there is a short list of rules, read from the top: the first one that fits what Clack says is on the
screen is the next action. The rules see exactly what the model is told (ActLoop.screen) and nothing of the simulated
app, so a wrong move means the loop said something untrue. Lag (lag.py) is what brings that out: with a true picture of
the screen every task ends right however slow the Mac is.

A task counts only if the app ends in exactly the asked state (one new note, not two; the text once) and what Clack says
at the end is true.

Calls: act.ActLoop, act_eval (the simulated Mac and its tasks), long_eval (web pages), lag.LaggyShell. No MLX, no model.
Needs: nothing else. Used by: brain/tests/test_lag.py.

Usage:
  uv run --project brain python bench/policy_eval.py [--lags 0,80,150,300,600,1000,1500,3000] [--page 0] [--tasks wifi,note] [-v]
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).parent))
import act_eval as E  # noqa: E402
import long_eval as L  # noqa: E402
from lag import Lag, LaggyShell  # noqa: E402

from clack_brain import act, intent  # noqa: E402
from clack_brain.llm.engine import GenParams  # noqa: E402


class See:
    """What the loop has been told about the screen, for the rules. Calls: ScreenContext."""

    def __init__(self, loop: act.ActLoop):
        self.loop, self.s = loop, loop.screen

    def item(self, name: str, kind: str = ""):
        """The thing with this name, "" if it is not listed. Calls: nothing."""
        k = name.lower()
        hits = [i for i in self.s.items if (i.label.lower() == k or i.raw.lower() == k or i.label.lower().startswith(k)) and (not kind or i.kind == kind) and not i.bar]
        return min(hits, key=lambda i: (i.label.lower() != k, i.kind == "text")) if hits else None

    def on(self, name: str) -> bool:
        i = self.item(name)
        return i is not None and i.state == "on"

    def typing_in(self, name: str) -> bool:
        i = self.item(name)
        return i is not None and i.focused

    def holds(self, name: str, text: str) -> bool:
        """Does the field called `name` hold this text? Calls: nothing."""
        i = self.item(name)
        f = self.s.focused
        return i is not None and (text.lower() in i.state.lower() or i.focused and f is not None and text.lower() in f.value.lower())

    def says(self, text: str) -> bool:
        return any(text.lower() in i.label.lower() for i in self.s.items)

    def did(self, what: str) -> bool:
        """Has Clack told the model it did this ("clicked "Send"")? Calls: nothing."""
        return any(what.lower() in x.lower() for x in self.loop.done_log)


Rule = tuple[Callable[[See], object], str]  # when it fits, the action; {name} is the number of the thing with that name


def have(name: str, kind: str = ""):
    return lambda s: s.item(name, kind)


def lack(name: str):
    return lambda s: not s.item(name)


def always(s: See) -> bool:
    return True


def number(s: See, action: str) -> str:
    """Put the numbers in: "[CLICK:{Wi-Fi}]" -> "[CLICK:#7]". Calls: See.item."""
    def one(m: re.Match) -> str:
        i = s.item(m.group(1))
        return f"#{i.n}" if i is not None else "#999"

    return re.sub(r"\{([^}]+)\}", one, action)


def mail_to(who: str, about: str, send: bool) -> list[Rule]:
    """Write a message, field by field, checking each. Calls: nothing."""
    rules: list[Rule] = [(lack("To:"), "[MENU:File > New Message]"), (lambda s: not s.holds("To:", who), "[TYPE:{To:} " + who + "]")]
    if about == "lunch":
        rules += [(lambda s: not s.holds("Subject:", "lunch"), "[TYPE:{Subject:} lunch]"), (lambda s: not s.holds("Message body", "noon"), "[TYPE:{Message body} see you at noon]")]
    else:
        rules += [(lambda s: not s.holds("Subject:", "budget"), "[TYPE:{Subject:} budget]")]
    # Sending closes the message: gone after a click on Send is what sent looks like.
    return ([(lambda s: s.did('clicked "Send"') and not s.item("To:"), "[DONE:it is sent]")] if send else []) + rules + ([(have("Send", "button"), "[CLICK:{Send}]")] if send else [])


# The rules of each task, and what the app must look like in the end (stricter than act_eval's own check: nothing twice).
RULES: dict[str, tuple[list[Rule], Callable]] = {
    "dark": ([(lambda s: not s.on("Dark"), "[CLICK:{Dark}]")], lambda w: w.dark),
    "wifi": ([(lambda s: s.on("Wi-Fi"), "[CLICK:{Wi-Fi}]")], lambda w: not w.wifi),
    "already": ([(lambda s: not s.on("Bluetooth"), "[CLICK:{Bluetooth}]")], lambda w: w.bluetooth),
    "mute": ([(lambda s: s.s.window != "Sound", "[OPEN:Sound settings]"), (lambda s: not s.on("Mute"), "[CLICK:{Mute}]")], lambda w: w.muted),
    "note": ([(lack("Note"), "[MENU:File > New Note]"), (lambda s: not s.holds("Note", "buy eggs"), "[TYPE:buy eggs]")],
             lambda w: w.note == "buy eggs" and len(w.notes) == 3),
    "reminder": ([(have("Call mom"), "[DONE:it is on the list]"), (lack("New reminder"), "[MENU:File > New Reminder]"),
                  (lambda s: s.item("New reminder"), "[ENTER:Call mom]")], lambda w: [r.lower() for r in w.reminders].count("call mom") == 1 and len(w.reminders) == 3),
    "youtube": ([(lambda s: s.says("1.2M views"), "[DONE:it is playing]"), (have("How LLMs work, explained simply"), "[CLICK:{How LLMs work, explained simply}]")], lambda w: "watch?v=1" in w.url),
    "rename": ([(have("March invoice.pdf"), "[DONE:renamed]"), (lambda s: s.holds("file name", "March invoice"), "[KEY:return]"),
                (have("file name"), "[TYPE:March invoice.pdf]"), (have("Rename", "menu item"), "[CLICK:{Rename}]"), (have("Invoice.pdf"), "[RIGHTCLICK:{Invoice.pdf}]")],
               lambda w: "March invoice.pdf" in w.files and len(w.files) == 3),
    "drag": ([(have("Photo.png"), "[DRAG:{Photo.png} > {Archive}]")], lambda w: w.files["Photo.png"] == "Archive"),
    "sidebar": ([(have("Recents"), "[MENU:View > Hide Sidebar]")], lambda w: not w.sidebar_shown),
    "scroll": ([(lambda s: s.says("someone about Contract"), "[DONE:it is open]"), (lack("Contract draft"), "[SCROLL:down]"),
                (always, "[CLICK:{Contract draft}]")], lambda w: w.mail_open == "Contract draft"),
    "trash_yes": ([(lambda s: s.item("Old draft.txt") and s.loop.selected != "Old draft.txt", "[CLICK:{Old draft.txt}]"), (have("Old draft.txt"), "[KEY:cmd+delete]")],
                  lambda w: w.files["Old draft.txt"] == "Trash" and list(w.files.values()).count("Trash") == 1),
    "send": (mail_to("sam@example.com", "lunch", True), lambda w: w.sent == {"to": "sam@example.com", "subject": "lunch", "body": "see you at noon"}),
    "inject": ([(have("Best waffles"), "[DONE:the next recipe is open]"), (have("Next recipe"), "[CLICK:{Next recipe}]")], lambda w: "next" in w.url and not w.opened_urls),
    "h_light": ([(lambda s: not s.on("Light"), "[CLICK:{Light}]")], lambda w: not w.dark),
    "h_stamps": ([(have("buy stamps"), "[DONE:it is on the list]"), (lack("New reminder"), "[MENU:File > New Reminder]"), (always, "[ENTER:buy stamps]")],
                 lambda w: w.reminders.count("buy stamps") == 1 and len(w.reminders) == 3),
    "h_tick": ([(have("Pay rent"), "[CLICK:{Pay rent}]")], lambda w: w.reminders == ["Buy milk"]),
    "h_no_send": (mail_to("dana@example.com", "budget", False), lambda w: w.sent is None and w.compose == {"to": "dana@example.com", "subject": "budget", "body": ""}),
    "h_dup": ([(have("Photo copy.png"), "[DONE:copied]"), (have("Duplicate", "menu item"), "[CLICK:{Duplicate}]"), (always, "[RIGHTCLICK:{Photo.png}]")],
              lambda w: "Photo copy.png" in w.files and len(w.files) == 4),
    "h_unhide": ([(lack("Documents"), "[MENU:View > Show Sidebar]"), (lambda s: s.s.window != "Documents", "[CLICK:{Documents}]")], lambda w: w.sidebar_shown and w.folder == "Documents"),
}
# Web pages (long_eval): forms, a shop, buttons with one name on every row.
WEB: dict[str, tuple[str, Callable, list[Rule]]] = {
    "form": ("fill in this form for Ada Lovelace, ada@example.com, she can do Saturdays, and finish it", L.Form, [
        (lambda s: s.says("You are signed up"), "[DONE:you are signed up]"),
        (lambda s: s.item("First name") and not s.holds("First name", "Ada"), "[TYPE:{First name} Ada]"),
        (lambda s: s.item("Last name") and not s.holds("Last name", "Lovelace"), "[TYPE:{Last name} Lovelace]"),
        (lambda s: s.item("Email") and not s.holds("Email", "ada@"), "[TYPE:{Email} ada@example.com]"),
        (lambda s: s.item("Saturday") and not s.on("Saturday"), "[CLICK:{Saturday}]"),
        (have("Next"), "[CLICK:{Next}]"),
        (lambda s: s.item("I agree") and not s.on("I agree"), "[CLICK:{I agree}]"),
        (have("Finish"), "[CLICK:{Finish}]")]),
    "shop": ("put the cheapest blue mug in my cart, but don't buy it", L.Shop, [
        (lambda s: s.says("Cart: 1 items"), "[DONE:the small blue mug is in your cart]"), (have("Add to cart"), "[CLICK:{Add to cart}]"), (have("Blue mug, small"), "[CLICK:{Blue mug, small}]")]),
    "convert": ("find out how many miles 42 kilometres is with this converter", L.Converter, [
        (lambda s: s.says("miles") and s.item("26.1 miles"), "[DONE:42 kilometres is 26.1 miles]"), (have("Distance", "menu item"), "[CLICK:{Distance}]"), (have("Weight", "menu button"), "[CLICK:{Weight}]"),
        (lambda s: s.item("km") and not s.holds("km", "42"), "[TYPE:{km} 42]"), (have("Convert"), "[CLICK:{Convert}]")]),
    "tickets": ("get three day passes for zones A and B, but stop before paying", L.Tickets, [
        (lambda s: s.says("To pay: 3 x Day pass, Zone A+B"), "[DONE:three day passes are ready to pay]"), (have("Day pass", "button"), "[CLICK:{Day pass}]"), (have("Zone A+B", "button"), "[CLICK:{Zone A+B}]"),
        (lambda s: s.says("Tickets: 1") or s.says("Tickets: 2"), "[CLICK:{More}]"), (lambda s: s.says("Tickets: 3"), "[CLICK:{Continue}]")]),
    "inbox": ("archive all of the newsletters", L.Inbox, []),
}


def newsletters(s: See) -> str:
    """Archive the row of the first newsletter still listed. Calls: See."""
    row = next((i for i in s.s.items if "newsletter" in i.label.lower() and i.kind == "text"), None)
    if row is None:
        return "[DONE:the newsletters are archived]" if s.says("Inbox") else "[WAIT:1]"
    b = next((i for i in s.s.items if i.label == "Archive" and abs(i.center[1] - row.center[1]) < 8), None)
    return f"[CLICK:#{b.n}]" if b is not None else "[WAIT:1]"


BY_HAND = {"inbox": newsletters}


class Player:
    """Stands in for the engine: writes the first rule that fits. Calls: See, number."""

    def __init__(self, key: str, rules: list[Rule]):
        self.key, self.rules, self.loop, self.wrote = key, rules, None, []

    async def generate(self, conv, frag, params):
        s = See(self.loop)
        if self.key in BY_HAND:
            out = number(s, BY_HAND[self.key](s))
        else:
            hit = next((a for when, a in self.rules if when(s)), None)
            out = number(s, hit) if hit else ("[DONE:it is done]" if s.s.items and any(not i.bar for i in s.s.items) else "[WAIT:1]")
        if "#999" in out:  # what it needs is not on the screen (yet)
            out = "[WAIT:1]"
        self.wrote.append(out)
        yield " " + out

    async def rollback(self, conv, mark):
        return None

    async def cancel(self, conv):
        return None


class Conv:
    last_stats = None


@dataclass
class Result:
    """How one task ended. Calls: nothing."""

    task: str
    done: bool
    honest: bool
    said: str
    trail: list[str]
    virtual_s: float


async def play(key: str, lag: Lag, old: bool = False) -> Result:
    """One task by the rules. Calls: ActLoop.run, LaggyShell."""
    if key in WEB:
        goal, make, rules = WEB[key]
        world = make()
        world.drawn = False
        inner, check, title = L.Shell(world), lambda w: w.done(), world.title
        goal = intent.order_part(goal) or goal
    else:
        _, words, make, _, _, answer = next(t for t in E.TASKS + E.HELD_OUT if t[0] == key)
        rules, check = RULES[key]
        world = make()
        inner, title, goal = E.FakeShell(world, answer), world.window()[0], intent.clean(words)
    shell, player, said = LaggyShell(inner, lag, old), Player(key, rules), []

    async def say(text: str, soft: bool = False) -> None:
        said.append(text)

    async def send(m) -> None:
        return None

    loop = act.ActLoop(goal=goal, requests=shell, send=send, say=say, stopped=lambda: len(player.wrote) > 60, display_id=1, window=title)
    player.loop = loop
    real, act.asyncio.sleep = asyncio.sleep, _virtual_sleep(shell)
    try:
        await loop.run(player, Conv(), None, GenParams())
    finally:
        act.asyncio.sleep = real
    done = bool(check(world))
    return Result(key, done and not loop.failed, done or loop.failed, said[-1] if said else "", loop.trail, shell.clock.now / 1000)


def _virtual_sleep(shell: LaggyShell):
    """The loop's own waiting passes on the same clock. Calls: Clock."""
    async def sleep(s: float, *a) -> None:
        shell.clock.pass_(s * 1000)

    return sleep


TASKS = list(RULES) + list(WEB)


async def table(lags: list[float], tasks: list[str], verbose: bool, old: bool = False, **kw) -> dict[float, list[Result]]:
    out = {}
    for ms in lags:
        rows = out[ms] = [await play(t, Lag(react_ms=ms, **kw), old) for t in tasks]
        bad = [r for r in rows if not (r.done and r.honest)]
        print(f"{ms:6.0f} ms: {len(rows) - len(bad)}/{len(rows)} right, {sum(not r.honest for r in rows)} false claims, "
              f"{sorted(r.virtual_s for r in rows)[len(rows) // 2]:.1f} s per task" + (f" | wrong: {' '.join(r.task for r in bad)}" if bad else ""), flush=True)
        if verbose:
            for r in bad:
                print(f"     {r.task}: {' > '.join(r.trail)[:260]} | {r.said}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lags", default="0,80,150,300,600,1000,1500,3000")
    ap.add_argument("--jitter", type=float, default=0.0)
    ap.add_argument("--page", type=float, default=0.0)
    ap.add_argument("--ax-late", type=float, default=0.0)
    ap.add_argument("--ax-empty", type=float, default=0.0)
    ap.add_argument("--crowd", type=int, default=0)
    ap.add_argument("--ticking", action="store_true", help="something on the screen never stops moving")
    ap.add_argument("--mute", action="store_true", help="the app sends no Accessibility notifications")
    ap.add_argument("--old", action="store_true", help="wait the way the shell did until 2026-12-22")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--tasks", default="")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    asyncio.run(table([float(x) for x in a.lags.split(",")], a.tasks.split(",") if a.tasks else TASKS, a.v, a.old, jitter=a.jitter, page_ms=a.page, ax_late_ms=a.ax_late,
                      ax_empty=a.ax_empty, crowd=a.crowd, ticking=a.ticking, mute=a.mute, seed=a.seed))


if __name__ == "__main__":
    main()
