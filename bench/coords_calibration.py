"""Determine a model's native coordinate format (BUILD.md 10.3).

Usage:
  uv run --project brain python bench/coords_calibration.py --model qwen3_5_9b --sizes 1024,1280,1536
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from synth_ui import make_dense_screen, make_screen  # noqa: E402

from sidekick_brain.llm.engine import ChatMessage, Fragment, GenParams, ImagePart, TextPart  # noqa: E402
from sidekick_brain.llm.factory import make_engine  # noqa: E402
from sidekick_brain.llm.profiles import load_models_config  # noqa: E402
from sidekick_brain.parse.tags import Tag, parse_all, parse_tag  # noqa: E402
from sidekick_brain.vision.coords import COORD_FORMATS, coord_spec, model_to_image  # noqa: E402
from sidekick_brain.vision.images import make_model_image  # noqa: E402

RESULTS = Path(__file__).parent / "results"
SCALE = 2.0  # synthetic screens are Retina 2x


def parse_point(text: str) -> tuple[float, float] | None:
    for ev in parse_all(text):
        if isinstance(ev, Tag) and ev.name == "POINT":
            p = parse_tag(ev)
            if p and len(p.numbers) == 2:
                return p.numbers[0], p.numbers[1]
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*[, ]\s*(-?\d+(?:\.\d+)?)", text)
    if m:
        return float(m.group(1)), float(m.group(2))
    return None


def score(pt, fmt, wi, hi, wf, hf, button):
    xi, yi = model_to_image(pt[0], pt[1], fmt, wi, hi)
    xf, yf = xi * wf / wi, yi * hf / hi
    cx, cy = button.center
    err_pt = math.hypot(xf - cx, yf - cy) / SCALE
    x1, y1, x2, y2 = button.box
    return err_pt, (x1 <= xf <= x2 and y1 <= yf <= y2)


async def run(model_key: str, sizes: list[int], n_images: int, q_per_image: int, prompt_b_fmt: str | None, dense: bool = False):
    cfg = load_models_config()
    spec = cfg.models[model_key]
    eng = make_engine(spec)
    await eng.load()
    gp = GenParams(temperature=0.0, top_p=1.0, top_k=0, max_tokens=40)
    rows = []
    timings: dict[int, list[float]] = {s: [] for s in sizes}
    for size in sizes:
        conv = await eng.open_conversation([])
        base = await eng.mark(conv)
        for i in range(n_images):
            full, buttons = (make_dense_screen if dense else make_screen)(1000 + i)
            mimg = make_model_image(full, size, spec.image_multiple)
            part = ImagePart.from_pil(mimg)
            await eng.rollback(conv, base)
            t = time.monotonic()
            await eng.extend(conv, Fragment(open_parts=[part]))
            timings[size].append(time.monotonic() - t)
            m_img = await eng.mark(conv)
            targets = buttons[: q_per_image]
            for b in targets:
                for variant in ("A", "B") if prompt_b_fmt else ("A",):
                    if variant == "A":
                        q = f"Point at the {'control' if dense else 'button'} labeled '{b.label}'. Reply only with [POINT:x,y:label]."
                    else:
                        spec_txt = coord_spec(prompt_b_fmt, mimg.width, mimg.height)
                        q = f"Point at the {'control' if dense else 'button'} labeled '{b.label}'. Coordinates: {spec_txt} Reply only with [POINT:x,y:label]."
                    out = []
                    async for piece in eng.generate(conv, Fragment(open_parts=[TextPart(q)]), gp):
                        out.append(piece)
                    await eng.rollback(conv, m_img)
                    text = "".join(out)
                    pt = parse_point(text)
                    row = {"size": size, "image": i, "label": b.label, "variant": variant, "reply": text,
                           "wi": mimg.width, "hi": mimg.height}
                    if pt:
                        for fmt in COORD_FORMATS:
                            e, hit = score(pt, fmt, mimg.width, mimg.height, full.width, full.height, b)
                            row[f"err_{fmt}"] = e
                            row[f"hit_{fmt}"] = hit
                    rows.append(row)
            print(f"size {size} image {i + 1}/{n_images} done ({timings[size][-1]:.1f}s warm)", flush=True)
    return rows, timings


def summarize(rows, timings):
    lines = []
    sizes = sorted({r["size"] for r in rows})
    variants = sorted({r["variant"] for r in rows})
    for size in sizes:
        for v in variants:
            sub = [r for r in rows if r["size"] == size and r["variant"] == v]
            parsed = [r for r in sub if "err_norm1000" in r]
            lines.append(f"size {size} prompt {v}: {len(parsed)}/{len(sub)} parsed")
            for fmt in COORD_FORMATS:
                if not parsed:
                    continue
                med = statistics.median(r[f"err_{fmt}"] for r in parsed)
                hit = sum(r[f"hit_{fmt}"] for r in parsed) / len(sub)
                lines.append(f"  {fmt:9s} median error {med:7.1f} pt   hit rate {hit:5.1%}")
        if timings.get(size):
            lines.append(f"  warm image extend: median {statistics.median(timings[size]):.2f}s (first {timings[size][0]:.2f}s)")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen3_5_9b")
    ap.add_argument("--sizes", default="1280")
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--q", type=int, default=2)
    ap.add_argument("--prompt-b", default=None, help="coord format to state explicitly (prompt B)")
    ap.add_argument("--dense", action="store_true", help="dense small-text settings screens")
    a = ap.parse_args()
    sizes = [int(s) for s in a.sizes.split(",")]
    rows, timings = asyncio.run(run(a.model, sizes, a.n, a.q, a.prompt_b, a.dense))
    RESULTS.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    tag = "_dense" if a.dense else ""
    out = RESULTS / f"coords_{a.model}{tag}_{stamp}.json"
    out.write_text(json.dumps({"rows": rows, "timings": {str(k): v for k, v in timings.items()}}, indent=1))
    s = summarize(rows, timings)
    (RESULTS / f"coords_{a.model}{tag}_{stamp}.md").write_text(s + "\n")
    print(s)
    print("saved", out)


if __name__ == "__main__":
    main()
