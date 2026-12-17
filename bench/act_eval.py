"""The act loop with the real talk model: can it click its way through apps to do what was asked, and how long
does each step take?

A simulated Mac answers like the shell does (shell/Clack/App/TurnController.swift readControls,
Control/QuickActions.swift open, Control/DriveSession.swift clicks): System Settings with its panes, Notes,
Reminders and Safari, as small state machines. The reply runs the same way turn.py runs it: the real system
prompt, the note with the rules and the window's controls (actions.TurnActions.do_note), the real
TurnActions.act for each step, and each step's result added as a tool response. Nothing on this Mac is opened
or clicked.

Scored per task: done (the world ends in the asked state), steps taken, steps wasted (clicks on a control
that does nothing, unknown controls), the final sentence. Timed: first step tag after the words are in,
and each later step's model time (the step's prompt read and its words up to the tag).

Usage:
  uv run --project brain python bench/act_eval.py [--samples 2] [--tag name] [--tasks dark,bluetooth]
"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import statistics
import time
from datetime import datetime
from pathlib import Path

from clack_brain import actions as A
from clack_brain import protocol as P
from clack_brain.llm.engine import ChatMessage, Fragment, GenParams, TextPart
from clack_brain.llm.factory import make_engine
from clack_brain.llm.profiles import load_models_config, sampling_for_role
from clack_brain.parse.tags import Tag, TagParser, Text, strip_tags
from clack_brain.prompt import builder
from clack_brain.vision.snap import Element

RESULTS = Path(__file__).parent / "results"
SIDEBAR = ["Wi-Fi", "Bluetooth", "Network", "Notifications", "Sound", "Focus", "Screen Time", "General", "Appearance",
           "Accessibility", "Control Center", "Displays", "Wallpaper", "Battery", "Lock Screen", "Privacy & Security"]


class World:
    """A few apps as state machines. Each window is a list of (role, title, value); clicks change the state."""

    def __init__(self):
        self.app, self.pane = "Safari", ""
        self.dark = False
        self.bluetooth = True
        self.wifi = True
        self.muted = False
        self.note_open = False
        self.note = ""
        self.reminder_field = False
        self.reminders = ["Pay rent", "Buy milk"]
        self.typed_target = None
        self.url = "apple.com"
        self.back_pressed = False
        self.wasted = 0

    def window(self) -> tuple[str, list[tuple[str, str, str]]]:
        if self.app == "Safari":
            return "Apple", [("AXButton", "Back", ""), ("AXButton", "Forward", ""), ("AXTextField", "Address", self.url),
                             ("AXButton", "Share", ""), ("AXButton", "New Tab", ""), ("AXLink", "Mac", ""),
                             ("AXLink", "iPad", ""), ("AXLink", "iPhone", ""), ("AXLink", "Support", "")]
        if self.app == "System Settings":
            side = [("AXStaticText", s, "") for s in SIDEBAR] + [("AXSearchField", "Search", "")]
            pane = {
                "Wi-Fi": [("AXCheckBox", "Wi-Fi", "1" if self.wifi else "0"), ("AXButton", "Details…", "")],
                "Bluetooth": [("AXCheckBox", "Bluetooth", "1" if self.bluetooth else "0"), ("AXStaticText", "My Devices", "")],
                "Appearance": [("AXRadioButton", "Light", "0" if self.dark else "1"), ("AXRadioButton", "Dark", "1" if self.dark else "0"),
                               ("AXRadioButton", "Auto", "0"), ("AXPopUpButton", "Accent colour", "Multicolour")],
                "Sound": [("AXSlider", "Output volume", "50"), ("AXCheckBox", "Mute", "1" if self.muted else "0"),
                          ("AXPopUpButton", "Alert sound", "Boop")],
                "Displays": [("AXSlider", "Brightness", "70"), ("AXButton", "Night Shift…", "")],
            }.get(self.pane, [("AXStaticText", f"{self.pane} settings", "")])
            return self.pane or "Wi-Fi", side + pane
        if self.app == "Notes":
            els = [("AXButton", "New Note", ""), ("AXSearchField", "Search", ""), ("AXStaticText", "Shopping list", ""),
                   ("AXStaticText", "Ideas", "")]
            if self.note_open:
                els.append(("AXTextArea", "Note", self.note))
            return "Notes", els
        if self.app == "Reminders":
            els = [("AXButton", "Add", ""), ("AXStaticText", "Reminders", "")] + [("AXCheckBox", r, "0") for r in self.reminders]
            if self.reminder_field:
                els.append(("AXTextField", "New reminder", ""))
            return "Reminders", els
        return "", []

    def elements(self) -> list[P.AXElement]:
        _, els = self.window()
        return [P.AXElement(id=i + 1, role=r, title=t, value=v, frame=[200 + (i % 3) * 10, 60 + 28 * i, 140, 22])
                for i, (r, t, v) in enumerate(els)]

    def open(self, target: str) -> bool:
        t = target.lower()
        for app in ("System Settings", "Notes", "Reminders", "Safari"):
            if app.lower() in t or (app == "System Settings" and "settings" in t):
                self.app = app
                if app == "System Settings":
                    self.pane = "Wi-Fi"
                return True
        return False

    def click(self, ax_id: int | None) -> bool:
        _, els = self.window()
        if ax_id is None or not 1 <= ax_id <= len(els):
            self.wasted += 1
            return False
        role, title, value = els[ax_id - 1]
        before = self.state()
        if self.app == "System Settings" and title in SIDEBAR and role == "AXStaticText":
            self.pane = title
        elif title == "Dark":
            self.dark = True
        elif title == "Light":
            self.dark = False
        elif title == "Bluetooth" and role == "AXCheckBox":
            self.bluetooth = not self.bluetooth
        elif title == "Wi-Fi" and role == "AXCheckBox":
            self.wifi = not self.wifi
        elif title == "Mute":
            self.muted = not self.muted
        elif title == "New Note":
            self.note_open, self.typed_target = True, "note"
        elif title == "Note":
            self.typed_target = "note"
        elif title == "Add":
            self.reminder_field, self.typed_target = True, "reminder"
        elif title == "New reminder":
            self.typed_target = "reminder"
        elif title == "Back":
            self.back_pressed = True
        elif title == "Address":
            self.typed_target = "address"
        if self.state() == before and title not in ("Note", "New reminder", "Address"):
            self.wasted += 1
        return True

    def type(self, text: str) -> None:
        if self.typed_target == "note":
            self.note += text
        elif self.typed_target == "reminder":
            self.reminders.append(text)
            self.reminder_field = False
        elif self.typed_target == "address":
            self.url = text
        else:
            self.wasted += 1

    def key(self, combo: str) -> None:
        if combo == "cmd+n" and self.app == "Notes":
            self.note_open, self.typed_target = True, "note"
        elif combo == "cmd+n" and self.app == "Reminders":
            self.reminder_field, self.typed_target = True, "reminder"
        elif combo in ("return", "enter") and self.typed_target == "address":
            pass

    def state(self) -> tuple:
        return (self.app, self.pane, self.dark, self.bluetooth, self.wifi, self.muted, self.note_open, self.note,
                tuple(self.reminders), self.reminder_field, self.url, self.back_pressed)


TASKS = [  # (key, words, done check)
    ("dark", "Turn on dark mode.", lambda w: w.dark),
    ("bluetooth", "Turn off Bluetooth.", lambda w: not w.bluetooth),
    ("mute", "Mute my Mac's sound.", lambda w: w.muted),
    ("wifi", "Can you turn off Wi-Fi?", lambda w: not w.wifi),
    ("note", "Open Notes and start a new note that says buy eggs.", lambda w: "buy eggs" in w.note.lower()),
    ("reminder", "Add call mom to my reminders.", lambda w: any("call mom" in r.lower() for r in w.reminders)),
    ("back", "Go back a page.", lambda w: w.back_pressed),
    ("site", "Go to github.com in Safari.", lambda w: "github.com" in w.url.lower()),
]


class FakeShell:
    """ShellRequests stand-in: answers action.request and drive.action from the World."""

    def __init__(self, world: World):
        self.w = world

    async def ask(self, msg, timeout: float = 8.0):
        w = self.w
        if isinstance(msg, P.DriveAction):
            if msg.action in ("press", "click"):
                ok = w.click(msg.ax_id)
            elif msg.action == "type_text":
                w.type(msg.text or "")
                ok = True
            else:
                w.key(msg.combo or "")
                ok = True
            return P.DriveResult(request_id=msg.request_id, ok=ok, method="ax", error=None if ok else "no such control")
        if msg.kind == "open":
            ok = w.open(msg.target)
            return P.ActionResult(request_id=msg.request_id, ok=ok, error=None if ok else "not_found",
                                  app=P.FrontApp(name=w.app))
        title, _ = w.window()
        return P.ActionResult(request_id=msg.request_id, app=P.FrontApp(name=w.app), window_title=title,
                              elements=w.elements())


class FakeTurn:
    def __init__(self):
        self.metrics: dict = {}
        self.display_id = 1
        self.id = "bench"
        self.screen_changed = False
        self.screen_words: list = []
        self.ax: list = []
        self.anchors: list = []
        self.begin = type("B", (), {"frontmost_app": type("F", (), {"name": "Safari"})(), "window_title": "Apple"})()

    def mark(self, k):
        self.metrics.setdefault(k, time.monotonic())


async def run(samples: int, only: set[str] | None) -> list[dict]:
    import mlx.core as mx

    cfg = load_models_config()
    spec = cfg.models[cfg.profiles["balanced"]["talk"]]
    eng = make_engine(spec)
    await eng.load()
    l1 = builder.build_l1(coord_format=spec.resolved_coord_format, image_size=None, profile_md="", volatile_md="", daily=[])
    conv = await eng.open_conversation([l1])
    base = await eng.mark(conv)
    params = GenParams.from_sampling(sampling_for_role(spec, "talk"), max_tokens=300)
    rows = []
    for key, words, check in TASKS:
        if only and key not in only:
            continue
        for k in range(samples):
            mx.random.seed(3000 + k)
            await eng.rollback(conv, base)
            world = World()
            t = FakeTurn()
            t.ax = [Element.from_dict(e.model_dump()) for e in world.elements()]
            o = type("O", (), {})()
            o.b = type("Bn", (), {"requests": FakeShell(world)})()

            async def send(m):
                return None

            o.send = send
            ta = A.TurnActions(o, t)
            ta.plan(words)
            assert ta.doing, words
            frag = Fragment(messages=[ChatMessage("user", [TextPart(ta.hint()), TextPart(builder.user_said(words))])])
            said, step_times, trail = [], [], []
            t0 = time.monotonic()
            first_tag = None
            text_all = ""
            first = True
            for _ in range(A.MAX_ACT_STEPS + 1):
                ts = time.monotonic()
                parser = TagParser()
                out, step = (A.ACK, None) if first else ("", None)  # turn.py starts the reply with "On it. "
                stream = eng.generate(conv, frag, dataclasses.replace(params, answer_prefix=A.ACK) if first else params)
                first = False
                try:
                    async for piece in stream:
                        out += piece
                        for ev in parser.feed(piece):
                            if isinstance(ev, Tag) and ta.is_step(ev.name):
                                step = (ev.name, ev.args, ev.raw)
                                break
                        if step:
                            break
                finally:
                    await stream.aclose()
                step_times.append(round(time.monotonic() - ts, 2))
                if step is None:
                    said.append(strip_tags(out).strip())
                    text_all += out
                    break
                if first_tag is None:
                    first_tag = round(time.monotonic() - t0, 2)
                cut = out[: out.rfind(step[2]) + len(step[2])]
                text_all += cut
                said.append(strip_tags(cut).strip())
                trail.append(f"{step[0]}:{step[1]}")
                result = await ta.act(step[0], step[1])
                frag = Fragment(messages=[ChatMessage("assistant", cut), A.tool_message(result)])
            row = {"task": key, "sample": k, "done": bool(check(world)), "steps": ta.steps, "wasted": world.wasted,
                   "trail": trail, "first_tag_s": first_tag, "step_s": step_times,
                   "total_s": round(time.monotonic() - t0, 2), "said": " | ".join(x for x in said if x)}
            rows.append(row)
            print(json.dumps(row), flush=True)
    return rows


def report(rows: list[dict], tag: str) -> str:
    done = [r for r in rows if r["done"]]
    later = [s for r in rows for s in r["step_s"][1:]]
    out = [f"# Act loop eval {tag}", "",
           f"- done: {len(done)}/{len(rows)}",
           f"- steps when done: median {statistics.median([r['steps'] for r in done]) if done else '-'}; wasted steps: {sum(r['wasted'] for r in rows)}",
           f"- first step tag after the words: median {statistics.median([r['first_tag_s'] for r in rows if r['first_tag_s']]) if rows else '-'} s",
           f"- each later step (model time): median {statistics.median(later) if later else '-'} s",
           f"- whole task: median {statistics.median([r['total_s'] for r in done]) if done else '-'} s (model time; each click adds about 0.45 s of buddy flight and 0.5 s settling)",
           "", "| Task | Sample | Done | Steps | Trail | Said |", "|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['task']} | {r['sample']} | {'yes' if r['done'] else 'NO'} | {r['steps']} | {' > '.join(r['trail'])} | {r['said'][:120]} |")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", type=int, default=2)
    ap.add_argument("--tag", default="")
    ap.add_argument("--tasks", default="")
    a = ap.parse_args()
    rows = asyncio.run(run(a.samples, set(a.tasks.split(",")) if a.tasks else None))
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    RESULTS.mkdir(parents=True, exist_ok=True)
    name = f"act_loop{'_' + a.tag if a.tag else ''}_{stamp}"
    (RESULTS / f"{name}.json").write_text(json.dumps(rows, indent=1))
    md = report(rows, a.tag)
    (RESULTS / f"{name}.md").write_text(md + "\n")
    print(md)


if __name__ == "__main__":
    main()
