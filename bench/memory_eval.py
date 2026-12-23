"""How much memory does Clack's brain take, and what does it cost in speed?

Runs the real server in this process with a scratch home folder and drives it with fake_shell.py: questions about a new
screenshot every turn, pointing, and orders on a simulated Mac. A thread samples what macOS counts for the process
(the physical footprint, "Memory" in Activity Monitor) and what MLX holds: `live` is in use, `cache` is freed GPU
memory it keeps. The voice is made but played silently.

Usage:
  uv run --project brain python bench/memory_eval.py [--tag name] [--script "question|question"]
"""

from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import os
import statistics
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent
SCRIPT = ("What does this window do?|Where is the settings button?|Can you turn on dark mode?|Explain how a heat pump works|"
          "Which button should I press to save?|Make a new note that says buy eggs|What can I click in here?|Where do I go to export this?")


class _Usage(ctypes.Structure):
    """rusage_info_v4 up to the fields used here (libproc)."""

    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [(f"f{i}", ctypes.c_uint64) for i in range(35)]


def footprint() -> tuple[float, float]:
    """(now, highest ever) physical footprint of this process in GB. Calls: proc_pid_rusage."""
    u = _Usage()
    ctypes.CDLL(None).proc_pid_rusage(os.getpid(), 4, ctypes.byref(u))
    return u.f7 / 1e9, u.f28 / 1e9


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="")
    ap.add_argument("--script", default=SCRIPT)
    ap.add_argument("--idle", type=float, default=0.0, help="seconds to wait at the end: what is given back when nobody uses it")
    a = ap.parse_args()
    home = Path(tempfile.mkdtemp(prefix="clack-mem-"))
    os.environ["CLACK_HOME"] = str(home)

    import mlx.core as mx
    import numpy as np
    import uvicorn

    from clack_brain.server import Brain, create_app
    from clack_brain.tts import player

    real = player.AudioPlayer.enqueue
    player.AudioPlayer.enqueue = lambda self, tag, audio: real(self, tag, np.zeros_like(audio))
    rows: list[tuple] = []
    stop = threading.Event()
    t0 = time.monotonic()

    def sample() -> None:
        while not stop.wait(0.1):
            rows.append((time.monotonic() - t0, footprint()[0], mx.get_active_memory() / 1e9, mx.get_cache_memory() / 1e9))

    threading.Thread(target=sample, daemon=True).start()
    brain = Brain(token="mem", load_models=True)
    brain.port = 8799
    server = uvicorn.Server(uvicorn.Config(create_app(brain), port=8799, log_level="warning", ws_max_size=64 * 1024 * 1024))
    serving = asyncio.create_task(server.serve())
    while not brain.models.progress.ready:
        await asyncio.sleep(0.2)
    await asyncio.sleep(1)
    load_s, at_load, peak_load = time.monotonic() - t0, rows[-1], max(r[1] for r in rows)
    n = len(rows)
    q = a.script.split("|")
    p = await asyncio.create_subprocess_exec(sys.executable, str(HERE / "fake_shell.py"), "--url", "ws://127.0.0.1:8799/ws", "--token", "mem", "--script", a.script,
                                             "--turns", str(len(q)), "--new-screen", "--actions", "--ax", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    out = (await p.communicate())[0].decode()
    print(out[-6000:])
    if a.idle:
        await asyncio.sleep(a.idle)
    work = rows[n:]
    m = [json.loads(x) for f in (home / "metrics").glob("*") for x in f.read_text().splitlines()]

    def ms(k0: str, k1: str) -> float | None:
        v = [r[k1] - r[k0] for r in m if r.get(k0) is not None and r.get(k1) is not None]
        return round(statistics.median(v)) if v else None

    steps = [s for r in m for s in r.get("act_model_s", [])]
    res = {"tag": a.tag, "load_s": round(load_s, 1), "loaded_gb": round(at_load[1], 2), "loaded_live_gb": round(at_load[2], 2), "peak_loading_gb": round(peak_load, 2),
           "work_median_gb": round(statistics.median(r[1] for r in work), 2), "work_peak_gb": round(max(r[1] for r in work), 2), "end_gb": round(work[-1][1], 2),
           "live_max_gb": round(max(r[2] for r in work), 2), "cache_max_gb": round(max(r[3] for r in work), 2), "end_cache_gb": round(work[-1][3], 2),
           "turns": len(m), "first_audio_ms": ms("t_chord_up", "t_first_audio"), "stt_ms": ms("t_chord_up", "t_stt_final"),
           "screenshot_ms": ms("t_screenshot_ready", "t_warm_done"), "act_step_s": round(statistics.median(steps), 2) if steps else None,
           "tps": round(statistics.median([r["decode_tps"] for r in m if r.get("decode_tps")] or [0]), 1)}
    print(json.dumps(res, indent=1))
    if a.tag:
        (HERE / "results" / f"memory_{a.tag}_{datetime.now().strftime('%Y%m%d-%H%M')}.json").write_text(json.dumps({**res, "metrics": m}, indent=1))
    stop.set()
    server.should_exit = True
    await serving


if __name__ == "__main__":
    asyncio.run(main())
