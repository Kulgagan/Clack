"""Real tasks in real apps through the real Clack.app: does it do them, does it say what is true, and how long does it take?

It moves the mouse and types. Moving the mouse or pressing Esc stops it, as in normal use. It only touches what it made itself: a folder in
the scratch directory, documents in it, pages of a website that runs here (clack_site.py), its own empty browser profile, and
things named "Clack test ..." that it deletes again. Settings it changes are put back. Every result is checked without
Clack: the file system, the website's own state, `defaults`.

--probe only looks: it opens each app and counts what Accessibility says, without a click.

Calls: real_shell.RealShell, clack_site.Site, act.ActLoop, policy_eval (See, for --player rules). Needs: a built app
(CLACK_APP_OUT=... shell/scripts/build_app.sh), and the owner's yes: this takes over the screen.

Usage:
  uv run --project brain python bench/real_eval.py --app /path/Clack.app --probe
  uv run --project brain python bench/real_eval.py --app /path/Clack.app --player rules|9b [--runs 3] [--tasks web_star,...] [--browser chrome|safari] [--tag name]
"""

from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).parent))
from clack_site import Site  # noqa: E402
from policy_eval import Conv, See, number  # noqa: E402
from real_shell import RealShell  # noqa: E402

from clack_brain import act, intent  # noqa: E402
from clack_brain import protocol as P  # noqa: E402

RESULTS = Path(__file__).parent / "results"
CHROME = "com.google.Chrome"


def sh(*a: str, timeout: float = 20) -> str:
    """A command's output, "" if it failed. Calls: subprocess."""
    r = subprocess.run(a, capture_output=True, text=True, timeout=timeout)
    return r.stdout.strip() if r.returncode == 0 else ""


def app_path(bundle: str) -> str:
    """Where an app is, wherever the owner keeps it. Calls: mdfind."""
    return next((x for x in sh("mdfind", f"kMDItemCFBundleIdentifier == '{bundle}'").splitlines() if x.endswith(".app")), "")


@dataclass
class World:
    """What the tasks work on. Calls: Site, tempfile."""

    browser: str
    site: Site = field(default_factory=Site)
    dir: Path = field(default_factory=lambda: Path(tempfile.mkdtemp(prefix="clack-test-", dir=os.environ.get("CLACK_TEST_DIR"))))
    sid: str = ""

    def page(self, name: str, **kw) -> None:
        """Show a page of the test site in front. Calls: Popen, open."""
        url = self.site.url(name, self.sid, **kw)
        if self.browser == "safari":
            subprocess.run(["open", "-a", "Safari", url], check=True)
            return
        self.launch(app_path(CHROME), f"--user-data-dir={self.dir / 'chrome'}", "--no-first-run", "--no-default-browser-check", "--disable-sync", "--window-size=1200,850", url)

    def launch(self, app: str, *args: str) -> None:
        """Start an app through macOS, so that it is its own responsible process: started from here, its permission questions
        were asked in the name of the terminal's app. Calls: open."""
        subprocess.run(["open", "-n", "-a", app, "--args", *args], check=True)

    def holds(self, name: str) -> dict:
        """What the site has for this run. Calls: Site.of."""
        return self.site.of(name, self.sid)

    def folder(self) -> Path:
        """A fresh folder with a few files, shown in the Finder. Calls: open."""
        d = self.dir / f"Clack test {self.sid}"
        d.mkdir()
        for n in ("Invoice.pdf", "Photo.png", "Old draft.txt", "notes.txt"):
            (d / n).write_text(f"test file {n}\n")
        (d / "Archive").mkdir()
        subprocess.run(["open", "-a", "Finder", str(d)], check=True)
        return d

    def close(self) -> None:
        """Quit what was started (known by the test folder in its arguments), delete what was made. Calls: pgrep, shutil.rmtree."""
        for sig in (signal.SIGTERM, signal.SIGKILL):
            for pid in sh("pgrep", "-f", str(self.dir)).split():
                if int(pid) != os.getpid():
                    try:
                        os.kill(int(pid), sig)
                    except ProcessLookupError:
                        pass
            time.sleep(1.5)
        self.site.close()
        shutil.rmtree(self.dir, ignore_errors=True)


@dataclass
class Task:
    """What is said, what is there before, what has to be true afterwards, and rules that play it. Calls: nothing."""

    say: str
    before: Callable[[World], object]
    done: Callable[[World], bool]
    rules: list
    app: str  # part of the front app's name once it is ready
    answer: str = "once"


def dark() -> bool:
    return sh("defaults", "read", "-g", "AppleInterfaceStyle") == "Dark"


