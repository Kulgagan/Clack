"""What worked before: the steps of a finished task, so that the same words are done without the model next time.

A routine is kept only when the task was finished and checked. Steps are kept by meaning (the button "Archive" in the toolbar),
never by place on the screen. Kept out:
  - tasks where anything was typed: no password, message or name can get in here
  - goals that point at something ("the first one", "this", "today's"): they mean another thing next time
  - names from the screen that the user did not say themselves, unless it is a control (a mail's subject is not Clack's to keep)
Playing one back is ActLoop._replay: every step is an ordinary step, with its question, its check and the brake. At the first thing that
is not as it was, the model takes over, and the routine is forgotten.

They are in one file a person can read and delete: <data folder>/routines.json.

Calls: files.read_text / write_text, intent.clean.
Needs: nothing.
Used by: act.py (ActLoop), turn.py (one Routines for the app's life), tests/test_routines.py.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import files, intent

MOST = 200  # the ones not used for longest go first
LONGEST = 8  # steps; a longer task is not a habit
CONTROLS = {"button", "menu button", "menu item", "checkbox", "switch", "option", "tab", "link", "row", "menu"}
# A goal with one of these is about whatever is there at that moment.
_MOVING = re.compile(r"\b(?:it|this|that|these|those|them|here|there|ones?|first|second|third|last|next|previous|top|bottom|other|another|new(?:est)?|latest|recent|oldest|unread|all|every|each|any|some|random"
                     r"|today|tomorrow|yesterday|tonight|now|again|cheap(?:est)?|best|big(?:gest)?|small(?:est)?|more|less|up|down|toggle|flip)\b", re.IGNORECASE)


@dataclass
class Step:
    """One step by meaning. do: the action's tag. name, kind, area, near: what it was aimed at, and what that stands next to when its name
    is not enough. state: what a switch was at before. arg: a menu path, a key, a direction, an app. Calls: nothing."""

    do: str
    arg: str = ""
    name: str = ""
    kind: str = ""
    area: str = ""
    near: str = ""
    state: str = ""


@dataclass
class Routine:
    """What was asked, in which app it began, the steps, what was said at the end and which controls were there then. Calls: nothing."""

    goal: str
    app: str
    steps: list[Step]
    said: str
    signs: list[str] = field(default_factory=list)
    worked: int = 1
    used: float = 0.0


def key(goal: str) -> str:
    """The same order in other clothes is the same order ("Clack, turn on X please"). Calls: intent.clean."""
    words = re.sub(r"[^\w]+", " ", intent.clean(goal).lower()).strip()
    return re.sub(r"(?:\s+(?:please|for me|thanks|thank you))+$", "", words)


def lasting(goal: str) -> bool:
    """Will these words mean the same next week? Calls: nothing."""
    return bool(key(goal)) and _MOVING.search(goal) is None and "(" not in goal


class Routines:
    """The file, read once and written when something changes. Calls: files."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.all: dict[str, Routine] = {}
        try:
            for r in json.loads(files.read_text(path)) if path.exists() else []:
                one = Routine(**{**r, "steps": [Step(**s) for s in r["steps"]]})
                self.all[self._id(one.goal, one.app)] = one
        except (OSError, ValueError, TypeError, KeyError):  # not ours any more, or damaged: begin again, with the old one kept
            files.set_aside(path)

    @staticmethod
    def _id(goal: str, app: str) -> str:
        return f"{app}|{key(goal)}"

    def find(self, goal: str, app: str) -> Routine | None:
        """The routine for these words in this app. Calls: nothing."""
        return self.all.get(self._id(goal, app)) if lasting(goal) else None

    def learn(self, goal: str, app: str, steps: list[Step | None], said: str, signs: list[str]) -> bool:
        """Keep a finished task, if it is one that may be kept (see the file header). A None among the steps is one that may not.
        Calls: lasting, _write."""
        said_words = set(key(goal).split())
        known = all(s is not None and (not s.name or s.kind in CONTROLS or set(key(s.name).split()) <= said_words)
                    and set(key(s.near).split()) <= said_words for s in steps)
        if not steps or len(steps) > LONGEST or not known or not lasting(goal):
            return False
        old = self.find(goal, app)
        self.all[self._id(goal, app)] = Routine(key(goal), app, list(steps), said, signs[:4], old.worked + 1 if old else 1, time.time())  # type: ignore[arg-type]
        for r in sorted(self.all.values(), key=lambda r: r.used)[: max(0, len(self.all) - MOST)]:
            del self.all[self._id(r.goal, r.app)]
        self._write()
        return True

    def used(self, r: Routine) -> None:
        """It worked once more. Calls: _write."""
        r.worked, r.used = r.worked + 1, time.time()
        self._write()

    def forget(self, r: Routine) -> None:
        """Something was not as it had been: the way there has changed. Calls: _write."""
        self.all.pop(self._id(r.goal, r.app), None)
        self._write()

    def _write(self) -> None:
        """Calls: files.write_text. A full disk loses a head start and nothing else."""
        try:
            files.write_text(self.path, json.dumps([asdict(r) for r in self.all.values()], indent=1, ensure_ascii=False))
        except OSError:
            pass
