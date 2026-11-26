"""Which way of asking the 9B "where is X?" lands on X?

Grounding re-asks every point's label on a fork of the conversation (vision/ground.py). This compares
ways of asking, greedy, on drawn screens whose parts are known (diagram_pointing_eval.py's five, plus
the neural network and transformer from explain_pointing_eval.py):

  tag        production: fork after the screenshot, "Point at 'X'. Reply only with [POINT:x,y:X]."
  bbox       fork, Qwen's own grounding format: a JSON bbox_2d (0..1000), scored at its center
  point2d    fork, Qwen's own point format: a JSON point_2d (0..1000)
  bbox_clean the bbox question in a fresh conversation holding only the screenshot (no system prompt,
             no history), to see how much the long system prompt costs
  circle     fork, Clack's own box tag: "Draw a box around 'X'. Reply only with [CIRCLE:x1,y1,x2,y2:X]"
  bbox_pre   fork, the bbox question with the answer started for the model: ```json [{"bbox_2d": [

Usage: uv run --project brain python bench/grounding_formats_eval.py [--methods tag,bbox,...]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import time
from datetime import datetime

from diagram_pointing_eval import RESULTS, SCREENS, H, W, error
from explain_pointing_eval import neural_net, transformer

from clack_brain.llm.engine import ChatMessage, Fragment, GenParams, ImagePart, TextPart
from clack_brain.llm.factory import make_engine
from clack_brain.llm.profiles import load_models_config
from clack_brain.prompt import builder
from clack_brain.vision import coords as C
from clack_brain.vision.images import make_model_image

GREEDY = GenParams(temperature=0.0, top_p=1.0, top_k=0, max_tokens=60)
BBOX_PREFIX = '```json\n[\n\t{"bbox_2d": ['
ZOOM_FORMAT = "tag"
NUM = r"(-?\d+(?:\.\d+)?)"


def ask(method: str, label: str) -> str:
    if method == "tag":
        return f"\nPoint at '{label}'. Reply only with [POINT:x,y:{label}]."
    if method == "circle":
        return (f"\nDraw a box around '{label}'. Reply only with [CIRCLE:x1,y1,x2,y2:{label}], "
                "where x1,y1 is the top-left corner and x2,y2 the bottom-right corner.")
    if method in ("bbox", "bbox_clean", "bbox_pre"):
        return f"\nLocate {label} in image 1, and output its bbox coordinates in JSON format."
    if method == "point2d":
        return f"\nPoint to {label} in image 1, and output its coordinates in JSON format."
    raise ValueError(method)


def parse(method: str, out: str):
    if method == "tag":
        m = re.search(rf"\[POINT:\s*{NUM}\s*,\s*{NUM}", out)
        return (float(m.group(1)), float(m.group(2))) if m else None
    if method == "circle":
        m = re.search(rf"\[CIRCLE:\s*{NUM}\s*,\s*{NUM}\s*,\s*{NUM}\s*,\s*{NUM}", out)
        return ((float(m.group(1)) + float(m.group(3))) / 2, (float(m.group(2)) + float(m.group(4))) / 2) if m else None
    if method == "bbox_pre":
        out = '{"bbox_2d": [' + out
    m = re.search(rf'"bbox_2d"\s*:\s*\[\s*{NUM}\s*,\s*{NUM}\s*,\s*{NUM}\s*,\s*{NUM}', out)
    if m:
        x1, y1, x2, y2 = (float(m.group(i)) for i in range(1, 5))
        return ((x1 + x2) / 2, (y1 + y2) / 2)
    m = re.search(rf'"point_2d"\s*:\s*\[\s*{NUM}\s*,\s*{NUM}', out)
    if m:
        return (float(m.group(1)), float(m.group(2)))
    m = re.search(rf"\[\s*{NUM}\s*,\s*{NUM}\s*,\s*{NUM}\s*,\s*{NUM}\s*\]", out)  # a bare box
    if m:
        x1, y1, x2, y2 = (float(m.group(i)) for i in range(1, 5))
        return ((x1 + x2) / 2, (y1 + y2) / 2)
    return None


ZOOM_BOX_PREFIX = '```json\n[\n\t{"bbox_2d": ['


def zoom_box_question(label: str) -> str:
    """Tried and not adopted (zoom asking for a box: 32/58 hits after the pipeline against 34/58).
    The zoom question in Qwen's own grounding format (a JSON bbox_2d, 0..1000 of the crop). Calls: nothing."""
    return f"Locate {label} in this image, and output its bbox coordinates in JSON format."


