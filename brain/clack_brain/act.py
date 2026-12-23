"""The act loop: Clack does what was asked in the Mac's apps, one checked step at a time.

    words -> first step without the model when they say it (intent.first_step)
    then, until it is done: the screen as text (screen_context.py) -> the 9B picks one action -> guard.py asks the
    user if it cannot be undone -> the shell checks the target and does it (Control/DriveSession.swift) -> the shell
    looks again -> the 9B reads only what changed.

Three things keep it honest:
  - The model never says what it did. It only writes an action; what Clack says while working comes from what the
    shell reports it has done.
  - "Done" is checked: nothing was done yet, the last step changed nothing, or the switch it was about is still the
    wrong way round -> the model is told so and goes on. If it still insists, Clack says it could not confirm it. A goal with
    several parts is gone through once more, part by part. When the screen shows plainly that the goal is reached, code says so (_met).
  - A step that fails is told to the model as failed, with why. A "no" to a permission question ends the task.

It acts first. Every task starts from the text of the screen; one reply can carry several safe actions (a whole form), each
checked, stopping at the first surprise. Only when there is a reason does it get the second gear: a picture of the window, a plan in the
model's own words and a thought before each action. Reasons: the goal is about something only a picture shows (intent.needs_eyes),
nothing on the screen can be read, or it is stuck (_watch). No site or app is described in code.
The plan ends in a short list of steps. The model starts each thought with the step it is on, and every message carries
that back in a line or two (_progress): where it is, what is finished, what is left, how it is going, what it noted.
Steps left are named when "done" is checked, and the action limit counts from the last step reached, not from the start.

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
import dataclasses
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote_plus
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from PIL import ImageDraw

from . import guard, intent, routines, words
from .actions import permission, tool_message
from . import protocol as P
from .llm.engine import ChatMessage, Fragment, GenerationCancelled, GenParams, ImagePart, TextPart
from .llm.guide import FREE, Guide
from .parse.tags import Tag, TagParser
from .proof import ACTS_ON, FILE_NAME, Proof, words_of
from .screen_context import FIELDS, Item, ScreenContext, goal_words
from .vision import shapes
from .vision.images import decode_jpeg_b64

if TYPE_CHECKING:
    from .actions import ShellRequests

log = logging.getLogger(__name__)

PREFIX = "Action:"  # every reply of the model starts with this, so it acts instead of explaining
PLAN, THINK = "Plan:", "Thought:"  # the same in the deep gear: a plan first, then a thought before each action
STEP = "Step"  # a thought once there is a list of steps: the model goes on with " 2 of 4: ...", so it says where it is
# After an action that did nothing, the thought starts by saying so. Otherwise the 9B wrote its last thought again, word for word, and did the same thing.
NO_EFFECT = "Thought: That changed nothing, so"
WORK_OUT = "Thought: The answers so far say:"  # not the step again: reading them is the work
LOOK_UP = "Action: [WORDS:"  # after working out a word: the look-up itself, not another try at thinking one up
CHECK = "Thought: The screen now shows"  # before "done": what is there, not what was planned
MAX_STEPS = 30
MAX_STEPS_DEEP = 70  # since the last step of the plan that was reached
MAX_STEPS_ALL = 250  # whatever happens
MAX_NOTES = 12
IN_HEAD = ("NOTE", "WORDS", "LOOK", "FIND")  # replies that do nothing on the Mac
MAX_LOOKS = 24  # pictures per task (3 to 4 s each)
_ASK_PLAN = ("The picture is the window now. This may take several steps, so first write, in 2 or 3 short sentences: what this screen is and how it is "
             "used (clicking things, typing in a field, or pressing keys on it), what you will do, and what the screen will show when it is done. Then the first action. "
             "If something is in the way (a pop-up, a cookie or newsletter notice), close it first. Use the numbers in the list, and for things "
             "without a name the yellow number drawn on them in the picture. [CLICK:x,y] is only for what has neither. "
             "Write it like this: the sentences, then the steps still to do as a list, 1. ... 2. ... (one line, at most 6, only what the goal asks for, "
             "each one something the screen will show), then the first action.")
_ASK_REPLAN = "The picture is the window now. In 1 or 2 short sentences: what did you get wrong about how this works, and what will you do instead? If your list of steps was wrong, write the steps still to do again, 1. ... 2. ... Then the action. If the screen shows the goal is reached already, the action is DONE."
CHAIN = 8  # actions one reply may carry
_TICKS_IT = re.compile(r"\b(?:tick|check|mark|cross)\w* (?:it|that|them|both)\b|\bas (?:done|finished)\b", re.IGNORECASE)  # "add it and tick it off"
_PASSWORD = re.compile(r"\b(?:pass ?(?:word|code|phrase|key)|pin|kennwort|passwort|mot de passe|contraseña|senha|cv[cv]|security code)\b", re.IGNORECASE)
# "Open my note about the garden", there is none: it made one and typed "garden" into it.
_MAKES_ONE = re.compile(r"(?:new|create|add)\b", re.IGNORECASE)
_EXISTS = re.compile(r"^(?:please )?(?:open|show|find|read|delete|remove|edit|change|rename|update|go to|pull up|bring up|check|close|archive|play|switch|get rid of)\b(?!.*\b(?:new|another|add|create|make)\b)", re.IGNORECASE)
# To "stop before paying" it went to the payment page and pressed Cancel, which emptied what it had chosen.
_TAKES_BACK = re.compile(r"\b(?:cancel|discard|start over|start again|clear all|reset)\b", re.IGNORECASE)
DETAILS = 7  # words that matter in a goal, from which on it is compared with the whole screen before "done"
SAFE = {"checkbox", "switch", "option", *FIELDS}  # what can be clicked in the middle of a chain: nothing leaves the page
STUCK = 3  # actions in a row that change nothing: say so to the model; twice that: stop
FOLD_TOKENS = 6000  # the task's own tokens before it is folded up (the context is 16K)
_ADDRESS = re.compile(r"^(?:https?://\S+|[\w-]+(?:\.[\w-]+)+(?:/\S*)?)$", re.IGNORECASE)
_FINISH = re.compile(r"^button .*\b(?:send|submit|save|finish|next|continue|done|apply|confirm|complete|check)\b", re.IGNORECASE)
_TAKES = re.compile(r"(?:add|create|post|publish|register|sign up|book|reserve|invite|ok|update|log|enter|set)\b", re.IGNORECASE)  # so does this, where a form is
# What a screen says when something is over (not "correct" or "complete": single answers are that too).
_OVER = re.compile(r"\b(?:you (?:win|won|lose|lost|made it)|game over|congratulations|congrats|well done|splendid|genius|magnificent|impressive|phew|solved|finished|(?:the )?(?:word|answer) was [\w-]+)\b", re.IGNORECASE)
_JUST_A_SWITCH = re.compile(r"^(?:please )?(?:turn|switch|enable|disable)\b(?:(?!\b(?:and|then)\b).)*$", re.IGNORECASE)
STEP_TAGS = {"OPEN", "CLICK", "DOUBLECLICK", "RIGHTCLICK", "DRAG", "SCROLL", "TYPE", "ENTER", "KEY", "KEYS", "MENU", "FIND", "WAIT", "LOOK", "NOTE", "WORDS", "DONE", "ASK", "FAIL"}
DIRECTIONS = ["down", "up", "left", "right", "top", "bottom"]
PROMPT = (Path(__file__).parent / "prompt" / "act_prompt.md").read_text().strip()
# macOS asking something itself (a permission, a password, a crash report): not the task's, and not for Clack to answer.
SYSTEM_ASKS = {"com.apple.UserNotificationCenter", "com.apple.SecurityAgent", "com.apple.coreservices.uiagent", "com.apple.accessibility.universalAccessAuthWarn",
               "com.apple.loginwindow", "com.apple.LocalAuthentication.UIAgent"}
SYSTEM_WAIT_S = 60.0  # how long to wait for the user to answer it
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
    said: str = ""  # all they said, when the order is only a part of it: "the typo is fixed, close that issue". The model reads this, the guard only the order
    turn_id: str = ""
    display_id: int | None = None
    window: str = ""  # the front window's title as the user asked (which site they are on)
    recent: str = ""  # the last exchange, for "that one" and "do it again"
    pointed: tuple[float, float, float, float] | None = None  # what they circled or pointed at, in display points
    screen: ScreenContext = field(default_factory=ScreenContext)
    system_asked: bool = False  # macOS asked the user something during this task (_system_question)
    acted: str = ""  # the last drive.action's id: what the next look waits for (Core/Reaction.swift)
    done_log: list[str] = field(default_factory=list)
    steps: int = 0
    worked: int = 0  # steps that visibly did something
    driving: bool = False
    typed_into: int = 0  # the one-line field that went into: the next text belongs in another one
    allowed: set[str] = field(default_factory=set)  # kinds of risk allowed for this task
    asked: str = ""  # the question it ended with ([ASK])
    declined: bool = False  # the user said no to a permission question
    selected: str = ""  # what was clicked last: what Delete would delete
    failed: bool = False
    trail: list[str] = field(default_factory=list)
    times: list[float] = field(default_factory=list)  # model seconds per step
    asking: str = ""  # the permission request open now
    # the deep gear and keeping track of how it goes (run)
    deep: bool = False
    plan: str = ""  # how this works, what to do, what shows it is done: kept for the whole task
    planning: bool = False
    warned: set[str] = field(default_factory=set)  # buttons questioned once: "back" (Cancel would take back its own work), "new" (New note, for a note that exists), "line 3" (another line of the list than the goal names), "unseen"
    left: str = ""  # after the first thing was opened in code: that it is done, and what is still to do
    ahead: str = ""  # the text of self.screen, if the model has read it already (turn.TurnOrchestrator._read_ahead)
    routines: routines.Routines | None = None  # what worked before (_replay, _learn)
    way: list[routines.Step | None] = field(default_factory=list)  # the steps that did something, by meaning; None: one that is not kept
    began: str = ""  # the app the task's own steps began in
    invented: int = 0  # menu commands and numbers it wrote that are not there, for the benchmarks
    # Where the time went, in seconds: waiting for the screen to react, reading it, the model reading that, writing, acting.
    spent: dict[str, float] = field(default_factory=lambda: dict.fromkeys(("wait", "read", "prefill", "write", "act"), 0.0))
    choices: list[list] = field(default_factory=list)  # how sure the model was of each reply (GenStats.choices), for the benchmarks
    todo: list[str] = field(default_factory=list)  # the plan's steps
    at: int = 1  # the step it is on, by its own word
    told: int = 0  # how much of done_log there was when it got to that step
    fresh: int = 0  # self.steps when a new step was last reached
    notes: list[str] = field(default_factory=list)  # [NOTE]: what it has to carry to another page or app
    head: str = ""  # the last reply's tag
    idle: int = 0  # replies in a row that did nothing on the Mac
    finished: list[str] = field(default_factory=list)  # steps done of a list that was replaced since
    wrote: str = ""  # the last reply, to notice the same one again
    act_now: bool = False  # the next reply is only an action: it was thought about
    guesses: words.Guesses = field(default_factory=words.Guesses)  # tries at a word, in a game
    working_out: bool = False  # the message just sent asks to work something out from the answers
    checking: bool = False  # the message just sent asks whether it is really done
    done_on: str = ""  # the screen on which "done" held up: an idle click after that does not undo it
    want_look: str = ""  # why the next message should carry a picture: start, stuck, check, asked, fold
    looks: int = 0
    picture_frame: tuple = ()  # what the last picture covers, for [CLICK:x,y]
    checked_at: int = -1
    told_more: bool = False
    moved: list = field(default_factory=list)  # where the picture changed during this step
    shapes: list = field(default_factory=list)  # nameless things numbered on the last picture
    spot: tuple = ()  # where the last click by place landed, marked in the next picture
    by_eye: bool = False  # the last click was on something only the picture shows
    looked: bool = False  # the message just read had a picture
    before_step: str = ""  # the page before the step, to notice doing the same thing in the same place
    last: Outcome | None = None
    over: str = ""
    prefix: str = PREFIX
    silent: int = 0
    gave_up: bool = False
    deduce: bool = False  # the next thought may be longer: it has to work something out
    shake: bool = False  # the next choice gets some variety: the last one only repeated itself
    doubts: int = 0
    stuck: int = 0
    circles: int = 0
    said_last: str = ""
    seen: dict[tuple, int] = field(default_factory=dict)
    work_at: str = ""  # the page the work is on

    # ------------------------------------------------------------------ the loop
    def __post_init__(self) -> None:
        """Calls: Proof."""
        self.proof = Proof(self.goal)  # the evidence for "done"

    async def run(self, eng, conv, base, params: GenParams) -> str:
        """Do the task and return the last thing said (already spoken).

        Two gears. Everything starts from text alone (about 1 s per reply). A task about something only a picture shows, or one
        that gets stuck, gets the deep gear: Clack looks at a picture of the window, writes down how this screen works, what to
        do and what will show it is done (plan), and from then on thinks a sentence before each action. It looks again when
        things stop making sense, and before "done".
        Calls: _start, _next, _handle, _observe. Needs: eng and conv with the system prompt read, and base, the mark at its end."""
        self.said = self.said or self.goal
        self.screen.goal, self.proof.parts = self.said, intent.parts(self.goal)
        last: Outcome | None = None
        try:
            first = intent.first_step(self.goal, self.window)
            await self.say(f"On it. {first.say}" if first is not None else "On it.")
            if first is not None:
                self.ahead = ""  # what was read ahead is another app's screen
                last = await self._open(first.target, first.app)
                self._log("OPEN", first.target, last)
                if self.stopped():
                    return ""
                if last.ok and first.rest:  # the model searched a second time for what was open already
                    self.left, self.proof.parts = f"{first.say.rstrip('.')}: done already, do not do it again. Left to do: {first.rest.strip(' .')}.", intent.parts(first.rest)
                if last.ok and not first.rest:
                    return first.say  # that was all of it, and it is said ("On it. Opening krillion.io.")
                if not last.ok and (first.target.startswith("http") or not first.rest):
                    return await self._end(last.say, failed=True)
                if not last.ok:  # "go to Wordle and play it": not an app, but a website. Photoshop is neither: FAIL.
                    missing = first.target
                    found = await self._open(intent.SITES["google"][1] + quote_plus(missing))
                    self._log("OPEN", f"web search for {missing}", found)
                    if not found.ok:
                        return await self._end(last.say, failed=True)
                    last = Outcome(f"There is no app called {missing} on this Mac, so this is a web search for it. If it is a website or a web game, open it from here and go on. "
                                   f"If the goal needs an installed app: [FAIL:{missing} is not installed].", ok=False, changed=True)
                    self.doubts, self.gave_up = 1, True  # it may say FAIL at once
            if last is None or not self.screen.items or self.ahead:
                await self._look(menus=True)
                name = FILE_NAME.search(self.goal)
                if name and self.screen.app != "Finder" and not self.screen.shows(name.group(0)):
                    last = await self._open("Finder")  # files live there; the model looked through the open app's menus first
                    self._log("OPEN", "Finder", last)
            self.last = last
            done = await self._switch()
            if done:
                return done
            if self.stopped():
                return ""
            done = await self._replay()
            if done or self.stopped():
                return done
            await eng.rollback(conv, base)
            page = [i for i in self.screen.items if not i.bar]
            if intent.needs_eyes(self.goal) or not any(i.kind not in ("text", "image") for i in page) and not (intent.asks_to_know(self.goal) and len(page) > 5):
                self.want_look = "start"
            frag = await self._start(self.last)
            read = 0
            replies = 0
            while self.steps - self.fresh < (MAX_STEPS_DEEP if self.deep else MAX_STEPS) and replies < MAX_STEPS_ALL and not self.stopped():
                replies += 1
                t0 = time.monotonic()
                self.prefix = PLAN if self.planning else self._act_now() if self.act_now else self._opening() if self.deep and self._think() else THINK if self._weighs() else PREFIX
                p = dataclasses.replace(params, answer_prefix=self.prefix, max_tokens=420 if self.planning else 200 if self.deduce else 260 if self.deep or self.prefix == THINK else params.max_tokens,
                                        guide=self._allowed(), temperature=0.8 if self.shake else params.temperature)  # always the top choice repeats itself word for word when stuck
                self.shake = self.deduce = False
                acts, wrote = await self._next(eng, conv, frag, p)
                name, arg = acts[0] if acts else ("", "")
                self.times.append(round(time.monotonic() - t0, 2))
                if self.stopped():
                    return ""
                if self.planning and name:
                    self._take_plan(wrote[len(PLAN):wrote.rfind("[")])
                await self._reached(wrote)
                stats = conv.last_stats
                self.choices.append(list(getattr(stats, "choices", ())))
                reading = min(getattr(stats, "prefill_ms", 0.0) / 1000, self.times[-1])
                self.spent["prefill"] += reading
                self.spent["write"] += self.times[-1] - reading
                read += (stats.prefill_tokens_new + stats.gen_tokens) if stats is not None else 0
                self.over = ""
                if wrote == self.wrote and self.deep:  # the very same reply again: some variety, and no more of that thought
                    self.shake = self.act_now = True
                self.wrote = wrote
                if not name and self.prefix.startswith(("Thought:", STEP)):  # the thought ran on and on: it counts, now act on it
                    self.act_now = True
                    result = "That is enough thinking. Write only the action that follows from it."
                else:
                    result = await self._chain(acts) if len(acts) > 1 else await self._handle(name, arg)
                    met = "" if self.over or self.deep or not acts else self.proof.reached(self.screen, self.last, self.selected if self.trail[-1:] and self.trail[-1].startswith("CLICK:") else "")
                    if met:
                        self._learn(met)
                        self.over = await self._end(met)
                if self.stopped():
                    return ""
                if self.over:
                    return self.over
                if read > FOLD_TOKENS:  # start over from the goal, the plan, what was done and the screen now
                    log.info("act: folding the task after %d tokens", read)
                    await eng.rollback(conv, base)
                    frag, read = await self._start(self.last), 0
                else:
                    # As a tool response: Qwen's template then renders the earlier steps exactly as they were read, so
                    # only this result is new (as a plain user message all of the task was read again at every step).
                    frag = Fragment(messages=[ChatMessage("assistant", wrote), await self._observe(result)])
            if self.stopped():
                return ""
            return await self._end("That's taking me too many steps, so I stopped. " + (self._so_far() or "It's partly done."), failed=True)
        except GenerationCancelled:
            return ""
        finally:
            await self.stop_driving()

    def _weighs(self) -> bool:
        """Outside the deep gear: is there something to weigh up before acting? At the start, when the words do not point to exactly one thing here:
        on 30 jobs it had never seen (bench/practice.py) a thought first gave 26 right instead of 21 and 22, for 1.7 s; before every action it gave 24.
        Later, when the first step failed, and when things have to be compared and there are new ones. Calls: intent.compares, ScreenContext.names_one."""
        if not self.trail:
            return intent.compares(self.said) or not self.screen.names_one()
        return not self.worked and len(self.trail) == 1 and not self.last.ok or intent.compares(self.said) and self.screen.news() >= 5

    def _fair_to_give_up(self, why: str) -> bool:
        """Is "it can't be done" already shown? It looked for what is not here, or the screen itself gives the reason ("Not available in your area", "needs
        a password"). Told "do not give up yet", it made a new note for the one that did not exist. Calls: ScreenContext.missing."""
        if any(t.startswith(("FIND:", "SCROLL:")) for t in self.trail) and self.screen.missing() or any(w == "new" or w.startswith("line ") for w in self.warned):
            return True
        there = {w for i in self.screen.items if not i.bar for w in words_of(i.label)}
        return len({w for w in words_of(why) if len(w) > 3 and w in there and w not in words_of(self.said)}) > 1

    def _does_it(self, name: str, arg: str) -> bool:
        """Does this press do what the goal says, to something that has to be there already: "Archive" for "archive the invoice email"? Calls: nothing."""
        verb = (words_of(self.goal) or [""])[0]
        item = self.screen.find(arg) if name == "CLICK" else None
        label = item.label if item is not None else arg.rsplit(">", 1)[-1]
        return ACTS_ON.match(self.goal) is not None and any(w[:5] == verb[:5] for w in words_of(label))

    def _untaken_form(self) -> Item | None:
        """The button that would take a form which still holds what was typed: a form that was taken is empty or gone. "Taxi expense added", with the
        taxi still in its field. Not when they said to stop before that. Calls: _finish_button."""
        if not self._held() or re.search(r"\b(?:don[’']?t|do not|without|before|only fill|just fill|draft)\b", self.said, re.IGNORECASE):
            return None
        return self._takes_it()

    def _takes_it(self) -> Item | None:
        """The button that takes what is in a form: "Save", or the only "Add ...", "Invite". Calls: _finish_button."""
        takes = [i for i in self.screen.items if not i.bar and i.kind == "button" and _TAKES.match(i.label)]
        return self._finish_button() or (takes[0] if len(takes) == 1 else None)

    def _held(self) -> list[Item]:
        """The fields that still hold a text this task typed. Calls: nothing."""
        return [f for f in self.screen.fields() if f.kind == "field" and f.state.startswith("now") and re.sub(r"^now:? ", "", f.state) in self.proof.texts]

    def _finish_button(self) -> Item | None:
        """The button that takes what was filled in or chosen ("Continue", "Save changes"). It is the only one of its kind: "Save Mill Lane" beside
        "Save Park View" saves one thing, and "Next day" beside "Previous day" only turns the page. Calls: nothing."""
        buttons = [i for i in self.screen.items if not i.bar and i.kind == "button" and i.label]
        first = [i.label.lower().split()[0] for i in buttons]
        turns = {i.label.lower().partition(" ")[2] for i in buttons if re.match(r"(?:previous|prev|back|last|earlier)\b", i.label, re.IGNORECASE)} - {""}
        return next((i for i, w in zip(buttons, first) if _FINISH.search(f"{i.kind} {i.label}") and first.count(w) == 1 and i.label.lower().partition(" ")[2] not in turns), None)

    def _act_now(self) -> str:
        """The next reply is an action and nothing else. Calls: nothing."""
        self.act_now = False
        return LOOK_UP if self.guesses.at_words and self.head in ("", "KEYS") else PREFIX

    def _opening(self) -> str:
        """How the next thought starts. Calls: nothing."""
        if self.checking:
            self.checking = False
            return CHECK
        if self.working_out:
            self.working_out = False
            return WORK_OUT
        if self.last is not None and not self.last.changed and self.last.ok and self.trail[-1:] and self.trail[-1].split(":")[0] not in ("FIND", "WAIT"):
            return NO_EFFECT
        return STEP if self.todo else THINK

    def _take_plan(self, text: str) -> None:
        """Keep the plan, and its numbered steps apart from it. A rethink without a list keeps the steps there were.
        Calls: _steps_in."""
        text = re.sub(r"\s+", " ", text).strip().removesuffix(PREFIX).strip()
        todo, start = _steps_in(text)
        self.plan, self.planning = text[:start].strip()[:500] or self.plan or text[:500], False
        if todo:  # after a rethink: a new list for what is left, numbered from 1 again
            self.finished += self.todo[: self.at - 1]
            self.todo, self.at, self.told = todo, 1, len(self.done_log)
        log.info("act: a plan of %d steps", len(self.todo))

    async def _reached(self, wrote: str) -> None:
        """The step the model says it is on ("Step 3 of 4: ..."). A later one than ever before is progress: the limits
        start again, and the user hears what comes now. Calls: say."""
        m = re.match(r"Step\s*#?(\d+)", wrote)
        if not m or not self.todo:
            return
        n = min(max(1, int(m.group(1))), len(self.todo))
        if n > self.at:
            self.told = len(self.done_log)
            self.at = n
            if self.last is not None and self.last.ok and self.last.changed:  # not by saying so alone
                self.fresh = self.steps
                self.stuck = self.circles = self.doubts = 0
            log.info("act: on step %d of %d", n, len(self.todo))
            await self.say(self._sentence(f"Next: {self.todo[n - 1]}"), soft=True)

    def _progress(self) -> str:
        """Where the task stands, in a line or two, for every message of a long one: the step, what is finished and left,
        how it is going, and the notes. Calls: nothing."""
        out = []
        if self.todo:
            done, left = (self.finished + self.todo[: self.at - 1])[-6:], self.todo[self.at:]
            since = self.done_log[self.told:]  # the step is only as new as its last word on it: say what was done after that
            how = f"the last {self.stuck} changed nothing" if self.stuck else "the last one worked" if self.last is not None and self.last.ok else "the last one failed"
            out.append(f"Progress: step {self.at} of {len(self.todo)}, {self.todo[self.at - 1]}. " + (f"Done since you started it: {'; '.join(x[:60] for x in since[-6:])}. " if since else "") + (f"Finished: {'; '.join(done)}. " if done else "")
                       + (f"After it: {'; '.join(left)}. " if left else "This is the last step. ") + f"{self.steps} actions so far, {how}. Never do again what is done: go on from what the screen shows.")
        if self.notes:
            out.append("Your notes: " + " | ".join(self.notes))
        return "\n".join(out)

    def _so_far(self) -> str:
        """For the user, when it ends early: which part it got to. Calls: nothing."""
        return f"I got to step {self.at} of {len(self.todo)}: {self.todo[self.at - 1].rstrip('.')}." if len(self.todo) > 1 else ""

    def _meaning(self, name: str, arg: str) -> routines.Step | None:
        """A step without its place on the screen: what it was aimed at. None for one that is not kept: typing, dragging, a place in a
        picture, a name that several things have. Calls: ScreenContext.find."""
        if name in ("MENU", "KEY", "OPEN", "SCROLL") and "#" not in arg:
            return routines.Step(name, arg=re.sub(r"\s*\([^()]*\+[^()]*\)$", "", arg))
        i = self.screen.find(arg) if name in ("CLICK", "DOUBLECLICK", "RIGHTCLICK") else None
        if i is None or i.unnamed or not i.label or i.kind in ("shape", "spot"):
            return None
        step = routines.Step(name, name=i.label, kind=i.kind, area=i.area, near=i.near, state=i.state if i.state in ("on", "off") else "")
        return step if self._same(step) is i else None

    def _same(self, step: routines.Step) -> Item | None:
        """The one thing on this screen that a step was aimed at, None without or with several. Calls: nothing."""
        hits = [i for i in self.screen.items if (i.label, i.kind, i.area, i.near) == (step.name, step.kind, step.area, step.near) and not i.unnamed]
        return hits[0] if len(hits) == 1 and (not step.state or hits[0].state == step.state) else None

    def _learn(self, said: str) -> None:
        """The task is finished and checked: keep how. Calls: Routines.learn."""
        if self.routines is not None and not self.asked:
            s = self.screen
            signs = [i.label for i in s.items if i.n not in s._before and not i.bar and i.kind in routines.CONTROLS and i.kind != "row" and not i.unnamed]
            self.routines.learn(self.said, self.began, self.way, said, signs)

    async def _replay(self) -> str:
        """These words, in this app, were done before: do it the same way, without the model. Every step is an ordinary one, with the guard's
        question and the check. "" when there is no such routine, or when something is not as it was: then the model goes on from there, and
        the routine is forgotten. Calls: Routines.find / used / forget, _step, _end."""
        self.began = self.screen.app
        r = self.routines.find(self.said, self.began) if self.routines is not None else None
        for step in r.steps if r is not None else []:
            item = self._same(step) if step.name else None
            if step.name and item is None:
                break
            arg = f"#{item.n}" if item is not None else step.arg
            out = self.last = await self._step(step.do, arg)
            self._log(step.do, arg, out)
            if self.stopped():
                return ""
            if self.declined:
                return await self._end("Okay, I won't.", failed=True)
            if not out.ok or not out.changed:
                break
            self.way.append(step)  # if the model has to go on from here, the whole way is kept in the end
        else:
            if r is not None and (not r.signs or any(i.label in r.signs for i in self.screen.items)) and self.proof.doubt(r.said, self.screen, self.last, self.worked, False) is None:
                self.routines.used(r)
                return await self._end(r.said)
        if r is not None:
            log.info("act: a remembered way did not work any more")
            self.routines.forget(r)
        return ""

    async def _chain(self, acts: list[tuple[str, str]]) -> str:
        """Several actions of one reply, in order, each checked as if it were alone. The first surprise ends it: one that failed or did not
        do what it should, another page, or something that opened on top. Returns what the model is told. Calls: _handle."""
        told = []
        for n, (name, arg) in enumerate(acts):
            where = (self.screen.app, self.screen.window)
            told.append(f"{n + 1}. {await self._handle(name, arg)}")
            if self.over or self.stopped():
                return ""
            out, left = self.last, acts[n + 1:]
            fine = out is not None and out.ok and out.changed and where == (self.screen.app, self.screen.window) and not any(i.area == "dialog" for i in self.screen.items)
            if left and not fine:
                told.append("Stopped there. Not done: " + " ".join(f"[{a}:{b}]" for a, b in left))
                break
        return "\n".join(told)

    async def _handle(self, name: str, arg: str) -> str:
        """Carry out one reply of the model: an ending (sets self.over) or a step. Returns what the model is told.
        Calls: Proof.doubt / thanked, _step, _watch, _end."""
        if not name:
            self.silent += 1
            if self.silent > 2:
                self.over = await self._end("Sorry, I got stuck on that one.", failed=True)
            return "That was not an action. Write exactly one action from the list."
        if name == "DONE":
            doubt = self.proof.doubt(arg, self.screen, None if self.done_on and self.done_on == self.screen.state() else self.last, self.worked, bool(self.guesses.tried))
            thanked = self.at >= len(self.todo) and self.proof.thanked(self.screen)  # the page says it took it: nobody has to look again
            self.done_on = self.screen.state() if doubt is None else self.done_on
            more = [b for b in self.screen.below if _FINISH.search(b)]
            if doubt is None and self.deep and more and not self.told_more:
                self.told_more = True
                return f"Not done yet: the page goes on further down, with {'; '.join(more[:3])}. [SCROLL:down] and finish it."
            left = self._finish_button()
            if doubt is None and "form" not in self.warned and (b := self._untaken_form()) is not None:
                self.warned.add("form")
                return f'Not done yet: the form still holds what you typed, so nothing has taken it. #{b.n} "{b.label}" does. Press it now, or say DONE again if it is only to be filled in.'
            if (doubt is None and not self.deep and self.checked_at < 0 and self.steps >= 3 and not thanked
                    and (left is not None or len(goal_words(self.goal)) >= DETAILS)):
                # Several steps in, it has only read what changed since the start: the whole screen once more. 1 to 2 s, so only where
                # something is easily missed: many details, or a button like "Continue" that nobody pressed.
                self.checked_at = self.steps
                return ((f'Not finished yet: #{left.n} "{left.label}" has not been pressed, and what was chosen or filled in here only counts after it. Press it: nothing is '
                         f'paid or sent by going on, that is asked about first. ' if left else "") + "Compare the screen as it is now with every detail of the goal. If all of it is there, write DONE again. If something is missing, do that now, and undo nothing.\n" + self.screen.full())
            if doubt is None and self.deep and self.checked_at != self.steps and self.looks < MAX_LOOKS and not thanked:
                self.checked_at = self.steps
                self.want_look = "check"
                return "Before you say so, check it in the picture."
            if doubt is None:
                if not self.proof.lost:
                    self._learn(arg)
                self.over = await self._end(arg if not self.proof.lost or self.proof.admits(arg) else f"I didn't manage it. {self._sentence(arg)}")
                return ""
            self.doubts += 1
            if self.doubts > (4 if self.deep else 2):
                self.over = await self._end("Sorry, I couldn't do that." if not self.worked else "I tried, but I can't confirm it worked. Have a look.", failed=True)
            return doubt
        if name == "FAIL":
            if not arg.strip(" .") and "why" not in self.warned:
                self.warned.add("why")
                return "Say why in FAIL, in one short sentence: what is missing, or what the screen says. If the goal can be reached after all, go on."
            fair = self._fair_to_give_up(arg)
            if not fair and not self.worked and not self.doubts:  # giving up before trying
                self.doubts += 1
                return "You have not tried anything yet. You can open any app and use it. Take the first step."
            if not fair and not self.deep and not self.gave_up:  # before giving up on what the text says, look at it
                self.gave_up = True
                self.want_look = "stuck"
                return "Do not give up yet."
            self.over = await self._end(self._sentence(arg) or "Sorry, I couldn't do that.", failed=True)
            return ""
        if name == "ASK":
            if not self.trail and self.screen.missing() and "ask" not in self.warned:
                self.warned.add("ask")
                return "Look for it yourself first: further down, on the next page, with FIND, or behind what is on this screen. ASK only what nobody but the user can know."
            self.asked = self._sentence(arg) or "What would you like me to do?"
            self.over = await self._end(self.asked)
            return ""
        self.head = name
        self.idle = self.idle + 1 if name in IN_HEAD else 0
        if self.idle > 3:
            self.shake = True
        if self.idle > 8:
            self.over = await self._end(f"I got stuck. {self._so_far()}", failed=True)
            return ""
        if name == "LOOK":
            self.want_look = "asked"
            return "Here is the window now."
        if name == "NOTE":
            note = re.sub(r"\s+", " ", arg).strip()[:400]
            if not note or note in self.notes or len(self.notes) >= MAX_NOTES:
                return "That is noted already. Go on with the next action."
            self.notes.append(note)
            return "Noted. It stays with you on every page and in every app. Go on."
        if name == "WORDS":
            self.deduce = True
            return self.guesses.look_up(arg)
        eye = self.screen.find(arg) if name == "CLICK" else None
        self.by_eye = name == "CLICK" and (re.match(r"\d+\s*,", arg) is not None or eye is not None and eye.kind == "shape")
        # Pressing + again is fine while the list shows it working ("18°", was "17°"). A move on a board is not made twice.
        worked = self.last is not None and self.last.changed and any(i.was for i in self.screen.items)
        if self.deep and self.trail[-1:] == [f"{name}:{arg}"] and self.by_eye and not worked:
            self.shake, self.want_look = True, "result"
            self.moved, self.spot = [], ()
            out = Outcome(f"Not done again: you just clicked {arg}, and {'it had its effect' if self.last is not None and self.last.changed else 'it did nothing'}. First say what is different on the screen since then "
                          "(what is where, whose turn, any message), then do the next thing, somewhere else.", ok=False, changed=False)
        elif self.deep and name == "KEYS" and (no := self.guesses.again(arg)):
            self.shake = True
            out = Outcome(no, ok=False, changed=False)
        elif self.deep and name == "KEYS" and (no := self.guesses.not_looked_up(arg)):
            self.act_now = True
            out = Outcome(no, ok=False, changed=False)
        elif name == "CLICK" and (new := self.screen.find(arg)) is not None and new.kind not in FIELDS and _MAKES_ONE.match(new.label) and "new" not in self.warned and _EXISTS.match(self.goal) and self.screen.missing():
            self.warned.add("new")
            out = Outcome(f'Not pressed: "{new.label}" makes a new one, and the goal is about one that exists. If it is nowhere to be found, FAIL and say that. Press it again only if a new one is really wanted.', changed=False)
        elif name == "CLICK" and not _TICKS_IT.search(self.said) and (mine := self.screen.find(arg)) is not None and mine.kind == "checkbox" and mine.state == "off" and any(words_of(t) == words_of(mine.label) for t in self.proof.texts):
            out = Outcome(f'Not ticked: you have just added {mine.line()} yourself, and ticking it marks it as done. If the rest of the goal is there, write DONE.', changed=False)
            self.done_on = self.screen.state()
        elif name in ("CLICK", "MENU") and "unseen" not in self.warned and self._does_it(name, arg) and (unseen := self.screen.never_seen()):
            self.warned.add("unseen")  # "archive the invoice email": no invoice in sight, and it archived a receipt
            out = Outcome(f'Not pressed: nothing with "{unseen[0]}" has been on the screen yet, so this would be done to something else. SCROLL:down or FIND it. If it is nowhere, FAIL and say so. Press it again only if this is the right one under another name.', changed=False)
        elif name in ("CLICK", "MENU", "RIGHTCLICK") and (own := self.screen.find(arg)) is not None and f"line {own.row}" not in self.warned and (better := self.screen.better_line(own)):
            self.warned.add(f"line {own.row}")  # "Book the Oak room", Oak was taken, and it booked Birch
            out = Outcome(f'Not pressed: {own.line()} is in another line than what the goal names. That is: {better}. If that one cannot be had, FAIL and say so. Press this one again only if it is really meant.', changed=False)
        elif name == "CLICK" and self.worked and (back := self.screen.find(arg)) is not None and back.area != "dialog" and _TAKES_BACK.match(back.label) and "back" not in self.warned and not _TAKES_BACK.search(self.goal):
            self.warned.add("back")  # once: it may be what is needed. Not a failure: DONE is a good answer to it
            out = Outcome(f'Not pressed: "{back.label}" would take back what you did so far. To stop here, just write DONE. Press it again only if it really has to be undone.')
        elif self.trail[-2:] == [f"{name}:{arg}"] * 2 and not (self.last and self.last.changed):
            self.shake = True
            out = Outcome("You did exactly this twice and nothing changed. Do something else.", ok=False, changed=False)
        elif self.screen.no_effect and self.trail[-1:] == [f"{name}:{arg}"] and await self._came_late():
            out = Outcome(f"Not done again: the first one worked after all, it only took long. {self.screen.changes()}")
        else:
            self.before_step = self.screen.state()
            self.moved, self.spot = [], ()
            step = self._meaning(name, arg)
            out = await self._step(name, arg)
            if out.ok and out.changed and name not in ("FIND", "WAIT", "LOOK", "NOTE", "WORDS"):
                self.way.append(step)
            if self.spot and out.ok and not out.changed and not self.moved:
                out.text += f" There is nothing to click at that place. Nearest: {self.screen.around(*self.spot)}."
            hit = eye if not self.spot else None
            if hit is not None:  # only what moved near it is its doing (pages have ads and videos)
                self.moved = [m for m in self.moved if abs(m[0] + m[2] / 2 - hit.center[0]) + abs(m[1] + m[3] / 2 - hit.center[1]) < 300]
            if out.ok and not out.changed and self.moved and self.picture_frame and (name in ("KEYS", "DRAG") or self.spot or hit is not None):
                # Nothing in the list changed, but the picture did: that is an answer too (a square vanished, a piece moved).
                x, y, w, h = self.moved[0]
                fx, fy, fw, fh = self.picture_frame
                out.changed = True
                out.text = out.text.replace("Nothing changed on screen.", "") + (
                    f" The list is the same, but the picture changed around {1000 * (x + w / 2 - fx) / fw:.0f},{1000 * (y + h / 2 - fy) / fh:.0f}: it did something.")
        if out.ok and out.text.startswith("Pressed "):
            out.text += self.guesses.pressed(arg, entered=name == "ENTER" or re.search(r"\b(?:enter|return)\b", arg, re.IGNORECASE) is not None)
        self.last = out
        if self.stopped():
            return ""
        if self.declined:  # a no is a no: not the same thing by another way
            self.over = await self._end("Okay, I won't." if not self.worked else "Okay, I'll leave it there.", failed=True)
            return ""
        if out.say and out.say != self.said_last and not self.deep:
            await self.say(out.say, soft=out.ok)
            self.said_last = out.say
        self._log(name, arg, out)
        return out.text + await self._watch(name, arg, out)

    async def _watch(self, name: str, arg: str, out: Outcome) -> str:
        """Is this getting anywhere? Notices actions that change nothing, the same thing done over and over even though
        something moves each time, and leaving the page the work is on. Says so, and has the next message carry a
        picture. Twice as long with no progress ends it. Calls: _end."""
        s = self.screen
        note = ""
        self.stuck = 0 if out.changed or name == "FIND" and self.stuck < STUCK - 1 else self.stuck + 1
        # The same action on the same screen: "Check answer" on every question is not a circle. Typing or opening the
        # very same thing for the fourth time is, whatever the screen looks like.
        act = (self.before_step, f"{name}:{arg}")
        self.seen[act] = self.seen.get(act, 0) + 1
        again = ("", f"{name}:{arg}")
        self.seen[again] = self.seen.get(again, 0) + 1
        circles = name not in ("FIND", "WAIT", "SCROLL") and self.seen[act] >= 3 or name in ("TYPE", "ENTER", "OPEN") and len(arg) > 5 and self.seen[again] >= 4
        last3 = [x for x in self.trail[-2:]] + [f"{name}:{arg}"]
        circles = circles or name in ("KEYS", "CLICK") and len(set(last3)) == 1 and len(last3) == 3 and self.blind(name, arg)
        if circles:
            self.circles += 1
            self.seen.clear()
        if self.stuck >= STUCK * 2 or self.circles >= 3:
            self.over = await self._end("I got stuck: nothing I try there changes anything." if not self.worked
                                        else f"I got stuck. {self._so_far() or 'It is partly done.'} Have a look.", failed=True)
            return ""
        if circles or self.stuck >= 2:
            self.shake = True
        if circles:
            note = f"\nYou are going in circles: {name.lower()} {arg[:60]} for the third time. That is not how this works. Look at the picture and rethink."
        elif self.stuck and self.stuck % STUCK == 0:
            note = (f"\n{self.stuck} actions in a row changed nothing. Doing them again will not help. Look at the picture: is there another "
                    "way to use this screen (clicking, a right-click menu, or pressing keys on it)? Does something have to be chosen, filled in or switched on first?")
        elif self.deep and self.stuck == 2:
            note = "\nTwo actions in a row changed nothing. Look at the picture. Does something have to be chosen, filled in or switched on first?"
        if note and self.looks < MAX_LOOKS:
            self.want_look = "stuck"
        elif self.deep and out.ok and self.blind(name, arg):
            self.want_look = "result"
            note = "\nThe list cannot show what that did. First say what is different now from before your move (what is where, whose turn). See where things are in the picture now, then work out the next move from there."
            if self.spot:
                note += " The pink ring marks where your click landed."
        if not self.deep and self.stuck == 2:  # what is on the list is not enough: look
            self.want_look = "stuck"
            note += "\nTwo actions in a row changed nothing. Look at the picture."
        if self.deep and self.work_at and s.window != self.work_at and self.work_at not in s.window and name != "OPEN":
            note += f'\nThis is another page than "{self.work_at[:60]}", where the work was. If that was not meant: [KEY:cmd+[] goes back.'
        if self.deep and out.changed and out.ok:
            self.work_at = s.window
        return note

    def blind(self, name: str, arg: str) -> bool:
        """After keys or a click by place: does the list say next to nothing about what it did (only a counter moved)?
        Then only a picture can, as in a game drawn on a canvas. Calls: ScreenContext.news."""
        return (name == "KEYS" or name == "CLICK" and self.by_eye) and self.screen.news() <= 1 and not any(i.was and _digit_word(i) for i in self.screen.items)

    def _think(self) -> bool:
        """In the deep gear: is this a moment to think, or a routine step? Thinks after a picture, after keys or a click by
        place (their effect has to be read), when something did not work, on a new screen, and every fifth action.
        A thought costs about 2 s. Calls: nothing."""
        o = self.last
        if self.checking:
            return True
        if self.idle and not self.looked and (self.head == "NOTE" or self.head == "WORDS" and (self.guesses.unhelpful)):
            return False  # it was thought about already: now act on it
        return (self.looked or o is None or not o.ok or not o.changed or o.text.count("\n") > 8 or "The order changed" in o.text
                or self.trail[-1:] and self.trail[-1].split(":")[0] in ("KEYS", "FIND", "WAIT", "SCROLL") or bool(self.trail and self.trail[-1].startswith("CLICK:") and self.by_eye)
                or self.steps % 5 == 4)

    async def _picture(self) -> ImagePart | None:
        """The front window as a small picture, for the model. Calls: ShellRequests.ask, ImagePart."""
        res = await self.requests.ask(P.ActionRequest(request_id=_id("see"), kind="controls", display_id=self.display_id, with_text=True,
                                                      settle_ms=400, with_image=True), timeout=8)
        if not res.ok:
            return None
        self.screen.look(res)
        if res.image is None or not res.image_frame:
            return None
        self.looks += 1
        self.picture_frame = tuple(res.image_frame)
        img = await asyncio.to_thread(decode_jpeg_b64, res.image.jpeg_b64)
        # What the list has no name for gets a number too, drawn on the picture (vision/shapes.py).
        fx, fy, fw, fh = self.picture_frame
        kx, ky = img.width / fw, img.height / fh
        taken = [((i.frame[0] - fx) * kx, (i.frame[1] - fy) * ky, i.frame[2] * kx, i.frame[3] * ky) for i in self.screen.items if not i.bar and i.kind != "image"]
        found = await asyncio.to_thread(shapes.find, img, taken)
        self.shapes = self.screen.add_shapes([(fx + x / kx, fy + y / ky, w / kx, h / ky) for x, y, w, h in found])
        named = [(i.n, tuple(map(int, t))) for i, t in zip([i for i in self.screen.items if not i.bar and i.kind != "image"], taken) if i.kind != "text"]
        if len(self.screen.keys()) < 10 and len(named) <= 30:  # the list's own numbers too, so the picture and the list agree
            shapes.mark(img, named, above=True)
        shapes.mark(img, [(i.n, b) for i, b in zip(self.shapes, found)])
        if self.spot:  # a ring where the last click by place landed, so the next one can be corrected
            cx, cy = (self.spot[0] - fx) / fw * img.width, (self.spot[1] - fy) / fh * img.height
            d = ImageDraw.Draw(img)
            for r, ink in ((11, "white"), (9, (255, 0, 200)), (7, "white")):
                d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=ink, width=2)
        return ImagePart.from_pil(img)

    async def _see(self) -> tuple[ImagePart | None, str]:
        """The picture wanted now, and what to do with it: plan the first time, rethink when stuck, check before done.
        Calls: _picture."""
        why, self.want_look = self.want_look, ""
        if not why or self.looks >= MAX_LOOKS:
            return None, ""
        img = await self._picture()
        if img is None:
            return None, ""
        new = not self.deep or not self.plan
        self.deep = True
        if why == "check":
            self.checking = True
            left = self.todo[self.at - 1:] if self.at < len(self.todo) else []
            return img, ((f"By your list these may still be open: {'; '.join(left)}. One action can finish several, so go by the screen, not by the list. " if left else "") + "Check it: what exactly on the screen says or shows that the goal is reached (a message, a result, the new state)? Say where it is. "
                         "Go through the goal piece by piece: is every piece of it there? If you can point to it, write DONE now: nothing has to be tidied up or left afterwards, and a \"don't\" is met by not doing it. "
                         "Stopping before something means staying on this screen as it is, not cancelling. "
                         "If there is no such sign, it is not done: go on. Small slips on the way do not matter.")
        if new or why == "stuck":
            self.planning = True
            return img, _ASK_PLAN if new else _ASK_REPLAN
        return img, ""

    async def _observe(self, result: str) -> ChatMessage:
        """What the model reads after a step: the result, and a picture when one is wanted. Calls: _see."""
        img, ask = await self._see()
        self.looked = img is not None
        tried = [x.split(":", 1)[1] for x in self.trail if x.startswith("KEYS:")]
        if self.deep and len(tried) > 1 and self.trail[-1].startswith("KEYS:") and any(len(t) > 3 for t in tried):
            result += "\nAlready pressed on this task, do not repeat what did not work: " + "; ".join(words.word_of(t) or t for t in tried[-8:]) + "."
        over = next((i.label for i in self.screen.items if not i.bar and _OVER.search(i.label)), "") if self.guesses.tried and self.head == "KEYS" else ""
        if self.deep and over:
            result += f'\nThe screen says "{over[:80]}". If that is the end of it, there is no next try: say DONE, with how it ended.'
            self.checking = True
        elif self.deep and self.guesses.answered and self.head == "KEYS" and self.last is not None and self.last.ok and not self.want_look:
            result += "\n" + words.DEDUCE
            self.deduce = self.working_out = True
        where = self._progress() if self.deep else ""
        text = f"{result}\nGoal: {self.said}" + (f"\n{where}" if where else "") + (f"\n{ask}" if ask else "")
        if img is None:
            return tool_message(text)
        return ChatMessage("user", [TextPart(f"<tool_response>\n{text}\n"), img, TextPart("\n</tool_response>")])

    async def _start(self, last: Outcome | None) -> Fragment:
        """The first message, also after folding a long task up: the screen, the goal and what it makes important on it, plan, what is
        done, and a picture when one is wanted. The screen comes first because it can be read before the goal is known (self.ahead): that
        is most of the wait before the first action. Calls: ScreenContext.scene / aside / changes, _see. Needs: a look at the screen."""
        if self.deep and not self.want_look:
            self.want_look = "fold"
        img, ask = await self._see()
        self.looked = img is not None
        if self.ahead and self.screen.same_place:  # read while they were speaking; since then only this is new
            scene, news = self.ahead, self.screen.changes() if self.screen.changed else ""
            scene += f"\nSince then: {news}" if news else ""
        else:
            scene = self.screen.scene()
        self.ahead = ""
        out = [f"Goal: {self.said}", self.screen.aside()] + (["This asks for an answer, not for a click: once the screen shows it, write it into DONE."] if intent.asks_to_know(self.goal) else [])
        if self.left:
            out.append(self.left)
        if len(self.proof.parts) > 1 and not self.deep:
            out.append(("That is: " if self.left else "It asks for: ") + " ".join(f"{n}. {x}." for n, x in enumerate(self.proof.parts, 1)))
        if self.recent:
            out.append(f"Said just before: {self.recent}")
        if self.plan:
            out.append(f"Your plan: {self.plan}")
        if self._progress():
            out.append(self._progress())
        if self.done_log:
            out.append("Done so far: " + "; ".join(self.done_log[-12:]) + ".")
        if last is not None and (not last.ok or not last.changed):
            out.append(last.text.split("\n", 1)[0])
        hit = self._pointed_at()
        if hit is not None:
            out.append(f"The user is pointing at #{hit.n} \"{hit.label}\".")
        text = "\n".join(x for x in [scene, *out] if x) + (f"\n{ask}" if ask else "")
        return Fragment(messages=[ChatMessage("user", [img, TextPart("\n" + text)] if img is not None else text)])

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
        out = self.last = await self._step("CLICK", f"#{item.n}")
        self._log("CLICK", f"#{item.n}", out)
        now = self.screen.switch_for(self.goal)
        if self.stopped() or not out.ok or now is None or now[0].state != want:
            return ""
        return await self._end(f"{what} is {want}.")

    def _pointed_at(self) -> Item | None:
        """What "this" is: the thing they circled or pointed at while asking. Calls: nothing."""
        if self.pointed is None or not re.search(r"\b(?:this|that|these|it|here|there)\b", self.goal, re.IGNORECASE):
            return None
        cx, cy = (self.pointed[0] + self.pointed[2]) / 2, (self.pointed[1] + self.pointed[3]) / 2
        near = [(abs(i.center[0] - cx) + abs(i.center[1] - cy), i.n, i) for i in self.screen.items if i.label]
        return min(near)[2] if near and min(near)[0] < 160 else None

    async def _next(self, eng, conv, frag: Fragment, params: GenParams) -> tuple[list[tuple[str, str]], str]:
        """The model's next actions, [(tag, argument)], and what it wrote. Usually one: only typing into numbered fields and ticking boxes may be
        followed by more in the same reply. Generation stops at the first tag that ends it. Calls: engine.generate, TagParser, _may_go_on."""
        parser, out, acts, end = TagParser(), "", [], 0
        if self.prefix == LOOK_UP:  # the tag is open already
            parser.feed("[WORDS:")
        stream = eng.generate(conv, frag, params)
        try:
            async for piece in stream:
                out += piece
                for ev in parser.feed(piece):
                    if isinstance(ev, Tag) and ev.name in STEP_TAGS:
                        raw = ev.raw.removeprefix("[WORDS:") if self.prefix == LOOK_UP and ev.raw not in out else ev.raw
                        end = out.rfind(raw) + len(raw)
                        acts.append((ev.name, ev.args.strip()))
                        if len(acts) >= CHAIN or not self._may_go_on(*acts[-1]):
                            return acts, self.prefix + out[:end]
                if self.stopped() or acts and "\n" in out[end:]:
                    break
        finally:
            await stream.aclose()
        if acts:
            return acts, self.prefix + out[:end]
        return [], self.prefix + (out.strip()[:500] and " " + out.strip()[:500])

    def _allowed(self) -> Guide:
        """The actions there are right now: the numbers on this screen, its fields, its menu commands. The model cannot write any
        other. Calls: guide.Guide."""
        s = self.screen
        numbers = [str(i.n) for i in [*s.items, *s.shapes]]
        fields = [str(i.n) for i in s.items if i.kind in FIELDS and not i.bar]  # not the address bar: a word meant for the page ended there; OPEN goes to addresses
        menus = [re.sub(r"\s*\([^()]*\+[^()]*\)$", "", m) for m in s.menus if ">" in m]
        ways: list[tuple] = [(f"[{t}:", FREE, "]") for t in sorted(STEP_TAGS - {"CLICK", "DOUBLECLICK", "RIGHTCLICK", "DRAG", "SCROLL", "MENU", "WAIT"})]
        ways += [("[SCROLL:", DIRECTIONS, "]"), ("[WAIT:", ["1", "2", "3", "5"], "]")]
        if numbers:
            ways += [(f"[{t}:#", numbers, "]") for t in ("CLICK", "DOUBLECLICK", "RIGHTCLICK")]
            ways += [("[DRAG:#", numbers, " > #", numbers, "]"), ("[SCROLL:#", numbers, " ", DIRECTIONS, "]")]
        if fields:
            ways.append(("[TYPE:#", fields, " ", FREE, "]"))
        if menus:
            ways.append(("[MENU:", menus, "]"))
        if self.looks:  # a place in the picture
            ways.append(("[CLICK:", FREE, "]"))
        return Guide(ways)

    def _may_go_on(self, name: str, arg: str) -> bool:
        """May another action follow this one in the same reply? Calls: ScreenContext.find."""
        if name == "TYPE":
            return re.match(r"^#\d+", arg) is not None
        item = self.screen.find(arg) if name == "CLICK" else None
        return item is not None and item.kind in SAFE and not item.bar

    # ------------------------------------------------------------------ honest endings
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
        self.worked += out.ok and out.changed
        if out.ok:
            self.proof.did(arg, out.text)
        head = re.split(r"\. (?:New:|Changed:|Gone:|On screen:|Now in)", out.text.split("\n", 1)[0])[0].rstrip(".")
        self.done_log.append(head[0].lower() + head[1:] if head else name)

    # ------------------------------------------------------------------ one step
    async def _look(self, settle_ms: int = 0, menus: bool = False, after: str = "", expect: str = "", text: str = "") -> bool:
        """Look at the screen. after: the action whose effect to wait for; expect, text: what that should be, which ends the
        wait at once (protocol.ActionRequest). False if the shell could not. Calls: ShellRequests.ask, ScreenContext.look."""
        t0 = time.monotonic()
        res = await self.requests.ask(P.ActionRequest(
            request_id=_id("look"), kind="controls", display_id=self.display_id, with_text=True, settle_ms=settle_ms,
            with_menus=menus, after=after, expect=expect, expect_text=text), timeout=14 + settle_ms / 1000)
        waited = min((res.waited_ms or 0) / 1000, time.monotonic() - t0)
        self.spent["wait"] += waited
        self.spent["read"] += time.monotonic() - t0 - waited
        if res.ok and res.app.bundle_id in SYSTEM_ASKS and not self.system_asked:
            res = await self._system_question(res)
        if res.ok:
            self.screen.look(res)
            self.moved += self.screen.moved
        return res.ok

    async def _system_question(self, res: P.ActionResult) -> P.ActionResult:
        """macOS put a question of its own in front. Only the user can answer it: say so, and go on once it is gone. Once per
        task: if it stays, the model is told what is in front and the task ends honestly. Calls: say, ShellRequests.ask."""
        self.system_asked = True
        words = next((e.value or e.title for e in res.elements if e.role == "AXStaticText" and len(e.value or e.title) > 12), "")
        asks = f": {words.strip()}" + ("" if words.strip()[-1:] in ".?!" else ".") if words else "."
        await self.say(f"Your Mac is asking something{asks} Please answer it, then I'll go on.")
        end = time.monotonic() + SYSTEM_WAIT_S
        while res.ok and res.app.bundle_id in SYSTEM_ASKS and time.monotonic() < end and not self.stopped():
            await asyncio.sleep(0.5)
            res = await self.requests.ask(P.ActionRequest(request_id=_id("look"), kind="controls", display_id=self.display_id, with_text=True), timeout=14)
        return res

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
        if app == "" and not target.startswith("http") and not self.screen.changed and name.lower() != self.screen.app.lower() and self.trail:
            return Outcome(f"{name} was opened, but the screen is the same as before: {self.screen.app} is still in front.", changed=False)
        if self.screen.how == "nothing":
            return Outcome(f"{name} was opened, but it is not on the screen yet. [WAIT:2], then look again.\n{self.screen.full()}", changed=False)
        return Outcome(f"Opened {name}.{self._loading()}\n{self.screen.full()}", say="")

    async def _came_late(self) -> bool:
        """Before doing again what seemed to do nothing: has it had its effect by now, or does it within another full
        wait? Doing it twice would undo it (a switch), or do it double (a note, a message). Calls: _look."""
        await self._look(after=self.acted)
        return self.screen.how in ("changed", "confirmed") and self.screen.changed

    def _loading(self) -> str:
        """Said when a page was still loading after the full wait, so that half a page is not taken for all of it. Calls: nothing."""
        return " It is still loading, so this is not all of it yet: [WAIT:3] if what you need is missing." if self.screen.how == "loading" else ""

    @staticmethod
    def _expected(name: str, item: Item | None) -> str:
        """The effect that shows an action worked, for the shell to look for; "" when there is no telling. Calls: nothing."""
        if name == "CLICK" and item is not None:
            return {"checkbox": "toggled", "switch": "toggled", "option": "chosen", "menu button": "menu", "menu": "menu", "link": "page",
                    **{k: "focused" for k in FIELDS}}.get(item.kind, "")
        return {"RIGHTCLICK": "menu", "TYPE": "text", "ENTER": "page"}.get(name, "")

    def _went(self, did: str, expect: str, item: Item | None) -> tuple[str, bool]:
        """What the model is told about an action, and whether it did anything: it worked, it is still loading, it did
        something else than expected, or nothing happened. Calls: ScreenContext.changes."""
        s = self.screen
        if s.how == "nothing":
            return f"{did}. Nothing happened: the screen is the same {s.waited_ms / 1000:.0f} seconds later.", False
        if item is not None and item.kind == "button" and s.changed and s.only_the_cursor:
            # The cursor leaves the field when a button is pressed. That counted as an effect: "Taxi expense added", and the form still wanted a category.
            filled = [i.line() for i in s.fields() if i.state.startswith("now")]
            return f"{did}. Nothing happened" + (f": what was typed is still there ({'; '.join(filled[:4])}). Is something in the form not chosen or filled in yet?" if filled else ", as far as the screen shows."), False
        short = ""
        if s.how == "changed" and expect in ("toggled", "chosen") and item is not None:
            now = next((i for i in s.items if i.n == item.n), None)
            short = f" But {now.line()} did not change." if now is not None and now.state == item.state else ""
        return f"{did}.{short}{self._loading()} {s.changes()}", s.changed or s.how == "confirmed"

    async def _step(self, name: str, arg: str) -> Outcome:
        """Do one action: find its target, ask first if it cannot be undone, do it, look again.
        Calls: guard.step_risk, _permit, _drive, _look. Needs: a look at the screen."""
        s = self.screen
        if name == "ENTER" and not arg:
            name, arg = "KEY", "return"
        if name == "FIND":
            if [x.split(":")[0] for x in self.trail[-3:]] == ["FIND"] * 3:
                self.want_look = "stuck"  # searching for words is not finding out how this works
                return Outcome("No more searching: three in a row did not help. The picture shows what is here. Use that.", ok=False, changed=False)
            return Outcome(s.search(arg), changed=False)
        if name == "WAIT":
            m = re.search(r"\d+(?:\.\d+)?", arg)
            await asyncio.sleep(min(5.0, float(m.group(0)) if m else 1.0))
            await self._look(after=self.acted)
            return Outcome(f"Waited.{self._loading()} " + s.changes(), changed=s.changed)
        item = to = None
        direction = ""
        if name in ("CLICK", "DOUBLECLICK", "RIGHTCLICK"):
            if re.fullmatch(r"x\s*,\s*y", arg.strip(), re.IGNORECASE):
                return Outcome("x,y stands for two numbers from 0 to 1000: how far across and down the picture. Or use a number from the list.", ok=False, changed=False)
            m = re.match(r"^(\d{1,4})\s*,\s*(\d{1,4})$", arg)
            if m and self.picture_frame:  # a place in the picture (0 to 1000), for what has no number
                fx, fy, fw, fh = self.picture_frame
                self.spot = (fx + min(1000, int(m.group(1))) / 1000 * fw, fy + min(1000, int(m.group(2))) / 1000 * fh)
                item = s.at(fx + min(1000, int(m.group(1))) / 1000 * fw, fy + min(1000, int(m.group(2))) / 1000 * fh)
            else:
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
        elif name == "TYPE" and re.fullmatch(r"#\d+\s*[:|,]?", arg) and (f := s.find(arg.rstrip(" :|,"))) is not None and f.kind in FIELDS:
            # No text: it wants the field left as it is. That was a click on it, three times in a row for one optional field.
            return Outcome(f"{f.line()} stays as it is. Go on with the next thing.")
        elif name == "TYPE" and re.match(r"^#\d+\s*[:|,]?\s+\S", arg):  # "[TYPE:#4 buy eggs]": the field, then the text
            num, arg = re.match(r"^(#\d+)\s*[:|,]?\s+(.*)$", arg).groups()
            f = s.find(num)
            if f is not None and f.kind not in FIELDS and words_of(arg) == words_of(f.label):
                return await self._step("CLICK", num)  # "[TYPE:#14 Sometimes]" for the answer "Sometimes": that one
            if (f is None or f.kind == "text") and len(own := s.fields()) == 1:
                f, num = own[0], f"#{own[0].n}"  # the heading above it was meant, or a number too few: there is only this one
            if f is None or f.kind not in FIELDS:
                fields = "; ".join(i.line() for i in s.fields()[:6]) or "none here"
                return Outcome(f"{num} is {'not on this screen' if f is None else 'no text field: ' + f.line()}. Text fields: {fields}.", ok=False, changed=False)
            if _PASSWORD.search(f"{f.label} {f.near}"):
                return Outcome("That is a password field. Only the user types passwords. ASK them to do it.", ok=False, changed=False)
            if f.kind == "field" and re.sub(r"^now:? ", "", f.state) == arg:
                return Outcome(f'{f.line().split(" (")[0]} says exactly that already. {"If it still has to be entered, [KEY:return] does that. " if self.proof.typed else ""}Go on with what comes next.', changed=False)
            if not f.focused:
                res = await self._drive(P.DriveAction(request_id="", action="click", **self._aim(f)), f)
                await self._look(after=self.acted, expect="focused")  # it has the keyboard now, not whatever had it before
                if not res.ok or s.focused is None or s.how == "nothing":
                    return Outcome(f"Could not type into {f.line()}: {res.error or 'clicking it did not put the keyboard there'}. {s.changes()}", ok=False, changed=False)
            f = s.find(num) or f
            self.typed_into = 0
            if f.kind in ("field", "search field") and f.state.startswith("now"):  # "type X into #14" means X, not what was there plus X
                await self._drive(P.DriveAction(request_id="", action="key", combo="cmd+a"))
        if item is None and name in ("CLICK", "DOUBLECLICK", "RIGHTCLICK", "DRAG"):
            self.invented += 1
            return Outcome(f"There is no {arg.split('>')[0].strip()} on this screen now. Use a number from the newest list, or FIND it.", ok=False, changed=False)
        sw = s.switch_for(self.goal)
        if name == "CLICK" and sw is not None and item is sw[0] and item.state == sw[1]:
            return Outcome(f"{item.line()} is already how the user wants it, so it was not clicked.", changed=False)
        if name == "CLICK" and item is not None and item.kind in FIELDS and item.focused and self.proof.typed and item.state.startswith("now"):
            return Outcome(f"The cursor is in {item.line().split(' (')[0]} already, and what you typed is there. It is not entered yet: [KEY:return] does that, or the button for it.", changed=False)
        if name == "CLICK" and item is not None and item.kind == "option" and item.state == "on":
            return Outcome(f"{item.line()} is chosen already, so it was not clicked. Go on with what comes after it.", changed=False)
        if self.deep and item is not None and item.bar and name == "CLICK" and not self.spot:
            return Outcome(f"Not clicked: {item.line()} belongs to the browser and leaves the page. What you mean on the page has another number, or none: "
                           "then click it by its place in the picture, [CLICK:x,y].", ok=False, changed=False)
        if item is not None and item.state == "greyed out" and name == "CLICK":
            return Outcome(f'"{item.label}" is greyed out, so clicking it does nothing.', ok=False, changed=False)

        if name == "MENU":
            path = s.menu(arg)
            if path is None and (own := s.find(arg.split(">")[0])) is not None and own.kind == "menu button" and not own.bar:
                return await self._step("CLICK", f"#{own.n}")  # a list on the page, not the menu bar: open it
            if path is None:
                self.invented += 1
                return Outcome(f'There is no menu command "{arg}". {s.instead(arg)}', ok=False, changed=False)
            arg = path
        if name in ("TYPE", "ENTER") and len(arg.split()) > 3 and words_of(arg) == words_of(self.goal):
            self.want_look = "stuck"  # it had no idea what to type: look, and work out how this is used
            return Outcome("Not typed: that is the goal itself, not something this screen asks for.", ok=False, changed=False)
        arg = " ".join(arg.split("\n")) if name in ("TYPE", "ENTER") else arg
        scene = guard.Scene(app=s.app, bundle=s.bundle, window=s.window, goal=self.goal, typed=self.proof.typed,
                            field_text=(s.focused.value if s.focused else ""), in_field=s.in_field, search_field=s.search_field, selected=self.selected,
                            labels=[i.label for i in s.items if i.kind == "button"], asks=[i.label for i in s.items if i.area == "dialog"])
        risk = guard.step_risk(name, arg, item, to, scene)
        if risk is not None and not guard.asked_for(risk, self.goal, self.said):
            if guard.theirs(risk, self.said) and "theirs" in self.warned and self.worked:  # told once, and pressed again
                self.over = await self._end("It's ready. I left the last step to you.")
                return Outcome("", ok=True, changed=False)
            if guard.theirs(risk, self.said):  # "don't order yet", "I'll order it myself"
                self.warned.add("theirs")
                self.done_on = self.screen.state()  # nothing more has to change for DONE to be true
                return Outcome('Not pressed: the user keeps that for themselves. If the rest of the goal is there, write DONE with what is ready now, and that this last step is theirs.', ok=True, changed=False)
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

        said = (f"#{item.n}, seen in the picture," if item is not None and item.kind == "shape" else
                f'"{item.label}"' if item is not None and not item.unnamed else "it")
        say = ""
        if name in ("CLICK", "DOUBLECLICK", "RIGHTCLICK"):
            action = {"CLICK": "press" if item.ax_id is not None else "click", "DOUBLECLICK": "double_click", "RIGHTCLICK": "right_click"}[name]
            res = await self._drive(P.DriveAction(request_id="", action=action, **self._aim(item)), item)
            self.selected = item.label if res.ok and not item.unnamed else self.selected
            if res.ok and not item.unnamed:
                self.proof.pressed.add(item.label)
            did = {"CLICK": "Clicked", "DOUBLECLICK": "Double-clicked", "RIGHTCLICK": "Right-clicked"}[name] + f" {said}"
            say = f"{item.label.rstrip(' .,:;!?…')}." if name == "CLICK" and not item.unnamed and item.kind not in FIELDS and item.kind not in ("shape", "spot") and len(item.label) < 30 and not re.search(r"[@/_]|\d{3}|\w\.\w", item.label) else ""
        elif name == "DRAG":
            b = self._aim(to)
            res = await self._drive(P.DriveAction(request_id="", action="drag", **self._aim(item), to_x=b["x"], to_y=b["y"],
                                                  to_ax_id=b.get("ax_id"), to_role=b["role"], to_label=b["label"]))
            did = f'Dragged {said} to "{to.label}"'
        elif name == "SCROLL":
            res, did = await self._scroll(direction, item), f"Scrolled {direction}"
        elif name in ("TYPE", "ENTER", "KEYS"):
            wants_enter = name == "ENTER"
            here, searching = next((i for i in s.items if i.focused), None), s.search_field
            if not s.fields() and (not s.in_field or s.in_bar and self.deep and not _ADDRESS.match(arg)):
                # Nothing to type into, only a page (a game, a canvas, a viewer): it may take the keys itself. This used to
                # answer "click a field first" and name the address bar, and the word meant for a game went there.
                name = "KEYS"
                arg = arg + (" enter" if wants_enter else "")
            if name == "TYPE" and not s.in_field and len(own := [i for i in s.fields() if not i.bar]) == 1:
                return await self._step("TYPE", f"#{own[0].n} {arg}")  # there is only one place it can go
            if name != "KEYS" and s.in_bar and self.deep and not _ADDRESS.match(arg):
                fields = "; ".join(i.line() for i in s.fields()[:6])
                return Outcome(f"Not typed: that is the browser's address bar, which leaves the page. On the page there is {fields}. Is typing what this screen needs?", ok=False, changed=False)
            if name == "KEYS":
                return await self._keys(arg)
            if wants_enter and self.proof.typed == arg and here is not None and here.n == self.typed_into:
                return await self._step("KEY", "return")  # it is in there already: what is left of "type it and press return"
            if here is not None and here.kind == "field" and not s.search_field and here.n == self.typed_into and here.state.startswith("now"):
                return Outcome(f"You already typed into {here.line()}. For the next one press [KEY:tab] or click its field first.", ok=False, changed=False)
            if s.focused is not None and s.focused.secure or here is not None and _PASSWORD.search(f"{here.label} {here.near}"):  # by its name too: that it is secure may be told late
                return Outcome("That is a password field. Only the user types passwords. ASK them to do it.", ok=False, changed=False)
            res = await self._drive(P.DriveAction(request_id="", action="type_text", text=arg))
            did = f'Typed "{arg[:80]}"'
            self.proof.typed = arg if res.ok else self.proof.typed
            self.proof.texts |= {arg} if res.ok else set()
            self.typed_into = here.n if res.ok and here is not None else 0
            self.proof.entered = ""
            if name == "ENTER" and res.ok:
                await self._look(after=self.acted, expect="text", text=arg)  # return is only pressed on what is really there
                if s.how == "nothing":
                    return Outcome(f"{did}, but it does not show anywhere, so return was not pressed. {s.changes()}", ok=False, changed=False)
                res = await self._drive(P.DriveAction(request_id="", action="key", combo="return"))
                did += " and pressed return"
                self.proof.typed, self.proof.entered = "", "" if searching else arg  # what was searched for is not something added
        elif name == "MENU":
            path = re.sub(r"\s*\((?:cmd|ctrl|option|shift)\+[^)]*\)\s*$", "", arg)
            res = await self._drive(P.DriveAction(request_id="", action="menu", path=path))
            did = f"Chose {path}"
            say = f"{path.split('>')[-1].strip().rstrip('.…')}."
        else:  # KEY
            combo, searching = guard.combo_key(arg), s.search_field
            if combo == "return" and not any(i.focused for i in s.items) and len(held := self._held()) == 1:  # it had clicked something else since
                await self._drive(P.DriveAction(request_id="", action="click", **self._aim(held[0])), held[0])
                await self._look(after=self.acted, expect="focused")
            res = await self._drive(P.DriveAction(request_id="", action="key", combo=combo))
            did = f"Pressed {combo}"
            self.typed_into = 0 if combo in ("cmd+a", "tab", "cmd+z") else self.typed_into
            if combo in ("return", "escape"):
                self.proof.typed, self.proof.entered = "", self.proof.typed if combo == "return" and not searching else ""
        if self.stopped():
            return Outcome("Stopped.", ok=False, changed=False)
        if not res.ok:
            why = res.error or "it did not work"
            if name in ("TYPE", "ENTER"):
                fields = [i.line() for i in s.fields()][:6]
                why += ". Click one of these first: " + "; ".join(fields) if fields else ". There is no text field here. [KEYS:...] presses keys on the page itself"
            await self._look()
            return Outcome(f"{did.replace('Clicked', 'Could not click').replace('Typed', 'Could not type')}: {why}. {s.changes()}"
                           if not did.startswith(("Scrolled", "Pressed", "Chose", "Dragged", "Double", "Right"))
                           else f"That did not work ({did.lower()}): {why}. {s.changes()}", ok=False, changed=False)
        expect = self._expected(name, item)
        await self._look(after=self.acted, expect=expect, text=arg if expect == "text" else "")
        text, changed = self._went(did, expect, item)
        if name == "TYPE" and s.how != "confirmed" and not s.shows(arg):
            text += "\nThe text does not show on the screen, so it may not have gone in. Click the right field and type again."
            changed = False
        elif name == "TYPE" and res.ok and [i.kind for i in s.fields()] == ["field"] and self._takes_it() is None and not s.search_field:
            text += "\nIt is typed, not entered yet: [KEY:return] does that."  # the only field, and no button for it: a new entry in a list
        elif not changed and item is not None and item.state in ("on", "off") and name == "CLICK":
            text += " It may need another way: a menu, or the keyboard."
        elif not changed and name == "KEY" and "+" in arg:
            text = f"{did}: all of its text is selected now, and typing or [KEY:delete] replaces it." if arg == "cmd+a" and s.in_field else f"{text} {arg} does nothing here."
        return Outcome(text, changed=changed, say=say)

    async def _keys(self, arg: str) -> Outcome:
        """[KEYS:crate enter]: press keys on the page or app itself, no text field needed. Words are pressed letter by
        letter, names (enter, up, space) as that key. If the page does not react and shows its own keys, those are
        clicked instead. Calls: guard.step_risk, _permit, _drive, _look."""
        s = self.screen
        if s.focused is not None and s.focused.secure:
            return Outcome("That is a password field. Only the user types passwords. ASK them to do it.", ok=False, changed=False)
        if s.in_bar:  # the page has to have the keyboard, not the address bar
            await self._drive(P.DriveAction(request_id="", action="key", combo="escape"))
            if s.page is not None:
                x, y, w, h = s.page
                await self._drive(P.DriveAction(request_id="", action="click", display_id=s.display_id, x=x + w - 24, y=y + h * 0.5))
        parts = [t for t in re.split(r"[\s,]+", arg.strip()) if t]
        if len(parts) == 1 and re.match(r"^(?:cmd|command|ctrl|control|option|alt|shift)\+", parts[0], re.IGNORECASE):
            return await self._step("KEY", parts[0])  # a shortcut, with the guard for shortcuts
        if not parts or len(parts) > 40:
            return Outcome("Write the keys for one move, at most 40.", ok=False, changed=False)
        risk = None
        if any(t.lower() in ("enter", "return") for t in parts):
            risk = guard.step_risk("KEY", "return", None, None, guard.Scene(
                app=s.app, bundle=s.bundle, window=s.window, goal=self.goal, typed=arg, in_field=s.in_field, labels=[i.label for i in s.items if i.kind == "button"]))
        if risk is not None and (not guard.asked_for(risk, self.goal, self.said) or not await self._permit(risk)):
            self.declined = guard.asked_for(risk, self.goal, self.said)
            return Outcome("Not done: the user did not ask for that.", ok=False, changed=False)

        async def press(token: str) -> P.DriveResult:
            """One word or key. Calls: _drive."""
            k = words.KEY_NAMES.get(token.lower())
            return await self._drive(P.DriveAction(request_id="", action="key", combo=k) if k else P.DriveAction(request_id="", action="keys", text=token))

        def on_screen(tokens: list[str]) -> list[Item]:
            """The page's own keys for these tokens, [] if one is missing. Calls: ScreenContext.keys."""
            ks = s.keys()
            want = [c for t in tokens for c in ([words.KEY_NAMES[t.lower()].replace("return", "enter").replace("delete", "backspace")] if t.lower() in words.KEY_NAMES else t.lower())]
            return [ks[c] for c in want] if want and all(c in ks for c in want) else []

        before, where = {i.n: i.line() for i in s.items}, (s.app, s.window)
        for n, t in enumerate(parts):
            res = await press(t)
            if self.stopped():
                return Outcome("Stopped.", ok=False, changed=False)
            if not res.ok:
                return Outcome(f"Could not press {t}: {res.error}.", ok=False, changed=False)
            if n == 0:
                await self._look(after=self.acted)
                if not s.changed and on_screen(parts):  # it only listens to its own keys
                    for i in on_screen(parts):
                        res = await self._drive(P.DriveAction(request_id="", action="press" if i.ax_id is not None else "click", **self._aim(i)))
                        if self.stopped() or not res.ok:
                            return Outcome(f"Could not press {i.label}: {res.error}.", ok=False, changed=False)
                    break
        await self._look(after=self.acted)
        s._before, s._where = before, where  # one report for the whole run of keys
        return Outcome(f"Pressed {' '.join(parts)} on the {'page' if s.page is not None else 'app'}.{self._loading()} {s.changes()}", changed=s.changed)

    def _aim(self, i: Item) -> dict[str, Any]:
        """A target as the shell needs it to find it again. Calls: nothing."""
        x, y = i.center
        return {"display_id": self.screen.display_id, "x": x, "y": y, "ax_id": i.ax_id, "role": i.role, "label": i.raw, "was": i.state if i.state in ("on", "off") else None}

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

    async def _drive(self, msg: P.DriveAction, item: Item | None = None) -> P.DriveResult:
        """One action in the shell, with the brake armed (moving the mouse or Esc stops everything). The shell does nothing
        when the window, the focus or the target (item) changed after the last look, for instance because the action before
        took effect late: then Clack looks again, and does it only if all of that is still as the model read it.
        Calls: send(DriveSessionMsg), ShellRequests.ask, _look."""
        if not self.driving:
            self.driving = True
            await self.send(P.DriveSessionMsg(active=True, job_id=self.turn_id))
        msg.request_id = _id("drv")
        msg.pid = self.screen.pid or None
        t0 = time.monotonic()
        res = await self.requests.ask(msg, timeout=12 + len(msg.text or "") * 0.02)
        self.spent["act"] += time.monotonic() - t0
        if not res.ok and res.error == "changed" and not self.stopped():
            s = self.screen
            read = ([i.line() for i in s.items if item is not None and i.n == item.n], s.window, s.focused and s.focused.frame)
            await self._look()
            now = ([i.line() for i in s.items if item is not None and i.n == item.n], s.window, s.focused and s.focused.frame)
            if now != read:
                return P.DriveResult(request_id=msg.request_id, ok=False, error="the screen changed just before that, so it was not done")
            msg = msg.model_copy(update={"request_id": _id("drv"), "force": True, "pid": s.pid or None})
            res = await self.requests.ask(msg, timeout=12 + len(msg.text or "") * 0.02)
        self.acted = msg.request_id if res.ok else self.acted
        return res

    async def _permit(self, risk: guard.Risk) -> bool:
        """Ask the user before something that cannot be undone. True if they allowed it. Nobody answering is a no.
        Calls: actions.permission."""
        about = f"{risk.kind}:{self.selected}" if self.selected else ""
        if (risk.allow_task and risk.kind in self.allowed) or about in self.allowed:
            self.proof.kinds.add(risk.kind)
            return True
        decision = await permission(self.requests, self.send, self.say, risk, lambda rid: setattr(self, "asking", rid))
        if decision == "always" and risk.allow_task:
            self.allowed.add(risk.kind)
        if decision in ("once", "always") and about and risk.kind == "delete":
            self.allowed.add(about)  # they said yes to deleting this very thing: another way to do it needs no second yes
        if decision in ("once", "always"):
            self.proof.kinds.add(risk.kind)
        return decision in ("once", "always")

    async def stop_driving(self) -> None:
        """The task is over: the mouse is just the user's again. Calls: send(DriveSessionMsg)."""
        if self.driving:
            self.driving = False
            await self.send(P.DriveSessionMsg(active=False, job_id=self.turn_id))


