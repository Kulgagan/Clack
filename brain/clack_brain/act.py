"""The act loop: Clack does what was asked in the Mac's apps, one checked step at a time.

    words -> first step without the model when they say it (intent.first_step)
    then, until it is done: the screen as text (screen_context.py) -> the 9B picks one action -> guard.py asks the
    user if it cannot be undone -> the shell checks the target and does it (Control/DriveSession.swift) -> the shell
    looks again -> the 9B reads only what changed.

Three things keep it honest:
  - The model never says what it did. It only writes an action; what Clack says while working comes from what the
    shell reports it has done.
  - "Done" is checked: nothing was done yet, the last step changed nothing, or the switch it was about is still the
    wrong way round -> the model is told so and goes on. If it still insists, Clack says it could not confirm it.
  - A step that fails is told to the model as failed, with why. A "no" to a permission question ends the task.

It has its own conversation with a short system prompt, so it does not carry the talk prompt, the screenshot or the
chat: less to read at every step, and nothing to talk about. A long task is folded up (goal, what was done, the
screen now) when it gets long, so the model never loses the thread.

Calls: intent, guard, screen_context, protocol (ActionRequest, DriveAction, PermissionRequest), actions.ShellRequests,
    the talk engine (open_conversation, mark, rollback, generate), turn.TurnOrchestrator (speech, send).
Needs: a connected shell with Accessibility and Screen Recording; actions.enabled.
Used by: turn.TurnOrchestrator (_act), bench/act_eval.py.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from . import guard, intent
from .actions import tool_message
from . import protocol as P
from .llm.engine import ChatMessage, Fragment, GenerationCancelled, GenParams
from .parse.tags import Tag, TagParser
from .screen_context import FIELDS, Item, ScreenContext

if TYPE_CHECKING:
    from .actions import ShellRequests

log = logging.getLogger(__name__)

PREFIX = "Action:"  # every reply of the model starts with this, so it acts instead of explaining
MAX_STEPS = 30
STUCK = 3  # actions in a row that change nothing: say so to the model; twice that: stop
FOLD_TOKENS = 6000  # the task's own tokens before it is folded up (the context is 16K)
_FILE_NAME = re.compile(r"[\w-]+(?: [\w-]+)?\.(?:pdf|docx?|xlsx?|pptx?|txt|md|csv|png|jpe?g|gif|heic|mov|mp[34]|zip|dmg|pages|numbers|key)\b", re.IGNORECASE)
_JUST_A_SWITCH = re.compile(r"^(?:please )?(?:turn|switch|enable|disable)\b(?:(?!\b(?:and|then)\b).)*$", re.IGNORECASE)
STEP_TAGS = {"OPEN", "CLICK", "DOUBLECLICK", "RIGHTCLICK", "DRAG", "SCROLL", "TYPE", "ENTER", "KEY", "MENU", "FIND", "WAIT", "DONE", "ASK", "FAIL"}
PROMPT = (Path(__file__).parent / "prompt" / "act_prompt.md").read_text().strip()
ASK_TIMEOUT_S = 90.0  # a permission question nobody answers is a no
# How long a look may wait for the screen to react and then stop moving (ms). It ends as soon as it has.
SETTLE = {"CLICK": 900, "DOUBLECLICK": 1500, "RIGHTCLICK": 700, "DRAG": 700, "SCROLL": 350, "TYPE": 350, "ENTER": 2200, "KEY": 900, "MENU": 1000}
SCROLL_KEYS = {"top": "cmd+up", "bottom": "cmd+down"}


@dataclass
class Outcome:
    """What one step did, for the model and for checking "done". Calls: nothing."""

    text: str
    ok: bool = True
    changed: bool = True
    say: str = ""  # what Clack says about it


@dataclass
class ActLoop:
    """One task. run() does it; say, send and stopped connect it to the turn.

    Calls: see the module docstring. Needs: the shell round trips, an engine conversation opened with PROMPT, and
    the callbacks: say(text, soft=False) speaks a line (soft: only if nothing else is waiting to be said), send(msg) sends to the shell, stopped() is true once the user took over.
    """

    goal: str
    requests: "ShellRequests"
    send: Callable[[P.Msg], Awaitable[None]]
    say: Callable[..., Awaitable[None]]
    stopped: Callable[[], bool]
    turn_id: str = ""
    display_id: int | None = None
    window: str = ""  # the front window's title as the user asked (which site they are on)
    recent: str = ""  # the last exchange, for "that one" and "do it again"
    pointed: tuple[float, float, float, float] | None = None  # what they circled or pointed at, in display points
    screen: ScreenContext = field(default_factory=ScreenContext)
    done_log: list[str] = field(default_factory=list)
    steps: int = 0
    worked: int = 0  # steps that visibly did something
    driving: bool = False
    typed: str = ""  # typed and not entered yet
    typed_into: int = 0  # the one-line field that went into: the next text belongs in another one
    allowed: set[str] = field(default_factory=set)  # kinds of risk allowed for this task
    asked: str = ""  # the question it ended with ([ASK])
    declined: bool = False  # the user said no to a permission question
    selected: str = ""  # what was clicked last: what Delete would delete
    failed: bool = False
    trail: list[str] = field(default_factory=list)
    times: list[float] = field(default_factory=list)  # model seconds per step
    asking: str = ""  # the permission request open now

    # ------------------------------------------------------------------ the loop
    async def run(self, eng, conv, base, params: GenParams) -> str:
        """Do the task and return the last thing said (already spoken). Calls: _first, _next, _step, _judge.
        Needs: eng and conv with the system prompt read, and base, the mark at its end."""
        self.screen.goal = self.goal
        last: Outcome | None = None
        try:
            first = intent.first_step(self.goal, self.window)
            await self.say(f"On it. {first.say}" if first is not None else "On it.")
            if first is not None:
                last = await self._open(first.target, first.app)
                self._log("OPEN", first.target, last)
                if self.stopped():
                    return ""
                if last.ok and not first.rest:
                    return first.say  # that was all of it, and it is said ("On it. Opening krillion.io.")
                if not last.ok:  # "open Photoshop and ..." without Photoshop: nothing else will do
                    return await self._end(last.say, failed=True)
            if last is None or not self.screen.items:
                await self._look(menus=True)
                name = _FILE_NAME.search(self.goal)
                if name and self.screen.app != "Finder" and not self.screen.shows(name.group(0)):
                    last = await self._open("Finder")  # files live there; the model looked through the open app's menus first
                    self._log("OPEN", "Finder", last)
            done = await self._switch()
            if done:
                return done
            if self.stopped():
                return ""
            await eng.rollback(conv, base)
            frag = self._start(last)
            read = 0
            doubts = 0
            silent = 0
            said_last = ""
            stuck = 0  # actions in a row that changed nothing
            while self.steps < MAX_STEPS and not self.stopped():
                t0 = time.monotonic()
                name, arg, wrote = await self._next(eng, conv, frag, params)
                self.times.append(round(time.monotonic() - t0, 2))
                if self.stopped():
                    return ""
                stats = conv.last_stats
                read += (stats.prefill_tokens_new + stats.gen_tokens) if stats is not None else 0
                if not name:
                    silent += 1
                    if silent > 2:
                        return await self._end("Sorry, I got stuck on that one.", failed=True)
                    result = "That was not an action. Write exactly one action from the list."
                elif name == "DONE":
                    doubt = self._judge(arg, last)
                    if doubt is None:
                        return await self._end(arg)
                    doubts += 1
                    if doubts > 2:
                        if not self.worked:
                            return await self._end("Sorry, I couldn't do that.", failed=True)
                        return await self._end("I tried, but I can't confirm it worked. Have a look.", failed=True)
                    result = doubt
                elif name == "FAIL":
                    if not self.worked and not doubts:  # giving up before trying
                        doubts += 1
                        result = "You have not tried anything yet. You can open any app and use it. Take the first step."
                    else:
                        return await self._end(self._sentence(arg) or "Sorry, I couldn't do that.", failed=True)
                elif name == "ASK":
                    self.asked = self._sentence(arg) or "What would you like me to do?"
                    return await self._end(self.asked)
                else:
                    if self.trail[-2:] == [f"{name}:{arg}"] * 2 and not (last and last.changed):
                        last = Outcome("You did exactly this twice and nothing changed. Do something else.", ok=False, changed=False)
                    else:
                        last = await self._step(name, arg)
                    if self.stopped():
                        return ""
                    if self.declined:  # a no is a no: not the same thing by another way
                        return await self._end("Okay, I won't." if not self.worked else "Okay, I'll leave it there.", failed=True)
                    if last.say and last.say != said_last:
                        await self.say(last.say, soft=last.ok)
                        said_last = last.say
                    self._log(name, arg, last)
                    result = last.text
                    stuck = 0 if last.changed or name == "FIND" and stuck < STUCK - 1 else stuck + 1
                    if stuck >= STUCK * 2:
                        return await self._end("I got stuck: nothing I try there changes anything." if not self.worked
                                               else "I got partway, then I got stuck. Have a look.", failed=True)
                    if stuck and stuck % STUCK == 0:
                        result += (f"\n{stuck} actions in a row changed nothing. Doing them again will not help. Click something from the "
                                   "list, use a menu, or FAIL with the reason.")
                if read > FOLD_TOKENS:  # start over from the goal, what was done and the screen now
                    log.info("act: folding the task after %d tokens", read)
                    await eng.rollback(conv, base)
                    frag, read = self._start(last), 0
                else:
                    # As a tool response: Qwen's template then renders the earlier steps exactly as they were read, so
                    # only this result is new (as a plain user message all of the task was read again at every step).
                    frag = Fragment(messages=[ChatMessage("assistant", wrote), tool_message(f"{result}\nGoal: {self.goal}")])
            if self.stopped():
                return ""
            return await self._end("That's taking me too many steps, so I stopped. It's partly done.", failed=True)
        except GenerationCancelled:
            return ""
        finally:
            await self.stop_driving()

    async def _switch(self) -> str:
        """"Turn off Wi-Fi" with that switch in view needs no model: leave it if it is right, else click it and check.
        Returns what was said, "" when this is not such a goal (or the click did not do it, and the model goes on).
        A model asked to "turn on Bluetooth" when it was on switched it off and on again. Calls: _step, _end."""
        if not _JUST_A_SWITCH.match(self.goal):
            return ""
        hit = self.screen.switch_for(self.goal)
        if hit is None:
            return ""
        item, want = hit
        what = f"{item.label} mode" if item.kind == "option" and re.search(r"\bmode\b", self.goal, re.IGNORECASE) else item.label
        if item.state == want:
            return await self._end(f"{what} is already {want}.")
        if item.kind == "option" and want == "off":  # one of several: choosing another is what turns it off
            return ""
        out = await self._step("CLICK", f"#{item.n}")
        self._log("CLICK", f"#{item.n}", out)
        now = self.screen.switch_for(self.goal)
        if self.stopped() or not out.ok or now is None or now[0].state != want:
            return ""
        return await self._end(f"{what} is {want}.")

    def _start(self, last: Outcome | None) -> Fragment:
        """The first message: goal, what was said just before, what is already done, the screen.
        Calls: ScreenContext.full. Needs: a look at the screen."""
        out = [f"Goal: {self.goal}"]
        if self.recent:
            out.append(f"Said just before: {self.recent}")
        if self.done_log:
            out.append("Done so far: " + "; ".join(self.done_log[-12:]) + ".")
        if last is not None and not last.ok:
            out.append(last.text.split("\n", 1)[0])
        hit = self._pointed_at()
        if hit is not None:
            out.append(f"The user is pointing at #{hit.n} \"{hit.label}\".")
        return Fragment(messages=[ChatMessage("user", "\n".join(out) + "\n" + self.screen.full())])

    def _pointed_at(self) -> Item | None:
        """What "this" is: the thing they circled or pointed at while asking. Calls: nothing."""
        if self.pointed is None or not re.search(r"\b(?:this|that|these|it|here|there)\b", self.goal, re.IGNORECASE):
            return None
        cx, cy = (self.pointed[0] + self.pointed[2]) / 2, (self.pointed[1] + self.pointed[3]) / 2
        near = [(abs(i.center[0] - cx) + abs(i.center[1] - cy), i.n, i) for i in self.screen.items if i.label]
        return min(near)[2] if near and min(near)[0] < 160 else None

    async def _next(self, eng, conv, frag: Fragment, params: GenParams) -> tuple[str, str, str]:
        """The model's next action: (tag, argument, what it wrote). Generation stops at the first tag.
        Calls: engine.generate, TagParser."""
        parser, out = TagParser(), ""
        stream = eng.generate(conv, frag, params)
        try:
            async for piece in stream:
                out += piece
                for ev in parser.feed(piece):
                    if isinstance(ev, Tag) and ev.name in STEP_TAGS:
                        cut = out.rfind(ev.raw)
                        return ev.name, ev.args.strip(), PREFIX + out[: cut + len(ev.raw)]
                if self.stopped():
                    break
        finally:
            await stream.aclose()
        return "", "", PREFIX + (out.strip()[:200] and " " + out.strip()[:200])

    # ------------------------------------------------------------------ honest endings
    def _judge(self, text: str, last: Outcome | None) -> str | None:
        """Is "done" true, as far as the screen can tell? None if so, else what to tell the model.
        Calls: ScreenContext.switch_state."""
        already = re.search(r"\balready\b", text, re.IGNORECASE)
        wrong = self.screen.switch_state(self.goal)
        if wrong is not None:
            return f'Not done: {wrong[0].line()} is still {wrong[0].state}, and the goal needs it {wrong[1]}.'
        if last is not None and not last.ok:
            return "Not done: the last action failed, so the goal is not reached yet. Try another way, or FAIL with the reason."
        if not self.worked and not already:
            return "Not done: nothing has been done yet. Take the first step."
        if last is not None and not last.changed and not already:
            return "Your last action changed nothing on the screen. If the goal is visibly reached, say which thing shows it; otherwise try another way."
        return None

    async def _end(self, text: str, failed: bool = False) -> str:
        """Say the last sentence. Calls: say."""
        self.failed = failed
        text = self._sentence(text) or "Done."
        await self.say(text)
        return text

    @staticmethod
    def _sentence(text: str) -> str:
        """An argument as a spoken sentence. Calls: nothing."""
        t = re.sub(r"\s*#\d+\b", "", text).strip().strip("\"“”")
        return (t[0].upper() + t[1:] + ("" if t[-1] in ".!?" else ".")) if t else ""

    def _log(self, name: str, arg: str, out: Outcome) -> None:
        """Remember a step: for folding the task up, for "is it done?", and for the turn's record. Calls: nothing."""
        self.trail.append(f"{name}:{arg}")
        if name in ("FIND", "WAIT"):
            return
        self.steps += 1
        if out.ok and out.changed:
            self.worked += 1
        head = out.text.split("\n", 1)[0].rstrip(".")
        self.done_log.append(head[0].lower() + head[1:] if head else name)

    # ------------------------------------------------------------------ one step
    async def _look(self, settle_ms: int = 0, menus: bool = False) -> bool:
        """Look at the screen now. False if the shell could not. Calls: ShellRequests.ask, ScreenContext.look."""
        res = await self.requests.ask(P.ActionRequest(
            request_id=_id("look"), kind="controls", display_id=self.display_id, with_text=True, settle_ms=settle_ms,
            with_menus=menus), timeout=6 + settle_ms / 1000)
        if res.ok:
            self.screen.look(res)
        return res.ok

    async def _open(self, target: str, app: str = "") -> Outcome:
        """Open an app, a website or a settings page; the shell answers with a look at it. Calls: ShellRequests.ask."""
        res = await self.requests.ask(P.ActionRequest(request_id=_id("open"), kind="open", target=target, with_app=app,
                                                      display_id=self.display_id, with_menus=True), timeout=15)
        name = target if not target.startswith("http") else re.sub(r"^https?://(?:www\.)?([^/?]+).*", r"\1", target)
        if not res.ok:
            why = "there is no app called that" if res.error == "not_found" else (res.error or "it did not open")
            return Outcome(f"Could not open {name}: {why}.", ok=False, changed=False,
                           say=f"I couldn't find an app called {name}." if res.error == "not_found" else f"I couldn't open {name}.")
        self.screen.look(res)
        return Outcome(f"Opened {name}.\n{self.screen.full()}", say="")

    async def _step(self, name: str, arg: str) -> Outcome:
        """Do one action: find its target, ask first if it cannot be undone, do it, look again.
        Calls: guard.step_risk, _permit, _drive, _look. Needs: a look at the screen."""
        s = self.screen
        if name == "ENTER" and not arg:
            name, arg = "KEY", "return"
        if name == "FIND":
            return Outcome(s.search(arg), changed=False)
        if name == "WAIT":
            m = re.search(r"\d+(?:\.\d+)?", arg)
            await asyncio.sleep(min(5.0, float(m.group(0)) if m else 1.0))
            await self._look(settle_ms=1000)
            return Outcome("Waited. " + s.changes(), changed=s.changed)
        item = to = None
        direction = ""
        if name in ("CLICK", "DOUBLECLICK", "RIGHTCLICK"):
            item = s.find(arg)
        elif name == "DRAG":
            a, sep, b = arg.partition(">")
            item, to = s.find(a), s.find(b)
            if not sep or to is None:
                return Outcome(f"There is no {b.strip() or 'place to drop it'} on this screen. Write [DRAG:#a > #b].", ok=False, changed=False)
        elif name == "SCROLL":
            m = re.search(r"\b(down|up|left|right|top|bottom)\b", arg.lower())
            direction = m.group(1) if m else "down"
            item = s.find(m.string[: m.start()]) if m and "#" in arg else (s.find(arg) if "#" in arg else None)
        elif name == "TYPE" and re.match(r"^#\d+\s*[:|,]?\s+\S", arg):  # "[TYPE:#4 buy eggs]": the field, then the text
            num, arg = re.match(r"^(#\d+)\s*[:|,]?\s+(.*)$", arg).groups()
            f = s.find(num)
            if f is not None and f.kind in FIELDS and not f.focused:
                await self._drive(P.DriveAction(request_id="", action="click", **self._aim(f)))
        if item is None and name in ("CLICK", "DOUBLECLICK", "RIGHTCLICK", "DRAG"):
            return Outcome(f"There is no {arg.split('>')[0].strip()} on this screen now. Use a number from the newest list, or FIND it.", ok=False, changed=False)
        sw = s.switch_for(self.goal)
        if name == "CLICK" and sw is not None and item is sw[0] and item.state == sw[1]:
            return Outcome(f"{item.line()} is already how the user wants it, so it was not clicked.", changed=False)
        if item is not None and item.state == "greyed out" and name == "CLICK":
            return Outcome(f'"{item.label}" is greyed out, so clicking it does nothing.', ok=False, changed=False)

        if name == "MENU":
            path = s.menu(arg)
            if path is None:
                return Outcome(f'There is no menu command "{arg}" here. ' + s.search(arg.split(">")[-1]), ok=False, changed=False)
            arg = path
        arg = " ".join(arg.split("\n")) if name in ("TYPE", "ENTER") else arg
        scene = guard.Scene(app=s.app, bundle=s.bundle, window=s.window, goal=self.goal, typed=self.typed,
                            field_text=(s.focused.value if s.focused else ""), in_field=s.in_field, search_field=s.search_field, selected=self.selected,
                            labels=[i.label for i in s.items if i.kind == "button"])
        risk = guard.step_risk(name, arg, item, to, scene)
        if risk is not None and not guard.asked_for(risk, self.goal):
            return Outcome(f"Not done: the user did not ask to {({'delete': 'delete anything', 'money': 'spend money'}.get(risk.kind, 'send it'))}. "
                           "Go back to the goal; if it cannot be reached, say FAIL with why.", ok=False, changed=False)
        if risk is not None and risk.kind == "delete" and name in ("KEY", "MENU") and not self.selected and not re.search(r"\bempty\b|\ball\b", arg, re.IGNORECASE):
            # Asking "delete what is selected?" with nothing selected is a question nobody can answer.
            return Outcome("Nothing is selected yet. Click the thing to delete first.", ok=False, changed=False)
        if risk is not None and not await self._permit(risk):
            if self.stopped():
                return Outcome("Stopped.", ok=False, changed=False)
            self.declined = True
            return Outcome("The user said no to that.", ok=False, changed=False)
        if name == "OPEN":
            return await self._open(arg)

        said = f'"{item.label}"' if item is not None and not item.unnamed else "it"
        say = ""
        if name in ("CLICK", "DOUBLECLICK", "RIGHTCLICK"):
            action = {"CLICK": "press" if item.ax_id is not None else "click", "DOUBLECLICK": "double_click", "RIGHTCLICK": "right_click"}[name]
            res = await self._drive(P.DriveAction(request_id="", action=action, **self._aim(item)))
            self.selected = item.label if res.ok and not item.unnamed else self.selected
            did = {"CLICK": "Clicked", "DOUBLECLICK": "Double-clicked", "RIGHTCLICK": "Right-clicked"}[name] + f" {said}"
            say = f"{item.label.rstrip(' .,:;!?…')}." if name == "CLICK" and not item.unnamed and item.kind not in FIELDS and len(item.label) < 40 else ""
        elif name == "DRAG":
            b = self._aim(to)
            res = await self._drive(P.DriveAction(request_id="", action="drag", **self._aim(item), to_x=b["x"], to_y=b["y"],
                                                  to_ax_id=b.get("ax_id"), to_role=b["role"], to_label=b["label"]))
            did = f'Dragged {said} to "{to.label}"'
        elif name == "SCROLL":
            res, did = await self._scroll(direction, item), f"Scrolled {direction}"
        elif name in ("TYPE", "ENTER"):
            here = next((i for i in s.items if i.focused), None)
            if name == "TYPE" and here is not None and here.kind == "field" and here.n == self.typed_into:
                return Outcome(f"You already typed into {here.line()}. For the next one press [KEY:tab] or click its field first.", ok=False, changed=False)
            if s.focused is not None and s.focused.secure:
                return Outcome("That is a password field. Only the user types passwords. ASK them to do it.", ok=False, changed=False)
            res = await self._drive(P.DriveAction(request_id="", action="type_text", text=arg))
            did = f'Typed "{arg[:80]}"'
            self.typed = arg if res.ok else self.typed
            self.typed_into = here.n if res.ok and here is not None else 0
            if name == "ENTER" and res.ok:
                res = await self._drive(P.DriveAction(request_id="", action="key", combo="return"))
                did += " and pressed return"
                self.typed = ""
        elif name == "MENU":
            path = re.sub(r"\s*\((?:cmd|ctrl|option|shift)\+[^)]*\)\s*$", "", arg)
            res = await self._drive(P.DriveAction(request_id="", action="menu", path=path))
            did = f"Chose {path}"
            say = f"{path.split('>')[-1].strip().rstrip('.…')}."
        else:  # KEY
            combo = guard.combo_key(arg)
            res = await self._drive(P.DriveAction(request_id="", action="key", combo=combo))
            did = f"Pressed {combo}"
            self.typed_into = 0 if combo in ("cmd+a", "tab", "cmd+z") else self.typed_into
            if combo in ("return", "escape"):
                self.typed = ""
        if self.stopped():
            return Outcome("Stopped.", ok=False, changed=False)
        if not res.ok:
            why = res.error or "it did not work"
            if name in ("TYPE", "ENTER"):
                fields = [i.line() for i in s.items if i.kind in FIELDS][:6]
                why += ". Click one of these first: " + "; ".join(fields) if fields else ". There is no text field on this screen"
            await self._look(settle_ms=300)
            return Outcome(f"{did.replace('Clicked', 'Could not click').replace('Typed', 'Could not type')}: {why}. {s.changes()}"
                           if not did.startswith(("Scrolled", "Pressed", "Chose", "Dragged", "Double", "Right"))
                           else f"That did not work ({did.lower()}): {why}. {s.changes()}", ok=False, changed=False)
        await self._look(settle_ms=SETTLE.get(name, 600))
        text, changed = f"{did}. {s.changes()}", s.changed
        if name == "TYPE" and not s.shows(arg):
            text += "\nThe text does not show on the screen, so it may not have gone in. Click the right field and type again."
            changed = False
        elif not changed and item is not None and item.state in ("on", "off") and name == "CLICK":
            text += " It may need another way: a menu, or the keyboard."
        elif not changed and name == "KEY" and "+" in arg:
            text += f" {arg} does nothing here."
        return Outcome(text, changed=changed, say=say)

    def _aim(self, i: Item) -> dict[str, Any]:
        """A target as the shell needs it to find it again. Calls: nothing."""
        x, y = i.center
        return {"display_id": self.screen.display_id, "x": x, "y": y, "ax_id": i.ax_id, "role": i.role, "label": i.raw}

    async def _scroll(self, direction: str, item: Item | None) -> P.DriveResult:
        """Scroll most of a page (or of the list an item is in). Calls: _drive."""
        s = self.screen
        if direction in SCROLL_KEYS and item is None and not s.in_field:
            return await self._drive(P.DriveAction(request_id="", action="key", combo=SCROLL_KEYS[direction]))
        w = s.window_frame or [0, 0, 1200, 800]
        far = 6.0 if direction in ("top", "bottom") else 0.7
        dx = {"left": 1, "right": -1}.get(direction, 0) * far * w[2]
        dy = {"up": 1, "top": 1, "down": -1, "bottom": -1}.get(direction, 0) * far * w[3]
        aim = self._aim(item) if item is not None else {"display_id": s.display_id, "x": w[0] + w[2] * 0.55, "y": w[1] + w[3] * 0.55}
        return await self._drive(P.DriveAction(request_id="", action="scroll", dx=dx, dy=dy, **aim))

    async def _drive(self, msg: P.DriveAction) -> P.DriveResult:
        """One action in the shell, with the brake armed (moving the mouse or Esc stops everything).
        Calls: send(DriveSessionMsg), ShellRequests.ask."""
        if not self.driving:
            self.driving = True
            await self.send(P.DriveSessionMsg(active=True, job_id=self.turn_id))
        msg.request_id = _id("drv")
        msg.pid = self.screen.pid or None
        return await self.requests.ask(msg, timeout=12 + len(msg.text or "") * 0.02)

    async def _permit(self, risk: guard.Risk) -> bool:
        """Ask the user before something that cannot be undone. True if they allowed it. Nobody answering is a no.
        Calls: say, ShellRequests.ask(PermissionRequest)."""
        about = f"{risk.kind}:{self.selected}" if self.selected else ""
        if (risk.allow_task and risk.kind in self.allowed) or about in self.allowed:
            return True
        self.asking = _id("perm")
        await self.say(f"{risk.title} I need your okay.")
        try:
            res = await self.requests.ask(P.PermissionRequest(request_id=self.asking, title=risk.title, detail=risk.detail,
                                                              allow_always=risk.allow_task), timeout=ASK_TIMEOUT_S)
        finally:
            await self.send(P.PermissionDismiss(request_id=self.asking))
            self.asking = ""
        log.info("act: asked about %s, answer %s", risk.kind, res.decision)
        if res.decision == "always" and risk.allow_task:
            self.allowed.add(risk.kind)
        if res.decision in ("once", "always") and about and risk.kind == "delete":
            self.allowed.add(about)  # they said yes to deleting this very thing: another way to do it needs no second yes
        return res.decision in ("once", "always")

    async def stop_driving(self) -> None:
        """The task is over: the mouse is just the user's again. Calls: send(DriveSessionMsg)."""
        if self.driving:
            self.driving = False
            await self.send(P.DriveSessionMsg(active=False, job_id=self.turn_id))


def _id(kind: str) -> str:
    """A fresh request id. Calls: uuid."""
    return f"{kind}_{uuid.uuid4().hex[:8]}"


def act_params(sampling: dict) -> GenParams:
    """Sampling for picking actions: always the best one (a choice, not prose: at 0.2 "the first video" was sometimes the
    second), no penalty for repeating "[CLICK:#".
    Calls: GenParams.from_sampling."""
    return GenParams.from_sampling(sampling, max_tokens=400, temperature=0.0, presence_penalty=0.0, answer_prefix=PREFIX)
