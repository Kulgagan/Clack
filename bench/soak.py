"""Hours of use in a row: does Clack's brain crash, hang, get stuck, grow or slow down?

The brain runs as the app runs it: its own process, the token through stdin, logs to a file, started again when it dies. This program is
the shell: it speaks (real speech, made once by Kokoro), asks about new screens, gives orders for a simulated Mac, dictates, and is a
restless user: talks over answers, presses Esc, hits the keys five times in a second, loses the connection in the middle, lets the Mac
sleep, switches headphones, runs out of memory, changes a setting. Everything is random with a fixed seed. The voice is computed and
played as silence. Its data folder is a scratch one.

Counted: crashes (the process ended), hangs (no answer to a ping for 25 s, as in the app), stuck turns (not idle again after LIMIT_S),
messages with an error in them. Watched every minute: memory and the size of what it writes. At the end the first hour is
compared with the last.

Calls: the brain (soak_brain.py), fake_shell (screens, a made-up day), act_eval.FakeShell (the simulated Mac), TTS once.
Needs: the models; nothing else on the GPU.

Usage:
  uv run --project brain python bench/soak.py --hours 8 [--seed 1] [--out folder]
"""

from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import os
import random
import secrets
import statistics
import sys
import tempfile
import time
import uuid
from collections import Counter
from pathlib import Path

import numpy as np
import websockets

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from fake_shell import direct_answer, fake_action_result, jpeg_b64, make_screen  # noqa: E402
from memory_eval import _Usage  # noqa: E402

from clack_brain.tasks import spawn  # noqa: E402

LIMIT_S = 180.0  # a turn that is not over by then is stuck (the longest task of the act loop is cut off before)
PATIENCE_S = 25.0  # BrainClient.patience
ASK = ["What does this window do?", "Where is the settings button?", "Explain how a heat pump works.", "Which button should I press to save?", "What can I click in here?",
       "Where do I go to export this?", "What do I have today?", "What is on my reminders list?", "How do I print this page?", "Why is the sky blue?", "Draw me a diagram of the water cycle."]
DO = ["Turn on dark mode.", "Make a new note that says buy eggs.", "Archive the invoice email.", "Rename the photo to rome.", "Add call mom to my reminders.", "Hide the sidebar.",
      "Open the contract draft email.", "Move the photo into the archive folder."]
DIRECT = ["Set the volume to thirty percent.", "Remind me to water the plants at six.", "Take a screenshot.", "Set a timer for ten minutes.", "Undo that.", "Turn on do not disturb."]
DICTATE = ["Um, let's move the demo to Friday at ten and tell Sam.", "Thanks for the notes, I will read them tonight.", "The meeting is on Tuesday, no, Wednesday at noon."]


def footprint(pid: int) -> float:
    """Physical footprint of a process in GB (Memory in Activity Monitor). Calls: proc_pid_rusage."""
    u = _Usage()
    return u.f7 / 1e9 if ctypes.CDLL(None).proc_pid_rusage(pid, 4, ctypes.byref(u)) == 0 else 0.0


async def speech(folder: Path) -> dict[str, list[bytes]]:
    """Every sentence as the microphone's 20 ms frames, made once. Calls: KokoroTTS."""
    f = folder / "speech.npz"
    if not f.exists():
        from scipy.signal import resample_poly

        from clack_brain.tts.kokoro import KokoroTTS

        tts = KokoroTTS()
        await tts.load()
        out = {}
        for i, text in enumerate(ASK + DO + DIRECT + DICTATE):
            pcm = (np.clip(resample_poly(await tts.synthesize(text), 2, 3), -1, 1) * 32767).astype("<i2")
            out[str(i)] = np.concatenate([np.zeros(3200, "<i2"), pcm, np.zeros(3200, "<i2")])
        np.savez(f, **out)
    z = np.load(f)
    return {t: [z[str(i)][k : k + 320].tobytes() for k in range(0, len(z[str(i)]) - 319, 320)] for i, t in enumerate(ASK + DO + DIRECT + DICTATE)}