def _steps_in(text: str) -> tuple[list[str], int]:
    """The numbered steps in a plan, and where they start in it: "1. Open the page 2. Play" -> both. Only a list that
    counts up from 1 ("#17" and "3.5" are not steps). Calls: nothing."""
    marks: list[re.Match] = []
    for m in re.finditer(r"(?:(?<=\s)|^)\(?(\d)[.)]\s+(?=\S)", text):
        if int(m.group(1)) == len(marks) + 1:
            marks.append(m)
    ends = [m.start() for m in marks[1:]] + [len(text)]
    todo = [re.sub(r"^\([^)]*\)\s*|\*+", "", text[m.end():e]).strip(" .;,-") for m, e in zip(marks, ends)]
    return ([re.split(r"(?<=[a-z])\.\s", t)[0][:120] for t in todo if t], marks[0].start()) if len(marks) > 1 else ([], len(text))


def _digit_word(i: Item) -> bool:
    """A readout that means something by itself ("18°", "Cart: 1 items"), unlike a move counter. Calls: nothing."""
    return not re.search(r"\b(?:moves?|clicks?|time|seconds?|mistakes?|score)\b", i.label, re.IGNORECASE)



def _id(kind: str) -> str:
    """A fresh request id. Calls: uuid."""
    return f"{kind}_{uuid.uuid4().hex[:8]}"


def act_params(sampling: dict) -> GenParams:
    """Sampling for picking actions: always the best one (a choice, not prose: at 0.2 "the first video" was sometimes the
    second), no penalty for repeating "[CLICK:#".
    Calls: GenParams.from_sampling."""
    return GenParams.from_sampling(sampling, max_tokens=400, temperature=0.0, presence_penalty=0.0, answer_prefix=PREFIX)