def parse_box(out: str) -> tuple[float, float] | None:
    """The center of the first box in a reply that continues ZOOM_BOX_PREFIX ("x1, y1, x2, y2]..."), 0..1000.
    Calls: nothing."""
    import re

    m = re.match(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)", out)
    if not m:
        return None
    x1, y1, x2, y2 = (float(m.group(i)) for i in range(1, 5))
    if not (0 <= x1 <= x2 <= 1000 and 0 <= y1 <= y2 <= 1000):
        return None
    return (x1 + x2) / 2, (y1 + y2) / 2


async def zoomed_box_center(engine, crop, tf: C.CropTransform, label: str, g: C.TurnGeometry,
                            start_f: tuple[float, float], accept_f: float, params: GenParams) -> tuple[float, float] | None:
    """Like zoomed_point, but asks for a box in Qwen's grounding format and takes its center. The answer is
    started for the model (ZOOM_BOX_PREFIX), so it can only continue with the box's numbers.

    Calls: engine.complete, parse_box, C.crop_model_point_to_display, C.display_to_full.
    Needs: the crop, its transform and the geometry; params with answer_prefix support (MLX).
    """
    from dataclasses import replace

    from clack_brain.llm.engine import ChatMessage, ImagePart, TextPart

    try:
        out = await engine.complete([ChatMessage("user", [ImagePart.from_pil(crop), TextPart(zoom_box_question(label))])],
                                    replace(params, answer_prefix=ZOOM_BOX_PREFIX, stop=["]"]))
    except Exception:  # noqa: BLE001
        return None
    c = parse_box(out)
    if c is None:
        return None
    nx, ny = C.crop_model_point_to_display(c[0], c[1], "norm1000", tf, g.full, g.display)
    nxf, nyf = C.display_to_full(nx, ny, g.full, g.display)
    if ((nxf - start_f[0]) ** 2 + (nyf - start_f[1]) ** 2) ** 0.5 <= accept_f:
        return nx, ny
    return None


async def finish(eng, s, g, words, label, xy_model):
    """The rest of production pointing (pointing.Pointing.overlays) after grounding: snap to on-screen text,
    and when nothing is there to snap to, zoom (640 px crop shrunk to 384, accepted within 288 px).
    Returns the final display point."""
    from PIL import Image

    from clack_brain.pointing import REFINE_MIN_PT, ZOOM_ACCEPT_F, ZOOM_CROP_F, ZOOM_IMAGE  # noqa: F401
    from clack_brain.vision.images import centered_crop
    from clack_brain.vision.snap import snap_point
    from clack_brain.vision.zoom import zoomed_point

    x, y = C.model_point_to_display(xy_model[0], xy_model[1], g)
    r = snap_point((x, y), label, words, (W, H))
    if r.snapped:
        return (r.x, r.y), "snap"
    xf, yf = C.display_to_full(x, y, g.full, g.display)
    crop, tf = centered_crop(s.img, xf, yf, ZOOM_CROP_F)
    if crop.width > ZOOM_IMAGE:
        size = (ZOOM_IMAGE, max(1, round(ZOOM_IMAGE * crop.height / crop.width)))
        crop = crop.resize(size, Image.Resampling.LANCZOS)
        tf = C.CropTransform(tf.origin_f, tf.size_f, size)
    if ZOOM_FORMAT == "bbox":
        params = GenParams(temperature=0.0, top_p=1.0, top_k=0, max_tokens=30, timeout_s=8, urgent=True)
        z = await zoomed_box_center(eng, crop, tf, label, g, (xf, yf), ZOOM_ACCEPT_F, params)
    else:
        spec_txt = C.coord_spec(g.coord_format, crop.width, crop.height).replace("image 1", "this image")
        q = (f"This is a zoomed part of the screen. Point at '{label}'. Coordinates: {spec_txt} "
             "Reply only with [POINT:x,y:label].")
        params = GenParams(temperature=0.0, top_p=1.0, top_k=0, max_tokens=30, timeout_s=8, urgent=True)
        z = await zoomed_point(eng, crop, tf, q, g, (xf, yf), ZOOM_ACCEPT_F, params)
    if z is None:
        return (x, y), "ground"
    r = snap_point(z, label, words, (W, H))
    return ((r.x, r.y), "zoom+snap") if r.snapped else (z, "zoom")


