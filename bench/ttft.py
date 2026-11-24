"""Time to first token for cold / warm-text / warm-image prompts (BUILD.md 21, Phase 0 step 4).

A  cold: nothing cached
B  warm text: L1 + L2 cached; screenshot + question new
C  warm image: everything except the question cached

Usage:
  uv run --project brain python bench/ttft.py --model qwen3_5_9b --runs 3 [--size 1280]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import psutil  # noqa: E402
from synth_ui import make_screen  # noqa: E402

from sidekick_brain import sysinfo  # noqa: E402
from sidekick_brain.llm.engine import ChatMessage, Fragment, GenParams, ImagePart, TextPart  # noqa: E402
from sidekick_brain.llm.factory import make_engine  # noqa: E402
from sidekick_brain.llm.profiles import load_models_config  # noqa: E402
from sidekick_brain.vision.images import make_model_image  # noqa: E402

RESULTS = Path(__file__).parent / "results"
SYSTEM_PROMPT = (Path(__file__).resolve().parents[1] / "brain" / "sidekick_brain" / "prompt" / "system_prompt.md")

FILLER_FACTS = [
    "Prefers short, direct answers.", "Works as a software engineer on macOS apps.",
    "Uses VS Code and Safari most of the day.", "Is learning Blender in the evenings.",
    "Likes keyboard shortcuts more than menus.", "Lives in a timezone where it is evening now.",
]
HISTORY = [
    ("what is this window?", "This is the Finder window showing your Downloads folder. [SEEN:Finder, Downloads folder open]"),
    ("how do I sort by date?", "Click the sort button at the top of the window and pick Date Added. [SEEN:Finder toolbar visible]"),
    ("and how do I show hidden files?", "Press Command, Shift and period together to toggle hidden files. [SEEN:Finder list view]"),
    ("can you open the terminal?", "I can't open apps yet, but you can press Command and Space and type Terminal. [SEEN:Spotlight closed]"),
    ("what does this error mean?", "It says the file is in use, so close the app that has it open and try again. [SEEN:error dialog about a file in use]"),
    ("thanks, what about this chart?", "The chart shows CPU usage spiking at noon, likely when the backup ran. [SEEN:Activity Monitor CPU chart]"),
]
QUESTION = "where do I turn on night shift in these display settings?"


def system_text(target_tokens: int, count_tokens) -> str:
    if SYSTEM_PROMPT.exists():
        base = SYSTEM_PROMPT.read_text()
    else:
        base = "You are Sidekick, a friendly expert who sits next to the user's cursor on their Mac.\n"
    base = base.replace("{COORD_SPEC}", "x and y are integers from 0 to 1000, relative to image 1.")
    base = base.replace("{PROFILE}", "\n".join("- " + f for f in FILLER_FACTS))
    base = base.replace("{VOLATILE}", "- Debugging a flaky build script.").replace("{DAILY}", "")
    text = base
    i = 0
    while count_tokens(text) < target_tokens:
        text += f"\nNote {i}: " + FILLER_FACTS[i % len(FILLER_FACTS)]
        i += 1
    return text


async def run(model_key: str, runs: int, size: int) -> dict:
    cfg = load_models_config()
    spec = cfg.models[model_key]
    eng = make_engine(spec)
    t = time.monotonic()
    await eng.load()
    load_s = time.monotonic() - t
    if hasattr(eng, "count_tokens"):
        count = eng.count_tokens
    else:
        count = lambda s: len(s) // 4  # noqa: E731
    sys_msg = ChatMessage("system", system_text(1200, count))
    hist = []
    for u, a in HISTORY:
        hist += [ChatMessage("user", u), ChatMessage("assistant", a)]
    gp = GenParams.from_sampling(spec.sampling, max_tokens=64)
    results = {"A": [], "B": [], "C": []}
    details = []
    for r in range(runs):
        full, _ = make_screen(500 + r)
        img = ImagePart.from_pil(make_model_image(full, size, spec.image_multiple))
        screen_line = TextPart(f"[screen] App: System Settings | Window: Displays | Image 1 is {img.width}x{img.height} | 17:03\n")
        q = TextPart(f"\n[user said] {QUESTION}")

        async def gen(conv, final):
            t0 = time.monotonic()
            ttft = None
            n = 0
            async for _ in eng.generate(conv, final, gp):
                if ttft is None:
                    ttft = time.monotonic() - t0
                n += 1
            total = time.monotonic() - t0
            return ttft, total, conv.last_stats

        # A cold
        conv = await eng.open_conversation([])
        ttft, total, st = await gen(conv, Fragment(messages=[sys_msg] + hist, open_parts=[screen_line, img, q]))
        results["A"].append(ttft)
        details.append({"run": r, "case": "A", "ttft": ttft, "total": total, **st.__dict__})

        # B warm text
        conv = await eng.open_conversation([sys_msg])
        await eng.extend(conv, Fragment(messages=hist))
        await eng.mark(conv)
        ttft, total, st = await gen(conv, Fragment(open_parts=[screen_line, img, q]))
        results["B"].append(ttft)
        details.append({"run": r, "case": "B", "ttft": ttft, "total": total, **st.__dict__})

        # C warm image (fresh image so the vision tower runs during warm-up)
        full2, _ = make_screen(900 + r)
        img2 = ImagePart.from_pil(make_model_image(full2, size, spec.image_multiple))
        conv = await eng.open_conversation([sys_msg])
        await eng.extend(conv, Fragment(messages=hist))
        await eng.mark(conv)
        tw = time.monotonic()
        await eng.extend(conv, Fragment(open_parts=[screen_line, img2]))
        warm_s = time.monotonic() - tw
        warm_stats = dict(conv.last_stats.__dict__)
        ttft, total, st = await gen(conv, Fragment(open_parts=[q]))
        results["C"].append(ttft)
        details.append({"run": r, "case": "C", "ttft": ttft, "total": total, "warm_s": warm_s, "warm": warm_stats, **st.__dict__})
        print(f"run {r}: A {results['A'][-1]:.2f}s  B {results['B'][-1]:.2f}s  C {results['C'][-1]:.2f}s (warm-up {warm_s:.2f}s)", flush=True)

    peak = None
    try:
        import mlx.core as mx

        peak = mx.get_peak_memory() / 1e9
    except Exception:  # noqa: BLE001
        pass
    summary = {
        "model": model_key,
        "engine": spec.engine,
        "image": f"{img.width}x{img.height}",
        "load_s": load_s,
        "median_ttft": {k: statistics.median(v) for k, v in results.items()},
        "decode_tps_median": statistics.median([d["decode_tps"] for d in details if d.get("decode_tps")] or [0]),
        "mlx_peak_gb": peak,
        "rss_gb": psutil.Process().memory_info().rss / 1e9,
        "memory": sysinfo.snapshot(),
    }
    return {"summary": summary, "details": details}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen3_5_9b")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--size", type=int, default=1280)
    a = ap.parse_args()
    res = asyncio.run(run(a.model, a.runs, a.size))
    RESULTS.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    out = RESULTS / f"ttft_{a.model}_{a.size}_{stamp}.json"
    out.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(res["summary"], indent=1, default=str))
    print("saved", out)


if __name__ == "__main__":
    main()
