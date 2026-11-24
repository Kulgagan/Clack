"""Pointing eval (BUILD.md 20.4) and the Phase 2 presence_penalty decision.

Asks the talk model questions with the real system prompt, then scores the
first POINT tag: raw, after AX snap, and after zoom refine. Reports hit rate
(point inside the target box) and median distance per app and per subset
(ax / manual). With --presence it also compares reply quality across
presence_penalty values: malformed or leaked tags, misplaced walkthrough
lines, SEEN coverage and reply length.

Usage:
  uv run --project brain python bench/pointing_eval.py            # bench/fixtures/pointing/set.jsonl
  uv run --project brain python bench/pointing_eval.py --synthetic --presence 1.5,0.5
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import statistics
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))

from sidekick_brain.llm.engine import ChatMessage, Fragment, GenParams, ImagePart, TextPart  # noqa: E402
from sidekick_brain.llm.factory import make_engine  # noqa: E402
from sidekick_brain.llm.profiles import load_models_config  # noqa: E402
from sidekick_brain.parse.tags import Tag, parse_all, parse_tag, strip_tags  # noqa: E402
from sidekick_brain.prompt import builder  # noqa: E402
from sidekick_brain.vision import coords as C  # noqa: E402
from sidekick_brain.vision.images import centered_crop, make_model_image  # noqa: E402
from sidekick_brain.vision.snap import Element, snap_point  # noqa: E402

ROOT = Path(__file__).parent / "fixtures" / "pointing"
RESULTS = Path(__file__).parent / "results"
LEAK = re.compile(r"\b(tag|POINT|CIRCLE|moves? (your|the) cursor|buddy cursor)\b", re.IGNORECASE)
WALK = "ready for the next step"


def load_real() -> list[dict]:
    p = ROOT / "set.jsonl"
    if not p.exists():
        return []
    items = []
    for line in p.read_text().splitlines():
        if not line.strip():
            continue
        it = json.loads(line)
        meta = json.loads((ROOT / it["meta"]).read_text())
        it["full"] = Image.open(ROOT / it["image"]).convert("RGB")
        it["display"] = meta["display"]["size_pt"]
        it["elements"] = [Element(id=e["id"], role=e["role"], frame=tuple(e["frame"]), title=e.get("title", ""),
                                  description=e.get("description", ""), value=str(e.get("value", ""))) for e in meta["elements"]]
        items.append(it)
    return items


def load_synthetic(n: int, q: int) -> list[dict]:
    from synth_ui import make_dense_screen, make_screen

    items = []
    for i in range(n):
        dense = i % 2 == 1
        full, buttons = (make_dense_screen if dense else make_screen)(4000 + i)
        els = [Element(id=k + 1, role="AXButton", frame=(b.box[0] / 2, b.box[1] / 2, (b.box[2] - b.box[0]) / 2, (b.box[3] - b.box[1]) / 2),
                       title=b.label) for k, b in enumerate(buttons)]
        for b in buttons[:q]:
            items.append({"full": full, "display": [full.width / 2, full.height / 2], "elements": els,
                          "app": "synthetic-dense" if dense else "synthetic-buttons", "subset": "ax",
                          "question": f"Where is the {b.label} {'setting' if dense else 'button'}?", "label": b.label,
                          "box": [b.box[0] / 2, b.box[1] / 2, (b.box[2] - b.box[0]) / 2, (b.box[3] - b.box[1]) / 2], "img_key": i})
    return items


def inside(p, box) -> bool:
    x, y, w, h = box
    return x <= p[0] <= x + w and y <= p[1] <= y + h


def dist(p, box) -> float:
    x, y, w, h = box
    return math.hypot(p[0] - (x + w / 2), p[1] - (y + h / 2))


async def zoom_refine(eng, full, g, xd, yd, label):
    xf, yf = C.display_to_full(xd, yd, g.full, g.display)
    crop, tf = centered_crop(full, xf, yf, 512)
    q = (f"This is a zoomed part of the screen. Point at '{label}'. Coordinates: x and y are integers from 0 to 1000, "
         "relative to this image. Reply only with [POINT:x,y:label].")
    out = await eng.complete([ChatMessage("user", [ImagePart.from_pil(crop), TextPart(q)])],
                             GenParams(temperature=0.0, top_p=1.0, top_k=0, max_tokens=30))
    for ev in parse_all(out):
        if isinstance(ev, Tag) and ev.name == "POINT":
            p = parse_tag(ev)
            if p and len(p.numbers) == 2:
                nx, ny = C.crop_model_point_to_display(p.numbers[0], p.numbers[1], g.coord_format, tf, g.full, g.display)
                nxf, nyf = C.display_to_full(nx, ny, g.full, g.display)
                if math.hypot(nxf - xf, nyf - yf) <= 200:
                    return nx, ny
    return None


OPTS = {"screen_size": True, "prompt_extra": "", "ground": True}


async def run_all(items: list[dict], presences: list[float], zoom: bool, model: str) -> dict[float, list[dict]]:
    cfg = load_models_config()
    spec = cfg.models[model]
    eng = make_engine(spec)
    await eng.load()
    return {pp: await run(eng, spec, items, pp, zoom) for pp in presences}


async def run(eng, spec, items: list[dict], presence: float, zoom: bool) -> list[dict]:
    l1 = builder.build_l1(coord_format=spec.resolved_coord_format, image_size=None, profile_md="", volatile_md="", daily=[])
    if OPTS["prompt_extra"]:
        l1 = ChatMessage("system", l1.content + "\n" + OPTS["prompt_extra"])
    conv = await eng.open_conversation([l1])
    base = await eng.mark(conv)
    params = GenParams.from_sampling(spec.sampling, max_tokens=300, presence_penalty=presence)
    rows = []
    last_key = object()
    m_img = None
    for it in items:
        full = it["full"]
        mimg = make_model_image(full, spec.max_image_side, spec.image_multiple)
        g = C.TurnGeometry(C.Size(mimg.width, mimg.height), C.Size(full.width, full.height),
                           C.Size(it["display"][0], it["display"][1]), spec.resolved_coord_format)
        key = it.get("img_key", it.get("image"))
        if key != last_key:
            await eng.rollback(conv, base)
            line = builder.screen_line(it["app"], "", mimg.width, mimg.height)
            if not OPTS["screen_size"]:
                line = re.sub(r" \| Image 1 is \d+x\d+", "", line)
            # same order as talk mode: screenshot first, screen line after it
            await eng.extend(conv, Fragment(open_parts=[ImagePart.from_pil(mimg)]))
            m_img = await eng.mark(conv, keep=True)
            last_key = key
        out = []
        final = [TextPart("\n" + line), TextPart(builder.user_said(it["question"]))]
        async for piece in eng.generate(conv, Fragment(open_parts=final), params):
            out.append(piece)
        await eng.rollback(conv, m_img)
        text = "".join(out)
        row = {"app": it["app"], "subset": it["subset"], "question": it["question"], "reply": text}
        tags = [e for e in parse_all(text) if isinstance(e, Tag)]
        pt_tag = next((parse_tag(e) for e in tags if e.name == "POINT"), None)
        row["malformed"] = sum(1 for e in tags if parse_tag(e) is None)
        spoken = strip_tags(text)
        row["leak"] = bool(LEAK.search(spoken))
        row["walkthrough_line"] = WALK in spoken.lower()
        row["has_seen"] = any(e.name == "SEEN" for e in tags)
        row["words"] = len(spoken.split())
        if pt_tag and len(pt_tag.numbers) == 2:
            raw = C.model_point_to_display(pt_tag.numbers[0], pt_tag.numbers[1], g)
            grounded = raw
            if OPTS["ground"]:
                from sidekick_brain.vision.ground import ground

                gp = await ground(eng, conv, m_img, pt_tag.label or it["label"], "point")
                if gp is not None:
                    cand = C.model_point_to_display(gp[0], gp[1], g)
                    if math.hypot(cand[0] - raw[0], cand[1] - raw[1]) <= 400:
                        grounded = cand
            snap = snap_point(grounded, pt_tag.label, it["elements"], (g.display.w, g.display.h))
            row.update(raw_hit=inside(raw, it["box"]), raw_dist=dist(raw, it["box"]),
                       ground_hit=inside(grounded, it["box"]), ground_dist=dist(grounded, it["box"]),
                       snap_hit=inside((snap.x, snap.y), it["box"]), snapped=snap.snapped)
            if zoom:
                ref = None if snap.snapped else await zoom_refine(eng, full, g, raw[0], raw[1], pt_tag.label or it["label"])
                p = (snap.x, snap.y) if snap.snapped else (ref or raw)
                row["zoom_hit"] = inside(p, it["box"])
        else:
            row.update(raw_hit=False, ground_hit=False, snap_hit=False, raw_dist=None, snapped=False, no_point=True)
        rows.append(row)
        print(json.dumps({k: v for k, v in row.items() if k != "reply"}), flush=True)
    return rows


def report(rows: list[dict], presence: float) -> str:
    lines = [f"## presence_penalty {presence}: {len(rows)} questions"]
    groups = defaultdict(list)
    for r in rows:
        groups["all"].append(r)
        groups[f"subset {r['subset']}"].append(r)
        groups[f"app {r['app']}"].append(r)
    for name, rs in groups.items():
        n = len(rs)
        d = [r["raw_dist"] for r in rs if r.get("raw_dist") is not None]
        line = (f"- {name}: raw hit {sum(r['raw_hit'] for r in rs) / n:.0%}, grounded hit {sum(r.get('ground_hit', False) for r in rs) / n:.0%}, "
                f"grounded+snapped hit {sum(r['snap_hit'] for r in rs) / n:.0%}")
        if OPTS.get("zoom"):
            line += f", +zoom hit {sum(r.get('zoom_hit', False) for r in rs) / n:.0%}"
        line += f", median raw distance {statistics.median(d):.0f} pt" if d else ""
        lines.append(line)
    n = len(rows)
    lines.append(f"- reply quality: no POINT {sum(bool(r.get('no_point')) for r in rows)}, malformed tags {sum(r['malformed'] for r in rows)}, "
                 f"tag talk leaked {sum(r['leak'] for r in rows)}/{n}, walkthrough line misused {sum(r['walkthrough_line'] for r in rows)}/{n}, "
                 f"SEEN present {sum(r['has_seen'] for r in rows)}/{n}, median spoken words {statistics.median(r['words'] for r in rows)}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen3_5_9b")
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--n", type=int, default=8, help="synthetic screens")
    ap.add_argument("--q", type=int, default=3, help="questions per synthetic screen")
    ap.add_argument("--presence", default="1.5", help="comma list of presence_penalty values")
    ap.add_argument("--zoom", action="store_true", help="also score zoom refine")
    ap.add_argument("--no-screen-size", action="store_true", help="omit 'Image 1 is WxH' from the screen line")
    ap.add_argument("--prompt-extra", default="", help="extra line appended to the system prompt")
    ap.add_argument("--label", default="", help="tag for the results file")
    ap.add_argument("--no-ground", action="store_true", help="skip the grounding pass")
    a = ap.parse_args()
    OPTS["screen_size"] = not a.no_screen_size
    OPTS["prompt_extra"] = a.prompt_extra
    OPTS["ground"] = not a.no_ground
    OPTS["zoom"] = a.zoom
    items = load_synthetic(a.n, a.q) if a.synthetic else load_real()
    if not items:
        raise SystemExit("no eval items: capture samples with the shell's Debug > Capture eval sample, then run make_pointing_set.py")
    out = []
    results = asyncio.run(run_all(items, [float(x) for x in a.presence.split(",")], a.zoom, a.model))
    for pp, rows in results.items():
        out.append(report(rows, pp))
        RESULTS.mkdir(exist_ok=True)
        tag = "synthetic" if a.synthetic else "real"
        (RESULTS / f"pointing_{tag}_pp{pp}_{datetime.now().strftime('%Y%m%d-%H%M')}.json").write_text(json.dumps(rows, indent=1))
    text = "\n\n".join(out)
    (RESULTS / f"pointing_{'synthetic' if a.synthetic else 'real'}{a.label}_{datetime.now().strftime('%Y%m%d-%H%M')}.md").write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