class Soak:
    """The shell's side. Calls: see the file header."""

    def __init__(self, a, folder: Path, frames: dict[str, list[bytes]]) -> None:
        self.a, self.folder, self.frames, self.rnd = a, folder, frames, random.Random(a.seed)
        self.home = folder / "home"
        self.proc: asyncio.subprocess.Process | None = None
        self.ws = None
        self.state, self.turn = "loading", ""
        self.count: Counter = Counter()
        self.rows: list[dict] = []
        self.waits: list[tuple[float, str, float]] = []  # (when, kind, key up -> first word) in seconds
        self.bad: list[str] = []
        self.first_word: float | None = None
        self.t0 = time.monotonic()
        self.mac = None
        self.expected_down = False

    # ------------------------------------------------------------------ the process, as BrainProcess.swift does it
    async def start(self) -> None:
        self.token = secrets.token_hex(16)
        env = {**os.environ, "CLACK_HOME": str(self.home), "MallocLargeCache": "0"}  # as BrainProcess.environment
        t = time.monotonic()
        self.proc = await asyncio.create_subprocess_exec(sys.executable, str(HERE / "soak_brain.py"), "--port", "0", "--token-stdin", "--exit-on-stdin-eof", "--log-file",
                                                         str(self.folder / "brain.log"), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                         stderr=(self.folder / "engine.log").open("ab"), env=env)
        self.proc.stdin.write((self.token + "\n").encode())
        await self.proc.stdin.drain()
        while line := await self.proc.stdout.readline():
            if line.startswith(b"READY port="):
                self.port = int(line.split(b"=")[1])
                break
        await self.connect()
        self.note(f"brain up after {time.monotonic() - t:.1f} s")

    async def connect(self) -> None:
        self.ws = await websockets.connect(f"ws://127.0.0.1:{self.port}/ws", additional_headers={"Authorization": f"Bearer {self.token}"}, max_size=64 * 1024 * 1024,
                                           ping_interval=5, ping_timeout=PATIENCE_S)
        await self.send({"type": "hello", "shell_version": "soak", "displays": [{"id": 1, "frame_global": [0, 0, 756, 491], "scale": 2.0}],
                         "permissions": {"screen": True, "mic": True, "ax": True, "input_monitoring": True}})
        self.reader = asyncio.create_task(self.read(self.ws))

    async def send(self, m: dict | bytes) -> None:
        await self.ws.send(m if isinstance(m, bytes) else json.dumps(m))

    def note(self, text: str, bad: bool = False) -> None:
        line = f"{(time.monotonic() - self.t0) / 3600:6.3f} h  {text}"
        print(line, flush=True)
        if bad:
            self.bad.append(line)

    # ------------------------------------------------------------------ what the brain says
    async def read(self, ws) -> None:
        try:
            async for raw in ws:
                if isinstance(raw, bytes):
                    continue
                m = json.loads(raw)
                k = m["type"]
                if k == "status":
                    self.state = m["state"]
                elif k == "speech.sentence_start" and self.first_word is None:
                    self.first_word = time.monotonic()
                elif k == "error":
                    self.count["error shown"] += 1
                    self.note(f"shown to the user: {m['code']}: {m['message']}", bad=m["code"] not in ("models_loading", "audio_output"))
                elif k in ("action.request", "drive.action", "permission.request", "direct.request"):
                    spawn(self.answer(ws, m))
        except websockets.ConnectionClosed as e:
            if ws is self.ws and not self.expected_down:
                self.note(f"connection closed: {e}", bad=True)
                self.count["connection lost"] += 1
        self.state = "gone" if ws is self.ws else self.state

    async def answer(self, ws, m: dict) -> None:
        """The simulated Mac. Calls: act_eval.FakeShell.ask, fake_action_result."""
        from act_eval import FakeShell, World

        from clack_brain import protocol as P

        await asyncio.sleep(self.rnd.uniform(0.05, 0.4))
        if m["type"] == "direct.request":
            r = direct_answer(m) if self.rnd.random() > 0.1 else {"type": "direct.result", "request_id": m["request_id"], "ok": False, "error": self.rnd.choice(["not_found", "access_denied", "not_supported"])}
        elif m["type"] == "action.request" and (m["kind"] in ("calendar", "reminders") or m.get("target") in ("Calendar", "Reminders")):
            r = fake_action_result(m)
        else:
            if self.mac is None or self.rnd.random() < 0.02:
                self.mac = FakeShell(World(), self.rnd.choice(["once", "once", "deny"]))
            r = json.loads((await self.mac.ask(P.parse_brain_message(m))).model_dump_json())
        try:
            await ws.send(json.dumps(r))
        except websockets.ConnectionClosed:
            pass

    # ------------------------------------------------------------------ what the user does
    async def say(self, text: str, mode: str = "talk", part: float = 1.0) -> None:
        """Hold the key and speak. part: let go before the end. Calls: make_screen, send."""
        self.turn, self.first_word = str(uuid.uuid4()), None
        full, buttons = make_screen(self.rnd.randrange(10_000))
        w, h = full.width / 2, full.height / 2
        await self.send({"type": "turn.begin", "turn_id": self.turn, "mode": mode, "frontmost_app": {"bundle_id": "com.example.app", "name": "Example", "pid": 1}, "window_title": "Main",
                         "display": {"id": 1, "size_pt": [w, h], "scale": 2.0}, "focused_element": {"role": "AXTextArea", "is_secure": False, "app_bundle_id": "com.example.app"}})
        if mode == "talk":
            shot = await asyncio.to_thread(jpeg_b64, full)
            await self.send({"type": "turn.screenshot", "turn_id": self.turn, "full": {"jpeg_b64": shot, "w_px": full.width, "h_px": full.height}})
            await self.send({"type": "turn.ax_snapshot", "turn_id": self.turn, "elements": [
                {"id": i + 1, "role": "AXButton", "title": b.label, "frame": [b.box[0] / 2, b.box[1] / 2, (b.box[2] - b.box[0]) / 2, (b.box[3] - b.box[1]) / 2]} for i, b in enumerate(buttons)]})
        frames = self.frames[text]
        for f in frames[: int(len(frames) * part)]:
            await self.send(f)
            await asyncio.sleep(0.02)
        await self.send({"type": "turn.end", "turn_id": self.turn, "reason": "released"})
        self.state = "thinking"

    async def over(self, kind: str) -> None:
        """Wait until Clack is idle again. Calls: nothing."""
        t = time.monotonic()
        while self.state not in ("idle", "gone", "error") and time.monotonic() - t < LIMIT_S:
            await asyncio.sleep(0.05)
        if self.state == "gone":
            return
        if self.state != "idle" and time.monotonic() - t >= LIMIT_S:
            self.count["stuck"] += 1
            self.note(f"STUCK in {self.state} after: {kind}", bad=True)
            await self.send({"type": "interrupt", "reason": "escape"})
            await asyncio.sleep(3)
        elif self.first_word is not None:
            self.waits.append((time.monotonic() - self.t0, kind.split(":")[0], self.first_word - t))

    async def event(self) -> None:
        """One thing a user does. Calls: say, over."""
        r, pick = self.rnd, self.rnd.choice
        kind = r.choices(["ask", "do", "direct", "dictate", "talk over", "escape", "quick keys", "let go early", "connection", "sleep", "headphones", "memory", "setting", "pause"],
                         [34, 16, 10, 12, 5, 5, 3, 3, 2, 2, 2, 2, 2, 2])[0]
        self.count[kind] += 1
        if kind in ("ask", "do", "direct"):
            text = pick({"ask": ASK, "do": DO, "direct": DIRECT}[kind])
            await self.say(text)
            await self.over(f"{kind}: {text}")
        elif kind == "dictate":
            await self.say(pick(DICTATE), mode="dictate")
            await self.over(kind)
        elif kind == "talk over":
            await self.say(pick(ASK))
            await asyncio.sleep(r.uniform(0.2, 9))
            await self.say(pick(ASK + DO))
            await self.over(kind)
        elif kind == "escape":
            await self.say(pick(ASK + DO))
            await asyncio.sleep(r.uniform(0, 9))
            await self.send({"type": "interrupt", "reason": "escape"})
            await self.over(kind)
        elif kind == "quick keys":
            for _ in range(5):
                await self.say(pick(DIRECT), mode=pick(["talk", "dictate"]), part=0.02)
                await asyncio.sleep(r.uniform(0, 0.15))
            await self.over(kind)
        elif kind == "let go early":
            await self.say(pick(ASK), part=0.4)
            await self.over(kind)
        elif kind == "connection":
            await self.say(pick(ASK + DO), part=r.choice([0.5, 1.0]))
            await asyncio.sleep(r.uniform(0, 5))
            old, self.expected_down = self.ws, True
            await old.close()
            await asyncio.sleep(r.uniform(0.2, 3))
            await self.connect()
            self.expected_down = False
            self.state = "thinking"
            await self.over(kind)
        elif kind == "sleep":
            if r.random() < 0.6:
                await self.say(pick(ASK + DO))
                await asyncio.sleep(r.uniform(0, 5))
            await self.send({"type": "system.event", "kind": "sleep"})
            await asyncio.sleep(r.uniform(1, 8))
            await self.send({"type": "system.event", "kind": "wake"})
            await self.over(kind)
        elif kind in ("headphones", "memory"):
            if r.random() < 0.6:
                await self.say(pick(ASK))
                await asyncio.sleep(r.uniform(0, 8))
            await self.send({"type": "system.event", "kind": "audio_output" if kind == "headphones" else "memory_low"})
            await self.over(kind)
        elif kind == "setting":
            await asyncio.to_thread(self.http_setting, pick([("voice.speed", 1.1), ("voice.speed", 1.0), ("voice.captions", True), ("dictation.cleanup", True), ("voice.voice", "af_heart")]))
        else:
            await asyncio.sleep(r.uniform(20, 90))
        await asyncio.sleep(r.uniform(0.2, 3))

    def http_setting(self, kv: tuple[str, object]) -> None:
        """Change a setting the way Home does. Calls: the brain's HTTP side."""
        import urllib.request

        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/settings", data=json.dumps({"key": kv[0], "value": kv[1]}).encode(), method="POST",
                                     headers={"X-Clack-Token": self.token, "Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=10).read()
        except Exception as e:  # noqa: BLE001
            self.count["setting refused"] += 1
            self.note(f"setting {kv[0]}: {e}", bad=True)

    # ------------------------------------------------------------------ watching
    async def watch(self) -> None:
        while True:
            pid = self.proc.pid if self.proc and self.proc.returncode is None else 0
            size = sum(f.stat().st_size for f in self.home.rglob("*") if f.is_file()) if self.home.exists() else 0
            logs = sum(f.stat().st_size for f in self.folder.glob("*.log*"))
            row = {"h": round((time.monotonic() - self.t0) / 3600, 4), "gb": round(footprint(pid), 3) if pid else 0, "home_mb": round(size / 1e6, 2), "logs_mb": round(logs / 1e6, 2)}
            self.rows.append(row)
            with (self.folder / "minutes.jsonl").open("a") as f:
                f.write(json.dumps(row) + "\n")
            await asyncio.sleep(60)

    async def run(self) -> dict:
        await self.start()
        while self.state != "idle":
            await asyncio.sleep(0.2)
        self.note(f"ready: {footprint(self.proc.pid):.2f} GB")
        watch = asyncio.create_task(self.watch())
        end = time.monotonic() + self.a.hours * 3600
        while time.monotonic() < end:
            try:
                await self.event()
            except (websockets.ConnectionClosed, ConnectionError, OSError) as e:
                self.note(f"lost it in the middle: {type(e).__name__}", bad=True)
                self.state = "gone"
            if self.proc.returncode is not None or self.state == "gone":
                if self.proc.returncode is None:
                    self.count["hang"] += 1
                    self.note("HANG: ended by force", bad=True)
                    self.proc.kill()
                    await self.proc.wait()
                else:
                    self.count["crash"] += 1
                    self.note(f"CRASH: exit {self.proc.returncode}", bad=True)
                await self.start()
                t = time.monotonic()
                while self.state != "idle" and time.monotonic() - t < 300:
                    await asyncio.sleep(0.2)
                self.note(f"idle again after {time.monotonic() - t:.1f} s")
        watch.cancel()
        self.expected_down = True
        self.proc.stdin.close()  # the app is gone: it ends by itself
        try:
            await asyncio.wait_for(self.proc.wait(), 15)
        except asyncio.TimeoutError:
            self.note("it did not end with the app", bad=True)
            self.proc.kill()
        return self.report()

    def report(self) -> dict:
        """The numbers, and the first hour beside the last. Calls: nothing."""
        last = self.rows[-1]["h"] if self.rows else 0
        part = min(1.0, last / 3)

        def gb(a: float, b: float) -> float:
            v = [r["gb"] for r in self.rows if a <= r["h"] <= b and r["gb"]]
            return round(statistics.median(v), 2) if v else 0

        def wait(kind: str, a: float, b: float) -> float | None:
            v = [w for t, k, w in self.waits if k == kind and a <= t / 3600 <= b]
            return round(statistics.median(v), 2) if v else None

        return {"hours": round(last, 2), "events": dict(self.count), "turns_with_a_word": len(self.waits), "crashes": self.count["crash"], "hangs": self.count["hang"], "stuck": self.count["stuck"],
                "memory_gb": {"first": gb(0.05, part), "last": gb(last - part, last), "most": max((r["gb"] for r in self.rows), default=0)},
                "first_word_s": {k: {"first": wait(k, 0, part), "last": wait(k, last - part, last)} for k in ("ask", "do", "direct")},
                "written_mb": {k: self.rows[-1][k] for k in ("home_mb", "logs_mb")} if self.rows else {}, "wrong": self.bad}


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=8.0)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    folder = Path(a.out or tempfile.mkdtemp(prefix="clack-soak-"))
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / "speech.npz").exists():  # in a process of its own: its memory is not wanted here
        await (await asyncio.create_subprocess_exec(sys.executable, "-c", f"import sys, asyncio; sys.path.insert(0, {str(HERE)!r}); import soak; from pathlib import Path; "
                                                    f"asyncio.run(soak.speech(Path({str(folder)!r})))")).wait()
    res = await Soak(a, folder, await speech(folder)).run()
    (folder / "result.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
