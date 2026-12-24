"""Drive the brain over its WebSocket like the Swift shell would (end-to-end test).

Synthesizes the user's question with Kokoro, streams it as 20 ms PCM16 frames
in real time, sends a screenshot (synthetic UI or a PNG/JPEG file), and reports
latency from chord-up to the first speech.sentence_start.

With --actions it answers action.request like shell/Clack/Control/QuickActions.swift, from a made-up
day, and orders ("turn on dark mode") are done on act_eval.py's simulated Mac (nothing on this Mac is opened or read), and prints when each sentence starts playing, so the time to
the first calendar item can be read off.

Usage:
  uv run --project brain python bench/fake_shell.py --url ws://127.0.0.1:8765/ws --token dev \
      --say "where is the export button" [--image shot.png] [--turns 3] [--circle 300,200,900,800]
  ... --actions --say "open my calendar and tell me what I have today" --turns 1
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import io
import json
import statistics
import sys
import time
import uuid
from pathlib import Path

import numpy as np
import websockets
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from synth_ui import make_screen  # noqa: E402


FAKE_DAY = [("Standup", 9, 0, 30, "Work"), ("Design review", 11, 0, 60, "Work"), ("Lunch with Sam", 12, 30, 60, ""),
            ("Dentist", 16, 0, 45, "")]
FAKE_REMINDERS = [("Pay rent", -1, 9), ("Call the plumber", 1, 10), ("Buy milk", None, None)]


def fake_action_result(m: dict) -> dict:
    """What QuickActions.swift would send back for an action.request, from the made-up day above."""
    from datetime import datetime, timedelta

    def at(d, h, mi):
        return d.replace(hour=h, minute=mi, second=0, microsecond=0)

    res = {"type": "action.result", "request_id": m["request_id"], "ok": True}
    if m["kind"] == "calendar":
        d0 = datetime.fromisoformat(m["start"])
        res["items"] = [{"title": t, "start": at(d0, h, mi).strftime("%Y-%m-%dT%H:%M"),
                         "end": (at(d0, h, mi) + timedelta(minutes=dur)).strftime("%Y-%m-%dT%H:%M"), "source": src}
                        for t, h, mi, dur, src in FAKE_DAY]
    elif m["kind"] == "reminders":
        now = datetime.now()
        res["items"] = [{"title": t, "start": "" if dd is None else at(now + timedelta(days=dd), h, 0).strftime("%Y-%m-%dT%H:%M")}
                        for t, dd, h in FAKE_REMINDERS]
    else:  # open: the app's window, with each title on screen
        res["app"] = {"bundle_id": "com.example.opened", "name": m.get("target", ""), "pid": 2}
        titles = [t for t, *_ in FAKE_DAY] + [t for t, *_ in FAKE_REMINDERS]
        res["screen_text"] = [{"text": t, "frame": [400, 150 + 60 * i, 160, 18]} for i, t in enumerate(titles)]
    return res


MAC = None  # act_eval.FakeShell: the simulated Mac the act loop works on


async def mac_answer(m: dict) -> dict:
    """What the shell answers to a look, an open, an action or a permission question of the act loop.
    Calls: act_eval.FakeShell.ask."""
    global MAC
    from act_eval import FakeShell, World

    from clack_brain import protocol as P

    MAC = MAC or FakeShell(World())
    return json.loads((await MAC.ask(P.parse_brain_message(m))).model_dump_json())


def direct_answer(m: dict) -> dict:
    """What Control/DirectActions.swift sends back when it worked: the fields it really sends (protocol/direct_data.json), with what was asked for in them.
    Without this a direct action waited its full 20 s here. Calls: nothing."""
    a, op = m["args"], m["op"]
    known = json.loads((Path(__file__).parents[1] / "protocol" / "direct_data.json").read_text()).get(op, [{"data": {"done": True}, "args": {}}])
    data = dict(next((c for c in known if c["args"] == a), next((c for c in known if set(c["args"]) == set(a)), known[0]))["data"])
    data |= {k: v for k, v in a.items() if k in data}
    data |= {"level": a["to"]} if "to" in a and op == "volume" else {"muted": a["mute"]} if "mute" in a else {"playing": a["do"] == "play"} if op == "media" and "playing" in data else {}
    if op == "file.rename":
        data["name"] = a["to"] + ".pdf"
    return {"type": "direct.result", "request_id": m["request_id"], "ok": True, "data": data}


def jpeg_b64(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()


async def run(a) -> None:
    from scipy.signal import resample_poly

    from clack_brain.tts.kokoro import KokoroTTS

    tts = KokoroTTS()
    await tts.load()

    async def to_frames(text: str) -> list[bytes]:
        audio = resample_poly(await tts.synthesize(text), 2, 3).astype(np.float32)
        pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
        pad = np.zeros(3200, dtype="<i2")
        pcm = np.concatenate([pad, pcm, pad])
        return [pcm[i : i + 320].tobytes() for i in range(0, len(pcm) - 319, 320)]

    if a.image:
        full = Image.open(a.image).convert("RGB")
        buttons = []
    else:
        full, buttons = make_screen(a.seed)
    w_pt, h_pt = full.width / 2, full.height / 2
    headers = {"Authorization": f"Bearer {a.token}"}
    latencies, hits = [], []
    async with websockets.connect(a.url, additional_headers=headers, max_size=64 * 1024 * 1024) as ws:
        await ws.send(json.dumps({"type": "hello", "shell_version": "fake-0.1",
                                  "displays": [{"id": 1, "frame_global": [0, 0, w_pt, h_pt], "scale": 2.0}],
                                  "permissions": {"screen": True, "mic": True, "ax": True, "input_monitoring": True}}))
        t_wait = time.monotonic()
        while True:
            msg = json.loads(await ws.recv())
            if msg["type"] == "status" and msg["state"] in ("idle", "error"):
                break
            if time.monotonic() - t_wait > 600:
                raise SystemExit("brain never became idle")
        print("brain ready", flush=True)
        for turn_i in range(a.turns):
            target = None
            if a.new_screen and turn_i:  # another screen every turn, as in real use: the same one is read from a cache
                full, buttons = make_screen(a.seed + turn_i)
            script = [q.strip() for q in a.script.split("|")] if a.script else None
            if script:
                if turn_i >= len(script):
                    break
                question = script[turn_i]
            elif a.say:
                question = a.say
            else:
                target = buttons[turn_i % len(buttons)]
                question = f"Where is the {target.label} button?"
            frames = await to_frames(question)
            # drain anything left over from the previous turn (unless barging in)
            while not (a.barge and turn_i % 2 == 1):
                try:
                    await asyncio.wait_for(ws.recv(), timeout=0.3)
                except asyncio.TimeoutError:
                    break
            tid = str(uuid.uuid4())
            await ws.send(json.dumps({"type": "turn.begin", "turn_id": tid, "mode": "talk",
                                      "frontmost_app": {"bundle_id": "com.example.app", "name": "Example", "pid": 1},
                                      "window_title": "Main", "display": {"id": 1, "size_pt": [w_pt, h_pt], "scale": 2.0},
                                      "focused_element": {"role": "AXWindow", "is_secure": False, "app_bundle_id": "com.example.app"}}))
            await ws.send(json.dumps({"type": "turn.screenshot", "turn_id": tid,
                                      "full": {"jpeg_b64": jpeg_b64(full), "w_px": full.width, "h_px": full.height}}))
            elements = [{"id": i + 1, "role": "AXButton", "title": b.label,
                         "frame": [b.box[0] / 2, b.box[1] / 2, (b.box[2] - b.box[0]) / 2, (b.box[3] - b.box[1]) / 2]}
                        for i, b in enumerate(buttons)] if a.ax else []
            await ws.send(json.dumps({"type": "turn.ax_snapshot", "turn_id": tid, "elements": elements}))
            t_start = time.monotonic()
            circle = [float(v) for v in a.circle.split(",")] if a.circle else None
            for k, f in enumerate(frames):  # real-time pacing: the user is talking
                await ws.send(f)
                await asyncio.sleep(0.02)
                if circle and k == int(a.circle_at / 0.02):  # the shell sends a stroke 0.32 s after the mouse stops
                    x1, y1, x2, y2 = circle
                    await ws.send(json.dumps({"type": "turn.stroke", "turn_id": tid, "kind": "circle", "bbox": circle,
                                              "points": [[x1, y1, 0], [x2, y1, 100], [x2, y2, 200], [x1, y2, 300], [x1, y1, 400]]}))
            await asyncio.sleep(a.hold_extra)
            await ws.send(json.dumps({"type": "turn.end", "turn_id": tid, "reason": "released"}))
            t_up = time.monotonic()
            first_audio = None
            starts = []
            sentences = []
            got_final = False
            point = None
            while True:
                raw = await asyncio.wait_for(ws.recv(), timeout=240)
                if isinstance(raw, bytes):
                    continue
                msg = json.loads(raw)
                if msg.get("turn_id") not in (tid, None):
                    continue
                kind = msg["type"]
                if kind == "stt.final":
                    got_final = True
                    print(f"  stt.final +{time.monotonic() - t_up:.2f}s: {msg['text']}")
                elif kind == "assistant.sentence":
                    sentences.append(msg["text"])
                elif kind == "action.request":
                    print(f"   action.request {msg['kind']} {msg.get('target') or msg.get('start', '')} "
                          f"+{time.monotonic() - t_up:.2f}s" + ("" if a.actions else " (not answered: no --actions)"))
                    if a.actions:
                        data = msg["kind"] in ("calendar", "reminders") or msg.get("target") in ("Calendar", "Reminders")
                        await ws.send(json.dumps(fake_action_result(msg) if data else await mac_answer(msg)))
                elif kind == "direct.request" and a.actions:
                    print(f"   direct.request {msg['op']} {msg['args']} +{time.monotonic() - t_up:.2f}s")
                    await ws.send(json.dumps(direct_answer(msg)))
                elif kind in ("drive.action", "permission.request") and a.actions:
                    what = {k: msg[k] for k in ("action", "label", "text", "combo", "path", "title") if msg.get(k)}
                    print(f"   {kind} {what} +{time.monotonic() - t_up:.2f}s")
                    await ws.send(json.dumps(await mac_answer(msg)))
                elif kind == "speech.sentence_start" and first_audio is not None:
                    starts.append((msg["idx"], round(time.monotonic() - t_up, 2)))
                elif kind == "speech.sentence_start" and first_audio is None:
                    first_audio = time.monotonic() - t_up
                    starts.append((msg["idx"], round(first_audio, 2)))
                    if a.barge and turn_i % 2 == 0 and turn_i + 1 < a.turns:
                        print("  (barging in: next turn starts while this one speaks)")
                        break
                elif kind in ("overlay.point", "overlay.draw", "card.show", "insert.text"):
                    if kind == "overlay.point" and point is None:
                        point = (msg["x"], msg["y"])
                    print("  ", {k: v for k, v in msg.items() if k not in ("turn_id", "type")}, kind)
                elif kind == "error":
                    print("  ERROR", msg)
                elif kind == "speech.done":
                    # grounded points can land just after a short reply ends; collect them
                    t_end = time.monotonic() + 3.0
                    while time.monotonic() < t_end:
                        try:
                            raw2 = await asyncio.wait_for(ws.recv(), timeout=max(0.05, t_end - time.monotonic()))
                        except asyncio.TimeoutError:
                            break
                        if isinstance(raw2, bytes):
                            continue
                        m2 = json.loads(raw2)
                        if m2.get("turn_id") == tid and m2["type"] == "overlay.point" and point is None:
                            point = (m2["x"], m2["y"])
                            print("  ", {k: v for k, v in m2.items() if k not in ("turn_id", "type")}, "overlay.point (after done)")
                    break
                elif kind == "status" and msg["state"] == "idle" and not got_final:
                    print("  turn dropped (empty transcript)")
                    break
            hit = None
            if target is not None and point is not None:
                x1, y1, x2, y2 = (v / 2 for v in target.box)
                hit = x1 <= point[0] <= x2 and y1 <= point[1] <= y2
                hits.append(hit)
            fa = None if first_audio is None else round(first_audio, 2)
            print(f"turn {turn_i}: held {t_up - t_start:.1f}s, chord-up -> first audio {fa}s, point hit: {hit}")
            print("  reply:", " ".join(sentences))
            print("  sentence starts after chord-up (idx, s):", starts)
            if first_audio is not None:
                latencies.append(first_audio)
            if not (a.barge and turn_i % 2 == 0):
                await asyncio.sleep(1.0)
    if latencies:
        print(f"median chord-up -> first audio: {statistics.median(latencies):.2f}s over {len(latencies)} turns")
    if hits:
        print(f"point hit rate: {sum(hits)}/{len(hits)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="ws://127.0.0.1:8765/ws")
    ap.add_argument("--token", default="dev")
    ap.add_argument("--say", default=None, help="fixed question (default: ask about each synthetic button)")
    ap.add_argument("--seed", type=int, default=77)
    ap.add_argument("--script", default=None, help="questions separated by | (one per turn)")
    ap.add_argument("--image", default=None)
    ap.add_argument("--turns", type=int, default=2)
    ap.add_argument("--ax", action="store_true", help="send AX elements for the synthetic buttons")
    ap.add_argument("--hold-extra", type=float, default=0.2)
    ap.add_argument("--circle", default=None, help="x1,y1,x2,y2 in display points: circle it while talking")
    ap.add_argument("--circle-at", type=float, default=1.0, help="seconds into the question when the circle is sent")
    ap.add_argument("--barge", action="store_true", help="start every second turn while the previous one is speaking")
    ap.add_argument("--new-screen", action="store_true", help="a different synthetic screen every turn")
    ap.add_argument("--actions", action="store_true", help="answer action.request with a made-up day (QuickActions.swift)")
    asyncio.run(run(ap.parse_args()))


if __name__ == "__main__":
    main()