async def run(methods: list[str], pipeline: bool = False) -> list[dict]:
    cfg = load_models_config()
    spec = cfg.models[cfg.profiles["balanced"]["talk"]]
    eng = make_engine(spec)
    await eng.load()
    l1 = builder.build_l1(coord_format=spec.resolved_coord_format, image_size=None, profile_md="", volatile_md="", daily=[])
    conv = await eng.open_conversation([l1])
    base = await eng.mark(conv)
    clean = await eng.open_conversation([ChatMessage("system", "You are a helpful assistant.")]) if "bbox_clean" in methods else None
    clean_base = await eng.mark(clean) if clean else None
    rows = []
    if pipeline:
        from diagram_pointing_eval import ocr_elements
    for make in [*SCREENS, neural_net, transformer]:
        s = make()
        words = ocr_elements(s.img) if pipeline else []
        mimg = make_model_image(s.img, spec.max_image_side, spec.image_multiple)
        g = C.TurnGeometry(C.Size(mimg.width, mimg.height), C.Size(s.img.width, s.img.height), C.Size(W, H), "norm1000")
        await eng.rollback(conv, base)
        await eng.extend(conv, Fragment(open_parts=[ImagePart.from_pil(mimg)]))
        m_img = await eng.mark(conv, keep=True)
        if clean:
            await eng.rollback(clean, clean_base)
            await eng.extend(clean, Fragment(open_parts=[ImagePart.from_pil(mimg)]))
            c_img = await eng.mark(clean, keep=True)
        for tgt in s.targets:
            label = tgt["label"]
            row = {"screen": s.name, "label": label, "kind": tgt["kind"]}
            for method in methods:
                fork = await eng.fork(clean if method == "bbox_clean" else conv, c_img if method == "bbox_clean" else m_img)
                t = time.monotonic()
                out = []
                params = GREEDY if method != "bbox_pre" else GenParams(temperature=0.0, top_p=1.0, top_k=0, max_tokens=24,
                                                                     answer_prefix=BBOX_PREFIX)
                async for piece in eng.generate(fork, Fragment(open_parts=[TextPart(ask(method, label))]), params):
                    out.append(piece)
                    if method in ("tag", "circle", "bbox_pre") and "]" in piece:
                        break
                    if method in ("bbox", "bbox_clean") and re.search(rf'"bbox_2d"\s*:\s*\[[^\]]*\]', "".join(out)):
                        break
                text = "".join(out)
                xy = parse(method, text)
                d = C.model_point_to_display(xy[0], xy[1], g) if xy else None
                row[method] = {"err": error(d, tgt) if d else None, "s": round(time.monotonic() - t, 2), "out": text[:120]}
                if pipeline:
                    if xy is None:  # no answer: production keeps the reply's own guess; use the screen middle
                        xy = (500.0, 500.0)
                    (fx, fy), how = await finish(eng, s, g, words, label, xy)
                    row[method]["final_err"] = error((fx, fy), tgt)
                    row[method]["how"] = how
            rows.append(row)
            print(json.dumps({"t": f"{s.name}: {label}", **{m: row[m]["err"] and round(row[m]["err"]) for m in methods}}), flush=True)
    return rows