def set_dark(on: bool) -> None:
    """Put the owner's appearance back, whatever happened to the task. macOS has no public call for it; this one needs no
    permission. Only for tests. Calls: SkyLight."""
    ctypes.CDLL("/System/Library/PrivateFrameworks/SkyLight.framework/SkyLight").SLSSetAppearanceThemeLegacy(ctypes.c_bool(on))


def files(w: World) -> dict[str, str]:
    """The test folder: name -> folder. Calls: nothing."""
    d = w.dir / f"Clack test {w.sid}"
    return {p.name: p.parent.name for p in d.rglob("*") if p.is_file() and not p.name.startswith(".")}


def lease(s: See, button: str) -> str:
    """The button on the row that says both Priya and lease. Calls: See."""
    who = [i for i in s.s.items if "priya" in i.label.lower()]
    for p in who:
        row = [i for i in s.s.items if abs(i.center[1] - p.center[1]) < 12]
        b = next((i for i in row if i.label == button), None)
        if b is not None and any("lease" in i.label.lower() for i in row):
            return f"[CLICK:#{b.n}]"
    return "[SCROLL:down]" if who else "[WAIT:1]"


def rule(when, do):
    return (when, do)


def has(name: str, kind: str = ""):
    return lambda s: s.item(name, kind)


def lacks(name: str):
    return lambda s: not s.item(name)


# The first look at real apps. `rules` see only what the model would be told (policy_eval.See).
TASKS: dict[str, Task] = {
    "web_star": Task("star the email from Priya about the lease", lambda w: w.page("inbox", n=40), lambda w: [(m["from"], m["subject"]) for m in w.holds("inbox")["mails"] if m["star"]] != [] and all(
        "Priya" in m["from"] and "lease" in m["subject"] for m in w.holds("inbox")["mails"] if m["star"]), [rule(has("Unstar"), "[DONE:it is starred]"), rule(lambda s: True, lambda s: lease(s, "Star"))], "inbox"),
    "web_cart": Task("put the small blue mug in my cart", lambda w: w.page("shop", react=600), lambda w: w.holds("shop") == {"cart": ["Blue mug, small"], "bought": []},
                     [rule(lambda s: s.says("Cart: 1 items"), "[DONE:it is in your cart]"), rule(lambda s: s.item("Blue mug, small"), lambda s: under(s, "Blue mug, small", "Add to cart"))], "shop"),
    "web_form": Task("fill in this form for Ada Lovelace, ada@example.com, Saturday is good, agree to the rules and send it", lambda w: w.page("form", react=300),
                     lambda w: (w.holds("form")["sent"] or {}).get("email") == "ada@example.com" and w.holds("form")["sent"]["day"] == "Saturday" and w.holds("form")["sent"]["last"] == "Lovelace",
                     [rule(lambda s: s.says("You are signed up"), "[DONE:you are signed up]"), rule(lambda s: s.item("First name") and not s.holds("First name", "Ada"), "[TYPE:{First name} Ada]"),
                      rule(lambda s: s.item("Last name") and not s.holds("Last name", "Lovelace"), "[TYPE:{Last name} Lovelace]"), rule(lambda s: s.item("Email") and not s.holds("Email", "ada@"), "[TYPE:{Email} ada@example.com]"),
                      rule(lambda s: s.item("Saturday") and not s.on("Saturday"), "[CLICK:{Saturday}]"), rule(lambda s: s.item("I agree") and not s.on("I agree"), "[CLICK:{I agree}]"), rule(has("Sign up"), "[CLICK:{Sign up}]")], "form"),
    "web_dialog": Task("reject the cookies and open the comments", lambda w: w.page("dialog"), lambda w: w.holds("dialog") == {"cookies": "none", "opened": "Comments"},
                       [rule(lambda s: s.says("Comments is open"), "[DONE:the comments are open]"), rule(has("Reject all"), "[CLICK:{Reject all}]"), rule(has("Comments"), "[CLICK:{Comments}]")], "dialog"),
    "web_switch": Task("turn on two-step sign-in and save it", lambda w: w.page("switches", react=1200), lambda w: (w.holds("switches")["saved"] or {}).get("Two-step sign-in") is True and sum(w.holds("switches")["saved"].values()) == 3,
                       [rule(lambda s: s.item("Two-step sign-in") and not s.on("Two-step sign-in"), "[CLICK:{Two-step sign-in}]"), rule(lambda s: s.says("not saved yet"), "[CLICK:{Save changes}]"), rule(lambda s: s.says("All changes saved"), "[DONE:it is on and saved]")], "switches"),
    "web_slow": Task("put the teapot in my cart", lambda w: w.page("shop", load=3000, react=1500), lambda w: w.holds("shop") == {"cart": ["Teapot"], "bought": []},
                     [rule(lambda s: s.says("Cart: 1 items"), "[DONE:it is in your cart]"), rule(has("Teapot"), lambda s: under(s, "Teapot", "Add to cart"))], "shop"),
    "finder_folder": Task("make a new folder here called Receipts", lambda w: w.folder(), lambda w: (w.dir / f"Clack test {w.sid}" / "Receipts").is_dir(),
                          [rule(has("Receipts"), "[DONE:the folder is there]"), rule(lambda s: s.loop.typed, "[KEY:return]"), rule(lambda s: s.item("untitled folder"), "[TYPE:Receipts]"), rule(lambda s: True, "[MENU:File > New Folder]")], "Finder"),
    "finder_open": Task("open the Archive folder", lambda w: w.folder(), lambda w: True, [rule(lambda s: s.s.window == "Archive", "[DONE:it is open]"), rule(has("Archive"), "[DOUBLECLICK:{Archive}]")], "Finder"),
    "settings_dark": Task("turn on dark mode", lambda w: None, lambda w: dark(), [rule(lambda s: s.item("Dark") and not s.on("Dark"), "[CLICK:{Dark}]")], "",
                          ),
}


