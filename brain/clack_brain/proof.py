"""Is it really done? What the act loop believes when the model says so, decided in code from what was done and what is there.

The model's word is not enough: it said "Survey email is deleted" after selecting it, "sound is muted" when nothing had been done about the
sound, and "I won" under "Game over". Faster replies made this more likely, not less. No app, site or game is described here.

Calls: intent, screen_context (ScreenContext, relevance).
Needs: to be told about every step (did) and every text typed (typed, entered).
Used by: act.py (ActLoop), tests/test_act.py.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from . import intent
from .screen_context import FIELDS, Item, ScreenContext, relevance

_ADDS = re.compile(r"^(?:add|put|write|create|make|remind|jot|note|enter|new)\b", re.IGNORECASE)
_PRESSES = re.compile(r"^(?:click|press|tap|hit|push)(?: on)? (?:the )?(?P<what>.+?)(?: (?:button|link|tab|icon))?$", re.IGNORECASE)
# What a page says when it took something: enough to end a form without looking at a picture of it.
_THANKS = re.compile(r"\b(?:thank you|thanks for|saved|sent|submitted|success(?:ful|fully)?|confirmed|completed|added|booked|reserved|signed up|updated|received)\b", re.IGNORECASE)
FILE_NAME = re.compile(r"[\w-]+(?: [\w-]+)?\.(?:pdf|docx?|xlsx?|pptx?|txt|md|csv|png|jpe?g|gif|heic|mov|mp[34]|zip|dmg|pages|numbers|key)\b", re.IGNORECASE)
# "I won" has to be what the screen says: the model lost a game, read "Game over", and announced a win.
_WON = re.compile(r"\b(?:won|wins?|winning|victory|beat|solved|guessed (?:it|the word))\b", re.IGNORECASE)
_WON_SIGN = re.compile(r"\b(?:you win|you won|won|winner|win|victory|congratulations|congrats|well done|solved|splendid|genius|magnificent|impressive|great job|phew|you made it)\b", re.IGNORECASE)
_LOST = re.compile(r"\b(?:game over|you (?:lose|lost)|better luck|out of (?:tries|moves|lives|time)|(?:the )?(?:word|answer) was [\w-]+|try again|defeat|it's a draw)\b", re.IGNORECASE)
_ADMITS = re.compile(r"\b(?:not|lost|lose|draw|over|out of|fail\w*|without)\b|n't\b", re.IGNORECASE)  # says it did not work out
# What "done" may claim only if it was done (guard.Risk.kind), or if the screen says so.
_CLAIMS = {"delete": re.compile(r"\b(?:deleted|removed|erased|trashed|thrown away|got rid of|(?:in|to) the (?:trash|bin))\b", re.IGNORECASE),
           "send": re.compile(r"\b(?:sent|posted|published|submitted)\b", re.IGNORECASE), "money": re.compile(r"\b(?:bought|paid|purchased|ordered|order (?:is |was |has been )?placed|placed (?:the|your|an|my) order)\b", re.IGNORECASE)}
# "play the first one": it has no name that could show up in what was done.
_POINTS = re.compile(r"\b(?:it|this|that|them|these|those|ones?|first|second|third|last|next|top|links?|results?)\b", re.IGNORECASE)
_TAKES_AWAY = re.compile(r"\b(?:clear|delete|remove|take out|empty|trash|discard|erase|dismiss|archive|less|-)(?:\b|$)", re.IGNORECASE)
_SAYS_NOTHING = set("here this that these those with from have there page screen shows says your found looked done been what when which where want wants".split())
ACTS_ON = re.compile(r"^(?:please )?(?:archive|delete|remove|open|star|flag|pin|mute|move|copy|duplicate|rename|print|forward|cancel|close|play|book|reserve|buy|order|get rid of)\b", re.IGNORECASE)
_NOT_ALL = re.compile(r"\b(?:one|an?|this|that|first|second|third|last|next|latest|newest|oldest|any|some|two|three|four|five|\d+|only|except|but)\b", re.IGNORECASE)
# Words of a goal that say what to do with the thing, not which thing.
_PLAIN = {"remind", "reminder", "reminders", "please", "note", "list", "calendar", "that", "says", "with", "called", "named", "create", "make", "write", "todo", "this", "here"}


def words_of(s: str) -> list[str]:
    """Lower-case words. Calls: nothing."""
    return re.findall(r"\w+", s.lower())


@dataclass
class Proof:
    """The evidence collected during one task. Calls: nothing."""

    goal: str
    parts: list[str] = field(default_factory=list)  # what the goal asks for, from its words (intent.parts)
    record: str = ""  # what the steps did and what the screen showed after them
    kinds: set[str] = field(default_factory=set)  # what was done of the things that need a yes (guard.Risk.kind)
    typed: str = ""  # typed and not entered yet
    entered: str = ""  # the text that was typed and entered last
    texts: set[str] = field(default_factory=set)  # every text this task typed
    lost: str = ""  # the screen's words for a loss that "done" kept quiet about
    told_unseen: bool = False  # that what the goal names was never there
    told_answer: bool = False  # that the answer itself has to be in DONE
    told_enter: bool = False  # that a typed text still has to be entered
    pressed: set[str] = field(default_factory=set)  # the names of the buttons that were pressed and did something
    told_rest: set[str] = field(default_factory=set)  # which ones of several it was asked about: once each

    def did(self, arg: str, text: str) -> None:
        """A step worked: remember what it was and what was seen after it. Calls: nothing."""
        self.record = f"{self.record}\n{arg} {text}"[-20_000:]

    def admits(self, text: str) -> bool:
        """Does "done" say itself that it did not work out? Calls: nothing."""
        return _ADMITS.search(text) is not None

    def doubt(self, text: str, screen: ScreenContext, last: Any, worked: int, tried: bool) -> str | None:
        """Is "done" true, as far as the screen can tell? None if so, else what to tell the model.
        Calls: ScreenContext.switch_state."""
        already = re.search(r"\balready\b", text, re.IGNORECASE)
        if self._read_off(text, " ".join(i.label for i in screen.items if not i.bar)):
            return None  # the last step need not have changed anything: it was only looked up
        wrong = screen.switch_state(self.goal)
        if wrong is not None:
            return f'Not done: {wrong[0].line()} is still {wrong[0].state}, and the goal needs it {wrong[1]}.'
        said = " ".join(i.label for i in screen.items if not i.bar)
        if _WON.search(text) and not re.search(r"\b(?:not|n't|lost|lose|draw|didn)", text, re.IGNORECASE) and (_LOST.search(said) or not _WON_SIGN.search(said)):
            sign = _LOST.search(said)
            return (f'Not true: the screen says "{sign.group(0)}", which is not a win. ' if sign else "Not shown: nothing on the screen says it was won. ") + (
                "If it is over, say DONE with how it really ended. If there is another try, take it.")
        lost = _LOST.search(said)
        if lost and lost.group(0).lower() != "try again" and tried and not self.lost and not _ADMITS.search(text):
            self.lost = lost.group(0)
            return f'The screen says "{lost.group(0)}", so it ended without success. Tell the user that plainly in DONE.'
        if last is not None and not last.ok:
            return "Not done: the last action failed, so the goal is not reached yet. Try another way, or FAIL with the reason."
        if intent.asks_to_know(self.goal) and not self.told_answer and not _ADMITS.search(text):
            self.told_answer = True  # once: "Parcel KX204 is tracked" is no answer
            return "The user wants to know something: say in DONE what it is, as the screen shows it. If it is not on the screen yet, find it first."
        if not worked and not already:
            return "Not done: nothing has been done yet. Take the first step."
        here = next((i for i in screen.items if i.focused), None)
        if self.typed and here is not None and here.kind == "field" and words_of(self.typed) == words_of(here.state.removeprefix("now")) and not self.told_enter:
            self.told_enter = True  # once: a form that is only to be filled in is done like this
            return f'Not done yet: "{self.typed[:60]}" is only typed into {here.line().split(" (")[0]}, not entered. [KEY:return] enters it, or the button for it.'
        missing = "" if already else self._unproven(text, screen)
        if missing:
            return missing
        if last is not None and not last.changed and not already:
            return "Your last action changed nothing on the screen. If the goal is visibly reached, say which thing shows it; otherwise try another way."
        return None

    def _unproven(self, text: str, screen: ScreenContext) -> str:
        """What "done" claims without a trace in what was done: something deleted, sent or paid (a mail was only selected, and
        "deleted"), a part of the goal nothing was done for ("... and the sound is muted"), a file name that never showed up. "" when all
        is accounted for. Calls: relevance."""
        for kind, claim in _CLAIMS.items():
            m = next((m for m in claim.finditer(text) if not re.search(r"\b(?:not|never|nothing|without|before|until|to be|will be|can be|\w+n[’']t)\b(?:\W+\w+){0,3}\W*$", text[: m.start()], re.IGNORECASE)), None)
            if m and kind == "delete" and any(_TAKES_AWAY.search(p) for p in self.pressed):
                continue  # "Clear finished" was pressed. Told "not true yet", it ticked off what was not finished, to have something to clear
            if m and kind not in self.kinds and not claim.search(re.sub(r"recently deleted", "", self.record, flags=re.IGNORECASE)):
                return f'Not true yet: no step so far did that ("{m.group(0)}"). ' + ("Selecting something is not deleting it. " if kind == "delete" else "") + "Do it now, with the button, menu or key for it."
        for part in self.parts if len(self.parts) > 1 else []:
            ws = [w for w in words_of(part) if len(w) > 2 and w not in _PLAIN]
            if ws and not _POINTS.search(part) and not any(relevance(self.record, [w]) for w in ws):
                return f'Not done yet: nothing was done for this part of the goal: "{part}". Do it now, and do not undo the rest.'
        if ACTS_ON.match(self.goal) and not self.told_unseen and (unseen := screen.never_seen()):
            self.told_unseen = True  # once: it may go by another name
            return f'Not shown: nothing with "{unseen[0]}" has been on the screen in this task. If it is the right one all the same, write DONE and say what it is called here. If it was something else, say that plainly in FAIL.'
        if (rest := self._more_of_them(screen)) is not None:
            return f'Not all of them yet: {rest.line()} is still there. Do that one too, or say in DONE why it is not one of them.' if (key := f"{rest.label} {rest.near}") not in self.told_rest and not self.told_rest.add(key) else ""
        for name in (x.split()[-1] for x in FILE_NAME.findall(self.goal)):  # "to rome.png": its last word is surely part of the name
            if name.lower() not in self.record.lower() and not screen.shows(name):
                return f'Not shown: "{name}" is nowhere to be seen. Check what is really there.'
        return ""

    def _read_off(self, text: str, said: str) -> bool:
        """An answer that only had to be read: the goal asks to know something, the answer says more than the goal did, and its numbers are on
        the screen, or one of its new words if it has none ("Monday"). "Platform 7" was right, and was refused five times because nothing had been clicked. Calls: intent.asks_to_know."""
        there, new = set(words_of(said)), [w for w in words_of(text) if w not in words_of(self.goal) and (len(w) > 3 or w.isdigit())]
        numbers = [w for w in new if w.isdigit()]
        return intent.asks_to_know(self.goal) and all(w in there for w in numbers) and (bool(numbers) or any(w in there and w not in _SAYS_NOTHING for w in new))

    def _more_of_them(self, screen: ScreenContext) -> Item | None:
        """The goal is about several things ("archive all the newsletters"), and one of them still has the button that was pressed for the others: it
        said "all are archived" with the third one in front of it. Calls: nothing."""
        many = {w[:-1] for w in words_of(self.goal) if len(w) > 4 and w.endswith("s") and not w.endswith("ss") and w not in _PLAIN}
        if not many or _NOT_ALL.search(self.goal):
            return None
        for i in screen.items:
            if not i.bar and i.label in self.pressed:
                around = {w for x in screen.items if x is i or i.row and x.row == i.row for w in words_of(f"{x.label} {x.near if x is i else ''}")}
                if any(w in many or w.removesuffix("s") in many for w in around - set(words_of(i.label))):
                    return i
        return None

    def reached(self, screen: ScreenContext, last: Any, clicked: str) -> str:
        """What to say when the screen shows plainly that the goal is reached; "" when the model has to judge. Only when every word of the
        goal is accounted for: something added ("remind me to buy stamps": it is on the list now), or something clicked. The model went on
        after both, and ticked off the reminder it had just made. Calls: intent.clean."""
        if len(self.parts) > 1 or last is None or not last.ok or not last.changed:
            return ""
        goal = intent.clean(self.goal).strip(" .!")
        if self.entered and _ADDS.match(goal):
            left = [w for w in words_of(goal) if w not in words_of(self.entered) and len(w) > 3 and w not in _PLAIN]
            there = next((i for i in screen.items if not i.focused and i.kind not in FIELDS and words_of(i.label) == words_of(self.entered)), None)
            return f"{there.label} is there now." if there is not None and not left else ""
        m = _PRESSES.match(goal)
        if m and clicked and words_of(m.group("what")) == words_of(clicked):
            return f"I clicked {clicked}."
        return ""

    def thanked(self, screen: ScreenContext) -> bool:
        """Did the page just say it took it ("Thank you! You are signed up.")? Then nobody has to look at a picture of it. Never for what only a picture shows: "well done" is not a solved puzzle. Calls: intent.needs_eyes."""
        return not intent.needs_eyes(self.goal) and any(i.n not in screen._before and not i.bar and i.kind == "text" and _THANKS.search(i.label) for i in screen.items)
