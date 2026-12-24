"""Nonsense for the brain's local server: broken JSON, wrong types, messages out of order, sound without a turn, wrong tokens, huge things.

It has to stay up, answer a proper message right afterwards, and keep what it was sent out of its log. Runs without models, in about a minute.

Calls: the brain (--no-models), protocol/fixtures. Needs: nothing.

Usage: uv run --project brain python bench/fuzz.py [--n 3000] [--seed 1]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import websockets

ROOT = Path(__file__).parents[1]
MARK = "zebra-secret-7731"  # put into every text: it must not turn up in the log


def messages(rnd: random.Random) -> list:
    """Every message of the protocol, whole and then damaged in one place each. Calls: protocol/fixtures."""
    good = [json.loads(f.read_text()) for f in sorted((ROOT / "protocol" / "fixtures").glob("*.json"))]
    good = [m for x in good for m in (x if isinstance(x, list) else [x]) if isinstance(m, dict) and "type" in m]

    def hurt(m):
        m = json.loads(json.dumps(m))
        spots = []

        def walk(o):
            for k in o if isinstance(o, dict) else range(len(o)):
                spots.append((o, k))
                if isinstance(o[k], (dict, list)):
                    walk(o[k])

        walk(m)
        o, k = rnd.choice(spots)
        o[k] = rnd.choice([None, -1, 1e308, float("nan"), "", MARK, MARK * 50, [], {}, [[]], True, {"type": MARK}, "\u0000\ud83e", 2**70, [0] * 5])
        if rnd.random() < 0.2 and isinstance(o, dict):
            del o[k]
        return m

    return [good, hurt]


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    rnd, d = random.Random(a.seed), Path(tempfile.mkdtemp(prefix="clack-fuzz-"))
    p = subprocess.Popen([sys.executable, "-m", "clack_brain", "--no-models", "--port", "0", "--token-stdin", "--exit-on-stdin-eof", "--log-file", str(d / "brain.log")], cwd=ROOT / "brain",
                         env={**os.environ, "CLACK_HOME": str(d / "home")}, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=(d / "err.log").open("wb"))
    p.stdin.write(b"tok\n")
    p.stdin.flush()
    port = int(p.stdout.readline().split(b"=")[1])
    wrong: list[str] = []

    def http(path: str, method: str = "GET", body: bytes | None = None, token: str = "tok") -> int:
        try:
            r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, method=method, headers={"X-Clack-Token": token, "Content-Type": "application/json"})
            return urllib.request.urlopen(r, timeout=10).status
        except urllib.error.HTTPError as e:
            if MARK.encode() in (text := e.read()) or b"Traceback" in text:
                wrong.append(f"{method} {path}: the answer repeats what was sent, or shows a traceback")
            return e.code

    def up() -> bool:
        return p.poll() is None and http("/api/state") == 200

    async def talk():
        return await websockets.connect(f"ws://127.0.0.1:{port}/ws", additional_headers={"Authorization": "Bearer tok"}, max_size=None)

    await asyncio.sleep(1)
    for name, kw in (("no token", {}), ("a wrong token", {"additional_headers": {"Authorization": "Bearer nope"}}), ("a token with odd letters", {"additional_headers": {"Authorization": "Bearer t\u00f6k"}})):
        try:
            ws = await websockets.connect(f"ws://127.0.0.1:{port}/ws", **kw)
            await ws.send("{}")
            await asyncio.wait_for(ws.recv(), 1)
            wrong.append(f"{name} was let in")
        except Exception:  # noqa: BLE001  (turned away: right)
            pass
    good, hurt = messages(rnd)
    kinds, closed, t0 = {}, 0, time.monotonic()
    ws = await talk()

    async def drain(ws):
        try:
            async for _ in ws:
                pass
        except websockets.ConnectionClosed:
            pass

    reader = asyncio.create_task(drain(ws))
    for i in range(a.n):
        kind = rnd.choices(["damaged", "whole but out of order", "not json", "sound", "deep", "big"], [60, 20, 8, 8, 2, 2])[0]
        kinds[kind] = kinds.get(kind, 0) + 1
        m: str | bytes = {"damaged": lambda: json.dumps(hurt(rnd.choice(good))), "whole but out of order": lambda: json.dumps(rnd.choice(good)), "not json": lambda: rnd.choice(["", "{", MARK, "[]", "null", "42", '{"type":', '{"type": "' + MARK + '"}']),
                          "sound": lambda: rnd.randbytes(rnd.choice([0, 1, 3, 640, 641, 64_000])), "deep": lambda: "[" * 5000 + "]" * 5000, "big": lambda: json.dumps({"type": "turn.text", "turn_id": "x", "text": MARK * 40_000})}[kind]()
        try:
            await ws.send(m)
        except websockets.ConnectionClosed:
            closed += 1
            ws = await talk()
            reader = asyncio.create_task(drain(ws))
        if i % 250 == 249:
            await asyncio.sleep(0.2)
            if not await asyncio.to_thread(up):
                wrong.append(f"not up any more after {i + 1} messages (exit {p.poll()})")
                break
    for path in ("/api/settings", "/api/memory", "/api/dictionary", "/api/scenes/../../etc/passwd/open", "/api/history?day=../../x", "/home/assets/../../settings.py", "/api/" + MARK):
        for method in ("GET", "POST", "PUT", "DELETE"):
            for body in (None, b"{", b"[]", json.dumps({"key": MARK, "value": MARK}).encode(), json.dumps({"key": "voice.speed", "value": 1e400}).encode(), json.dumps({"entries": MARK}).encode()):
                code = await asyncio.to_thread(http, path, method, body)
                if code == 500 or code == 200 and "passwd" in path:
                    wrong.append(f"{method} {path[:40]} {str(body)[:40]}: {code}")
    if not await asyncio.to_thread(up):
        wrong.append("not up at the end")
    await ws.close()
    reader.cancel()
    log = (d / "brain.log").read_text(errors="replace") + (d / "err.log").read_text(errors="replace")
    if MARK in log:
        line = next(x for x in log.splitlines() if MARK in x)
        wrong.append("what was sent is in the log: " + line[:160])
    traces = log.count("Traceback")
    print(f"{sum(kinds.values())} messages in {time.monotonic() - t0:.0f} s: {kinds}; connections closed {closed}; tracebacks in the log {traces}; the log has {len(log) // 1000} KB")
    for t in sorted({x.strip()[:150] for x in log.splitlines() if x and not x[0].isspace() and not x[0].isdigit() and ("Error" in x or "Exception" in x)})[:12]:
        print("   ", t)
    print("\n".join("WRONG: " + w for w in dict.fromkeys(wrong)) or "all right")
    p.stdin.close()
    p.wait(10)


if __name__ == "__main__":
    asyncio.run(main())