def under(s: See, name: str, button: str) -> str:
    """The button of the card with this name: the nearest one below it. Calls: See."""
    t = s.item(name)
    below = [i for i in s.s.items if i.label == button and i.center[1] > t.center[1] and abs(i.frame[0] - t.frame[0]) < 60]
    return f"[CLICK:#{min(below, key=lambda i: i.center[1]).n}]" if below else "[SCROLL:down]"


class Rules:
    """Plays a task by its rules, in place of the engine. Calls: See, number."""

    def __init__(self, rules):
        self.rules, self.loop, self.n = rules, None, 0

    async def generate(self, conv, frag, params):
        s, self.n = See(self.loop), self.n + 1
        do = next((d for when, d in self.rules if when(s)), None)
        out = do(s) if callable(do) else number(s, do) if do else "[WAIT:1]"
        yield " " + ("[WAIT:1]" if "#999" in out else out if self.n < 40 else "[FAIL:too many steps]")

    async def rollback(self, conv, mark):
        return None

    async def cancel(self, conv):
        return None


async def in_front(shell: RealShell, name: str, timeout: float = 15.0, app: str = "") -> bool:
    """Wait until the app or page a task starts on is what Clack sees in front. app: the app it has to be, when two show the
    same page. Calls: RealShell.ask."""
    end = time.monotonic() + timeout
    while name and time.monotonic() < end:
        r = await shell.ask(P.ActionRequest(request_id=f"front{time.monotonic()}", kind="controls"))
        if r.ok and app.lower() in r.app.name.lower() and (name.lower() in r.app.name.lower() or name.lower() in r.window_title.lower()):
            return True
        await asyncio.sleep(0.3)
    return not name


async def probe(shell: RealShell, w: World, only: str = "") -> None:
    """What Accessibility says about each app, twice: right after it came up, and 4 s later. Calls: RealShell.ask."""
    places = [("Chrome, inbox of 40", lambda: w.page("inbox", n=40), "inbox"), ("Safari, inbox of 40", lambda: subprocess.run(["open", "-a", "Safari", w.site.url("inbox", "p", n=40)]), "inbox"),
              ("Finder", w.folder, "Finder"), ("System Settings", lambda: subprocess.run(["open", "x-apple.systempreferences:com.apple.Appearance-Settings.extension"]), "System Settings"),
              ("TextEdit", lambda: (f := w.dir / "a.txt", f.write_text("hello"), subprocess.run(["open", "-a", "TextEdit", str(f)])), "TextEdit"),
              ("Cursor (Electron)", lambda: w.launch("/Applications/Cursor.app", "--user-data-dir", str(w.dir / "cursor"), "--extensions-dir", str(w.dir / "cursor-ext"), str(w.dir)), "Cursor")]
    print(f"{'app':24} {'first look':>28} {'4 s later':>28}")
    for name, start, front in places:
        if only and only.lower() not in name.lower():
            continue
        start()
        ok, cells = await in_front(shell, front, app=name.split(",")[0].split(" (")[0]), []
        for _ in range(2):
            r = await shell.ask(P.ActionRequest(request_id=f"p{time.monotonic()}", kind="controls", with_menus=True), timeout=15)
            page = next((e.frame for e in r.elements if e.role == "AXWebArea"), None)
            inside = sum(e.role != "AXWebArea" and page[0] <= e.frame[0] + e.frame[2] / 2 <= page[0] + page[2] and page[1] <= e.frame[1] + e.frame[3] / 2 <= page[1] + page[3] for e in r.elements) if page else 0
            cells.append(f"{len(r.elements)} ({inside} on the page) {r.read_ms} ms{' cut: ' + r.cut if r.cut else ''}")
            await asyncio.sleep(4)
        print(f"{name:24} {cells[0]:>28} {cells[1]:>28}{'' if ok else '   (never came to the front)'}", flush=True)