def pipeline_report(rows: list[dict], methods: list[str]) -> str:
    lines = ["", "## After snapping to on-screen text and zooming (the whole production path)", "",
             "| Method | Hit rate | Within 15 pt | Within 30 pt | Median error | Mean error | Snapped | Zoomed |", "|---|---|---|---|---|---|---|---|"]
    for m in methods:
        e = [r[m]["final_err"] for r in rows]
        how = [r[m]["how"] for r in rows]
        lines.append(f"| {m} | {sum(x == 0 for x in e)}/{len(e)} | {sum(x <= 15 for x in e)}/{len(e)} | {sum(x <= 30 for x in e)}/{len(e)} | "
                     f"{statistics.median(e):.0f} pt | {statistics.mean(e):.0f} pt | {sum('snap' in h for h in how)} | {sum('zoom' in h for h in how)} |")
    lines += ["", "| Screen | " + " | ".join(methods) + " |", "|---|" + "---|" * len(methods)]
    for name in dict.fromkeys(r["screen"] for r in rows):
        rs = [r for r in rows if r["screen"] == name]
        lines.append(f"| {name} | " + " | ".join(f"{sum(r[m]['final_err'] == 0 for r in rs)}/{len(rs)}" for m in methods) + " |")
    return "\n".join(lines) + "\n"


def report(rows: list[dict], methods: list[str]) -> str:
    lines = [f"# Grounding formats ({datetime.now():%Y-%m-%d %H:%M})", "",
             f"{len(rows)} parts on {len({r['screen'] for r in rows})} screens, greedy. Hit = on the part (lines and dots: within 14 pt).", "",
             "| Method | Hit rate | Within 30 pt | Median error | Mean error | No answer | Median time |", "|---|---|---|---|---|---|---|"]
    for m in methods:
        errs = [r[m]["err"] for r in rows if r[m]["err"] is not None]
        none = sum(r[m]["err"] is None for r in rows)
        lines.append(f"| {m} | {sum(e == 0 for e in errs)}/{len(rows)} | {sum(e <= 30 for e in errs)}/{len(rows)} | "
                     f"{statistics.median(errs):.0f} pt | {statistics.mean(errs):.0f} pt | {none} | "
                     f"{statistics.median(r[m]['s'] for r in rows):.2f} s |")
    lines += ["", "| Screen | " + " | ".join(methods) + " |", "|---|" + "---|" * len(methods)]
    for name in dict.fromkeys(r["screen"] for r in rows):
        rs = [r for r in rows if r["screen"] == name]
        lines.append(f"| {name} | " + " | ".join(f"{sum(r[m]['err'] == 0 for r in rs)}/{len(rs)}" for m in methods) + " |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--methods", default="tag,bbox,point2d,bbox_clean")
    ap.add_argument("--pipeline", action="store_true", help="also snap to OCR text and zoom, as production does")
    ap.add_argument("--zoom-format", default="tag", choices=["tag", "bbox"], help="how the zoom asks: [POINT] tag or a JSON box")
    a = ap.parse_args()
    global ZOOM_FORMAT
    ZOOM_FORMAT = a.zoom_format
    methods = a.methods.split(",")
    rows = asyncio.run(run(methods, a.pipeline))
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    (RESULTS / f"grounding_formats_{'zoom' + a.zoom_format + '_' if a.pipeline else ''}{stamp}.json").write_text(json.dumps(rows, indent=1))
    md = report(rows, methods) + (pipeline_report(rows, methods) if a.pipeline else "")
    (RESULTS / f"grounding_formats_{'zoom' + a.zoom_format + '_' if a.pipeline else ''}{stamp}.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