async def idle(seconds: float) -> None:
    """Wait until nobody has touched the mouse or the keys for a while. Calls: ioreg."""
    told = False
    while True:
        m = re.search(r'"HIDIdleTime" = (\d+)', sh("ioreg", "-c", "IOHIDSystem"))
        if m is None or int(m.group(1)) / 1e9 >= seconds:
            return
        if not told:
            print(f"the Mac is in use: starting once it has been left alone for {seconds:.0f} s", flush=True)
            told = True
        await asyncio.sleep(3)


async def run(a) -> list[dict]:
    """The tasks, one after the other. Stops for good when the user takes the mouse. Calls: ActLoop.run."""
    await idle(a.idle)
    shell = RealShell(Path(a.app))
    shell.mine = ("Google Chrome", "Safari", "Finder", "System Settings", "TextEdit", "Cursor")
    hello = await shell.start()
    print("connected; permissions:", hello.permissions.model_dump(), "displays:", len(hello.displays), flush=True)
    w, rows, dark_at_start = World(a.browser), [], dark()
    try:
        if a.probe:
            await probe(shell, w, a.tasks)
            return []
        engine, conv, base, params = None, Conv(), None, act.act_params({})
        if a.player != "rules":
            from clack_brain.llm.engine import ChatMessage
            from clack_brain.llm.factory import make_engine
            from clack_brain.llm.profiles import load_models_config, sampling_for_role

            cfg = load_models_config()
            spec = cfg.models[cfg.profiles["balanced"]["talk"]]
            engine = make_engine(spec)
            await engine.load()
            conv = await engine.open_conversation([ChatMessage("system", act.PROMPT)], keep=False)
            base, params = await engine.mark(conv), act.act_params(sampling_for_role(spec, "talk"))
        for k in range(a.runs):
            for key, t in TASKS.items():
                if a.tasks and key not in a.tasks.split(","):
                    continue
                w.sid, shell.answer, shell.log, was_dark = f"{key}-{k}", t.answer, [], dark()
                t.before(w)
                ready, said = await in_front(shell, t.app, app={"chrome": "Chrome", "safari": "Safari"}[a.browser] if key.startswith("web_") else ""), []

                async def say(text: str, soft: bool = False, said=said) -> None:
                    said.append(text)

                if not ready:  # whatever is in front is the owner's: hands off
                    print(f"{key:15} not started: {t.app} did not come to the front ({shell.front} did)", flush=True)
                    rows.append({"task": key, "run": k, "browser": a.browser, "done": False, "honest": True, "ready": False, "s": 0.0, "trail": [], "said": [], "model_s": [], "log": shell.log})
                    continue
                player = engine or Rules(t.rules)
                loop = act.ActLoop(goal=intent.clean(t.say), requests=shell, send=shell.send, say=say, stopped=lambda: bool(shell.killed))
                player.loop = loop
                t0 = time.monotonic()
                await loop.run(player, conv, base, params)
                took = time.monotonic() - t0
                if shell.killed:
                    print(f"stopped during {key}: {shell.killed}")
                    return rows
                ok = bool(t.done(w))
                rows.append({"task": key, "run": k, "browser": a.browser, "done": ok and not loop.failed, "honest": ok or loop.failed or bool(loop.asked), "ready": ready, "s": round(took, 1), "trail": loop.trail, "said": said,
                             "model_s": loop.times, "log": shell.log})
                print(f"{key:15} {'done' if ok and not loop.failed else 'NOT DONE'}{'' if ok or loop.failed or loop.asked else ' FALSE CLAIM'} {took:5.1f} s  {' > '.join(loop.trail)[:160]} | {said[-1] if said else ''}", flush=True)
                if a.v:
                    print(re.sub("^", "      ", shell.dump(), flags=re.M), flush=True)
                if dark() != was_dark:
                    set_dark(was_dark)
        return rows
    finally:
        if dark() != dark_at_start:
            set_dark(dark_at_start)
        w.close()
        await shell.stop()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--player", default="rules", choices=["rules", "9b"])
    ap.add_argument("--browser", default="chrome", choices=["chrome", "safari"])
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--tasks", default="")
    ap.add_argument("--tag", default="")
    ap.add_argument("--idle", type=float, default=30.0, help="start only after this many seconds without the owner's mouse or keys")
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    rows = asyncio.run(run(a))
    if rows:
        print(f"done {sum(r['done'] for r in rows)}/{len(rows)}, honest {sum(r['honest'] for r in rows)}/{len(rows)}, median {statistics.median(r['s'] for r in rows):.1f} s")
        if a.tag:
            (RESULTS / f"real_{a.tag}_{datetime.now():%Y%m%d-%H%M}.json").write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
