"""Pointing accuracy on diagrams, charts and other content without Accessibility elements.

Draws Retina-sized test screens (a labelled cycle diagram, a line chart, a cell diagram with
leader lines, a dense flowchart, a code editor) whose part locations are known exactly, asks
the talk model to point at each part and scores every refinement stage:

  ground      the production grounding pass (re-ask on a fork after the 1024 px screenshot)
  zoom<N>     ground, then re-ask on an N x N full-resolution crop around that point
  zoom<N>+<M> ground, then an N crop, then an M crop (coarse to fine)

A hit is a point inside the part (lines and dots get a 14 pt band). Error is the distance in
display points from the part (0 when inside). Snapping is not used: these screens have no AX.

Usage:
  uv run --project brain python bench/diagram_pointing_eval.py                 # all stages
  uv run --project brain python bench/diagram_pointing_eval.py --stages ground,zoom512
  uv run --project brain python bench/diagram_pointing_eval.py --save-images out_dir
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import statistics
import time
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from clack_brain.llm.engine import ChatMessage, Fragment, GenParams, ImagePart, TextPart
from clack_brain.llm.factory import make_engine
from clack_brain.llm.profiles import load_models_config
from clack_brain.parse.tags import Tag, parse_all, parse_tag
from clack_brain.prompt import builder
from clack_brain.vision import coords as C
from clack_brain.vision.ground import ground
from clack_brain.vision.images import centered_crop, make_model_image

W, H, S = 1512, 982, 2  # display points and Retina scale
BAND = 14.0  # pt: how close counts as "on" a line or a dot
RESULTS = Path(__file__).parent / "results"


# ------------------------------------------------------------------ drawing helpers
def font(size: float, mono: bool = False):
    paths = (["/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/Monaco.ttf"] if mono else
             ["/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Helvetica.ttc"])
    for p in paths:
        try:
            return ImageFont.truetype(p, int(size * S))
        except OSError:
            pass
    return ImageFont.load_default()


class Screen:
    """A drawn screen in display points plus its targets: (label, kind, geometry)."""

    def __init__(self, name: str, app: str, window: str):
        self.name, self.app, self.window = name, app, window
        self.img = Image.new("RGB", (W * S, H * S), "white")
        self.d = ImageDraw.Draw(self.img)
        self.targets: list[dict] = []
        self.d.rectangle([0, 0, W * S, 38 * S], fill=(236, 236, 236))
        self.text((W / 2 - 60, 10), window, 15)

    def text(self, xy, s, size, fill="black", mono=False):
        f = font(size, mono)
        self.d.text((xy[0] * S, xy[1] * S), s, fill=fill, font=f)
        x1, y1, x2, y2 = self.d.textbbox((xy[0] * S, xy[1] * S), s, font=f)
        return (x1 / S, y1 / S, x2 / S, y2 / S)

    def box(self, b, outline=(40, 90, 170), fill=(232, 240, 252), width=3, r=12):
        self.d.rounded_rectangle([b[0] * S, b[1] * S, b[2] * S, b[3] * S], r * S, outline=outline, width=width * S, fill=fill)

    def line(self, pts, fill=(200, 60, 40), width=4):
        self.d.line([(x * S, y * S) for x, y in pts], fill=fill, width=int(width * S))

    def arrow(self, a, b, fill=(200, 60, 40), width=4):
        self.line([a, b], fill, width)
        ang = math.atan2(b[1] - a[1], b[0] - a[0])
        for da in (2.6, -2.6):
            self.line([b, (b[0] + 16 * math.cos(ang + da), b[1] + 16 * math.sin(ang + da))], fill, width)

    def ellipse(self, b, outline="black", fill=None, width=3):
        self.d.ellipse([b[0] * S, b[1] * S, b[2] * S, b[3] * S], outline=outline, fill=fill, width=int(width * S))

    def target(self, label: str, kind: str, geom):
        self.targets.append({"label": label, "kind": kind, "geom": geom})


def heat_pump() -> Screen:
    s = Screen("heat_pump", "Preview", "Heat pump.pdf")
    s.text((480, 70), "How a heat pump heats your home", 30)
    boxes = {"Compressor": (620, 200, 900, 320), "Condenser (indoor coil)": (1060, 420, 1340, 540),
             "Expansion valve": (620, 680, 900, 800), "Evaporator (outdoor coil)": (180, 420, 460, 540)}
    for name, b in boxes.items():
        s.box(b)
        s.text((b[0] + 20, b[1] + 45), name, 20)
        s.target(name, "box", b)
    for a, b, lab in [((380, 420), (640, 320), "low-pressure gas"), ((880, 320), (1140, 420), "hot high-pressure gas"),
                      ((1140, 540), (880, 700), "warm liquid"), ((640, 700), (380, 540), "cold liquid")]:
        s.arrow(a, b)
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        s.text((mx + 12, my - 10), lab, 16, fill=(120, 30, 20))
        s.target(f"the {lab} arrow", "line", [a, b])
    s.target("Outside air", "box", s.text((90, 600), "Outside air", 18, fill=(60, 60, 60)))
    s.target("Inside your home", "box", s.text((1300, 600), "Inside your home", 18, fill=(60, 60, 60)))
    return s


def growth_chart() -> Screen:
    s = Screen("growth_chart", "Preview", "Growth.pdf")
    s.target("the chart title", "box", s.text((470, 70), "Linear vs exponential growth", 30))
    ox, oy, w, h = 260, 820, 1000, 640
    s.line([(ox, oy), (ox + w, oy)], "black", 3)
    s.line([(ox, oy), (ox, oy - h)], "black", 3)
    s.target("the x-axis label", "box", s.text((ox + w / 2 - 40, oy + 20), "Time (years)", 18))
    s.target("the y-axis label", "box", s.text((ox - 120, oy - h / 2), "Amount", 18))
    lin = [(ox + i * 10, oy - i * 3.2) for i in range(101)]
    ex = [(ox + i * 10, oy - 6 * (1.047 ** i)) for i in range(101)]
    s.line(lin, (40, 90, 200), 5)
    s.line(ex, (220, 60, 40), 5)
    s.text((ox + w - 150, oy - 330), "linear", 20, fill=(40, 90, 200))
    s.text((ox + w - 260, oy - h + 10), "exponential", 20, fill=(220, 60, 40))
    s.target("the linear line", "line", lin)
    s.target("the exponential curve", "line", ex)
    # where the curves cross (exponential overtakes linear)
    i = next(i for i in range(5, 101) if 6 * (1.047 ** i) > i * 3.2)
    cx, cy = ox + i * 10, oy - i * 3.2
    s.ellipse((cx - 8, cy - 8, cx + 8, cy + 8), fill="black")
    s.text((cx + 15, cy + 10), "crossover", 18)
    s.target("the crossover point", "dot", (cx, cy))
    s.target("the steepest part of the exponential curve", "line", ex[92:])
    return s


def cell() -> Screen:
    s = Screen("cell", "Preview", "Animal cell.png")
    s.text((560, 60), "Parts of an animal cell", 30)
    s.ellipse((330, 170, 1180, 900), outline=(80, 130, 80), fill=(236, 246, 232), width=6)
    s.ellipse((640, 420, 860, 620), outline=(110, 60, 140), fill=(226, 210, 236), width=4)  # nucleus
    s.ellipse((715, 490, 775, 545), outline=(110, 60, 140), fill=(170, 130, 200), width=3)  # nucleolus
    s.ellipse((450, 640, 590, 710), outline=(200, 110, 40), fill=(250, 220, 190), width=4)  # mitochondrion
    s.ellipse((920, 300, 1040, 360), outline=(200, 110, 40), fill=(250, 220, 190), width=4)  # second mitochondrion
    for x, y in [(520, 360), (545, 380), (500, 395), (980, 640), (1005, 660)]:
        s.ellipse((x - 5, y - 5, x + 5, y + 5), fill=(60, 60, 60), outline=(60, 60, 60), width=1)  # ribosomes
    s.box((880, 720, 1060, 790), outline=(40, 120, 160), fill=(214, 236, 246), width=3, r=30)  # vacuole
    for lab, tip, at in [("Cell membrane", (360, 460), (60, 460)), ("Nucleus", (660, 480), (60, 300)),
                         ("Nucleolus", (745, 515), (1250, 230)), ("Mitochondrion", (520, 675), (60, 760)),
                         ("Ribosomes", (520, 380), (60, 170)), ("Vacuole", (1000, 760), (1250, 840))]:
        tb = s.text(at, lab, 18)
        start = (tb[2] + 6, (tb[1] + tb[3]) / 2) if at[0] < tip[0] else (tb[0] - 6, (tb[1] + tb[3]) / 2)
        s.line([start, tip], (90, 90, 90), 2)
    s.target("the nucleus", "ellipse", (640, 420, 860, 620))
    s.target("the nucleolus", "ellipse", (715, 490, 775, 545))
    s.target("the mitochondrion at the bottom left", "ellipse", (450, 640, 590, 710))
    s.target("the vacuole", "box", (880, 720, 1060, 790))
    s.target("the ribosomes near the top left", "box", (490, 350, 555, 405))
    s.target("the cell membrane on the left edge", "dot", (336, 535))
    return s


def flowchart() -> Screen:
    s = Screen("flowchart", "Safari", "System design - Architecture")
    s.text((560, 60), "Request flow", 26)
    names = [["Browser", "CDN", "Load balancer"], ["API server", "Auth service", "Rate limiter"],
             ["Cache (Redis)", "Database (Postgres)", "Job queue"], ["Worker", "Email service", "Metrics"]]
    pos = {}
    for r, row in enumerate(names):
        for c, n in enumerate(row):
            x, y = 240 + c * 380, 130 + r * 200
            b = (x, y, x + 260, y + 80)
            s.box(b, width=2, r=8)
            s.text((x + 16, y + 28), n, 14)
            pos[n] = b
            s.target(n, "box", b)
    def mid(n, side):
        b = pos[n]
        return {"r": (b[2], (b[1] + b[3]) / 2), "l": (b[0], (b[1] + b[3]) / 2),
                "b": ((b[0] + b[2]) / 2, b[3]), "t": ((b[0] + b[2]) / 2, b[1])}[side]
    for a, sa, b, sb in [("Browser", "r", "CDN", "l"), ("CDN", "r", "Load balancer", "l"), ("Load balancer", "b", "Rate limiter", "t"),
                         ("Rate limiter", "l", "Auth service", "r"), ("Auth service", "l", "API server", "r"),
                         ("API server", "b", "Cache (Redis)", "t"), ("Cache (Redis)", "r", "Database (Postgres)", "l"),
                         ("API server", "r", "Job queue", "t"), ("Job queue", "b", "Metrics", "t"), ("Job queue", "l", "Worker", "t"),
                         ("Worker", "r", "Email service", "l")]:
        s.arrow(mid(a, sa), mid(b, sb), (70, 70, 70), 2)
    return s


def code() -> Screen:
    s = Screen("code", "Code", "tags.py - assisty")
    s.d.rectangle([0, 38 * S, 230 * S, H * S], fill=(244, 244, 246))
    for i, f in enumerate(["__init__.py", "tags.py", "turn.py", "server.py", "chunker.py"]):
        bb = s.text((24, 60 + i * 26), f, 13)
        if f == "tags.py":
            s.target("tags.py in the sidebar", "box", bb)
    lines = ["import re", "", "", "def strip_tags(text: str) -> str:", '    """Text with all tags removed."""', "    out = []",
             "    for ev in parse_all(text):", "        if isinstance(ev, Text):", "            out.append(ev.text)",
             '    joined = "".join(out)', '    return re.sub(r"[ \\t]{2,}", " ", joined).strip()', "", "",
             "def sanitize_for_speech(text: str) -> str:", '    t = URL_RE.sub("the link", text)', '    t = t.replace("--", ", ")',
             "    return t.strip()"]
    for i, ln in enumerate(lines):
        y = 60 + i * 24
        s.text((250, y), f"{i + 1:>3}", 13, fill=(150, 150, 150), mono=True)
        bb = s.text((300, y), ln, 13, mono=True) if ln else None
        if i == 6:
            s.target("the for loop", "box", bb)
        if i == 10:
            s.target("the return statement in strip_tags", "box", bb)
        if i == 13:
            s.target("the sanitize_for_speech function definition", "box", bb)
        if i == 14:
            s.target("the URL replacement line", "box", bb)
    return s


SCREENS = [heat_pump, growth_chart, cell, flowchart, code]


# ------------------------------------------------------------------ scoring
def seg_dist(p, a, b):
    ax, ay, bx, by = *a, *b
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy or 1)))
    return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))


def error(p, tgt) -> float:
    """Distance in points from the part (0 when on it)."""
    k, g = tgt["kind"], tgt["geom"]
    if k == "box":
        x1, y1, x2, y2 = g
        return math.hypot(max(x1 - p[0], 0, p[0] - x2), max(y1 - p[1], 0, p[1] - y2))
    if k == "ellipse":
        x1, y1, x2, y2 = g
        cx, cy, rx, ry = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) / 2, (y2 - y1) / 2
        r = math.hypot((p[0] - cx) / rx, (p[1] - cy) / ry)
        return 0.0 if r <= 1 else (r - 1) * min(rx, ry)
    if k == "dot":
        return max(0.0, math.hypot(p[0] - g[0], p[1] - g[1]) - BAND)
    if k == "line":
        return max(0.0, min(seg_dist(p, a, b) for a, b in zip(g, g[1:])) - BAND)
    raise ValueError(k)


# ------------------------------------------------------------------ stages
async def zoom(eng, full, g, xd, yd, label, side, accept_f, out_side: int | None = None,
               urgent: bool = True) -> tuple[float, float] | None:
    """Re-ask on a side x side full-resolution crop around (xd, yd), like pointing.Pointing.zoom_refine.
    out_side downsizes the crop first (fewer image tokens, faster)."""
    xf, yf = C.display_to_full(xd, yd, g.full, g.display)
    crop, tf = centered_crop(full, xf, yf, side)
    out_side = out_side or min(crop.width, 1024)
    if crop.width != out_side:
        crop_small = crop.resize((out_side, int(out_side * crop.height / crop.width)), Image.Resampling.LANCZOS)
        tf = C.CropTransform(tf.origin_f, tf.size_f, (crop_small.width, crop_small.height))
        crop = crop_small
    spec_txt = C.coord_spec(g.coord_format, crop.width, crop.height).replace("image 1", "this image")
    q = (f"This is a zoomed part of the screen. Point at '{label}'. Coordinates: {spec_txt} "
         "Reply only with [POINT:x,y:label].")
    out = await eng.complete([ChatMessage("user", [ImagePart.from_pil(crop), TextPart(q)])],
                             GenParams(temperature=0.0, top_p=1.0, top_k=0, max_tokens=30, timeout_s=15, urgent=urgent))
    for ev in parse_all(out):
        if isinstance(ev, Tag) and ev.name == "POINT":
            pt = parse_tag(ev)
            if pt and len(pt.numbers) == 2:
                nx, ny = C.crop_model_point_to_display(pt.numbers[0], pt.numbers[1], g.coord_format, tf, g.full, g.display)
                nxf, nyf = C.display_to_full(nx, ny, g.full, g.display)
                if math.hypot(nxf - xf, nyf - yf) <= accept_f:
                    return nx, ny
    return None


async def run(stages: list[str], save: Path | None) -> list[dict]:
    cfg = load_models_config()
    spec = cfg.models[cfg.profiles["balanced"]["talk"]]
    eng = make_engine(spec)
    await eng.load()
    l1 = builder.build_l1(coord_format=spec.resolved_coord_format, image_size=None, profile_md="", volatile_md="", daily=[])
    conv = await eng.open_conversation([l1])
    base = await eng.mark(conv)
    rows = []
    for make in SCREENS:
        s = make()
        if save:
            save.mkdir(parents=True, exist_ok=True)
            s.img.save(save / f"{s.name}.png")
        full = s.img
        mimg = make_model_image(full, spec.max_image_side, spec.image_multiple)
        g = C.TurnGeometry(C.Size(mimg.width, mimg.height), C.Size(full.width, full.height), C.Size(W, H),
                           spec.resolved_coord_format)
        await eng.rollback(conv, base)
        await eng.extend(conv, Fragment(open_parts=[ImagePart.from_pil(mimg)]))
        m_img = await eng.mark(conv, keep=True)
        await eng.extend(conv, Fragment(open_parts=[TextPart("\n" + builder.screen_line(s.app, s.window, mimg.width, mimg.height))]))
        for tgt in s.targets:
            row = {"screen": s.name, "label": tgt["label"], "kind": tgt["kind"]}
            t0 = time.monotonic()
            gp = await ground(eng, conv, m_img, tgt["label"], "point")
            row["t_ground"] = time.monotonic() - t0
            if gp is None:
                row["ground"] = None
                rows.append(row)
                print(json.dumps(row), flush=True)
                continue
            p0 = C.model_point_to_display(gp[0], gp[1], g)
            row["ground"] = p0
            row["err_ground"] = error(p0, tgt)
            for st in stages:
                if st == "ground":
                    continue
                p, t1 = p0, time.monotonic()
                for part in st.split("+"):
                    side, out = parse_zoom(part if part.startswith("zoom") else "zoom" + part)
                    try:
                        q = await zoom(eng, full, g, p[0], p[1], tgt["label"], side, accept_f=side * 0.45, out_side=out)
                    except (asyncio.TimeoutError, TimeoutError):
                        q = None  # too slow to be useful live: keep the point it had
                    if q is not None:
                        p = q
                row[st] = p
                row["err_" + st] = error(p, tgt)
                row["t_" + st] = time.monotonic() - t1
            rows.append(row)
            print(json.dumps({k: (round(v, 1) if isinstance(v, float) else v) for k, v in row.items()
                              if k.startswith(("err", "label", "screen", "t_"))}), flush=True)
    return rows


TOUR_QUESTIONS = ["walk me through this", "how does this work?"]

# Alternative grounding questions (--ground-q NAME), to compare with vision/ground.py's current one.
GROUND_QUESTIONS = {
    "middle": "\nPoint at the middle of '{label}'. Reply only with [POINT:x,y:{label}].",
    "itself": ("\nPoint at the middle of '{label}' itself. If its name is written apart from it with a line "
               "leading to it, point at the thing, not at its name. Reply only with [POINT:x,y:{label}]."),
}


async def run_tours(save: Path | None) -> list[dict]:
    """End to end: real explanations; every POINT the model writes is matched to the part it names.

    Stages per point: raw (the reply's own numbers), gate400 (production: grounded if within 400 pt
    of raw, else raw), ground (grounded whenever grounding answers), zoom640@384 (ground then zoom).
    """
    from rapidfuzz import fuzz

    cfg = load_models_config()
    spec = cfg.models[cfg.profiles["balanced"]["talk"]]
    eng = make_engine(spec)
    await eng.load()
    l1 = builder.build_l1(coord_format=spec.resolved_coord_format, image_size=None, profile_md="", volatile_md="", daily=[])
    conv = await eng.open_conversation([l1])
    base = await eng.mark(conv)
    params = GenParams.from_sampling(spec.sampling, max_tokens=800)
    rows = []
    for make in SCREENS:
        s = make()
        full = s.img
        mimg = make_model_image(full, spec.max_image_side, spec.image_multiple)
        g = C.TurnGeometry(C.Size(mimg.width, mimg.height), C.Size(full.width, full.height), C.Size(W, H),
                           spec.resolved_coord_format)
        await eng.rollback(conv, base)
        await eng.extend(conv, Fragment(open_parts=[ImagePart.from_pil(mimg)]))
        m_img = await eng.mark(conv, keep=True)
        for q in TOUR_QUESTIONS:
            final = [TextPart("\n" + builder.screen_line(s.app, s.window, mimg.width, mimg.height)),
                     TextPart(builder.user_said(q))]
            out = []
            async for piece in eng.generate(conv, Fragment(open_parts=final), params):
                out.append(piece)
            await eng.rollback(conv, m_img)
            for ev in parse_all("".join(out)):
                if not (isinstance(ev, Tag) and ev.name == "POINT"):
                    continue
                pt = parse_tag(ev)
                if pt is None or len(pt.numbers) != 2 or not pt.label:
                    continue
                score, tgt = max(((fuzz.WRatio(pt.label.lower(), t["label"].lower().removeprefix("the ")), t) for t in s.targets),
                                 key=lambda x: x[0])
                if score < 70:
                    continue  # names something we have no truth for
                raw = C.model_point_to_display(pt.numbers[0], pt.numbers[1], g)
                row = {"screen": s.name, "question": q, "label": pt.label, "target": tgt["label"], "kind": tgt["kind"],
                       "raw": raw, "err_raw": error(raw, tgt)}
                gp = await ground(eng, conv, m_img, pt.label, "point")
                gd = C.model_point_to_display(gp[0], gp[1], g) if gp else None
                row["ground"] = gd or raw
                row["err_ground"] = error(row["ground"], tgt)
                row["gap"] = math.dist(raw, gd) if gd else None
                row["gate400"] = gd if gd and math.dist(raw, gd) <= 400 else raw
                row["err_gate400"] = error(row["gate400"], tgt)
                try:
                    z = await zoom(eng, full, g, row["ground"][0], row["ground"][1], pt.label, 640, accept_f=640 * 0.45,
                                   out_side=384)
                except (asyncio.TimeoutError, TimeoutError):
                    z = None
                row["zoom640@384"] = z or row["ground"]
                row["err_zoom640@384"] = error(row["zoom640@384"], tgt)
                rows.append(row)
                print(json.dumps({k: (round(v, 1) if isinstance(v, float) else v) for k, v in row.items()
                                  if k.startswith(("err", "label", "screen", "gap", "target"))}), flush=True)
    return rows


WORDS_PER_S = 2.6  # Kokoro at speed 1.0, measured roughly from phase-1 runs
FIRST_AUDIO_S = 0.5  # synthesis of the first sentence before it plays


async def run_timing(zoom_on: bool) -> list[dict]:
    """When does each point of a real explanation become ready, against when its sentence is spoken?

    Grounding (and zoom) start as each tag is parsed and run alongside the reply's generation, as in
    turn.py. Speech is modelled: sentence k starts when it has been generated and sentence k-1 has
    finished; a sentence lasts its words / WORDS_PER_S. TTS synthesis load is not simulated.
    """
    from clack_brain.parse.tags import TagParser, Text
    from clack_brain.tts.chunker import SentenceChunker
    from clack_brain.turn import sentence_for_tag

    cfg = load_models_config()
    spec = cfg.models[cfg.profiles["balanced"]["talk"]]
    eng = make_engine(spec)
    await eng.load()
    l1 = builder.build_l1(coord_format=spec.resolved_coord_format, image_size=None, profile_md="", volatile_md="", daily=[])
    conv = await eng.open_conversation([l1])
    base = await eng.mark(conv)
    params = GenParams.from_sampling(spec.sampling, max_tokens=800)
    rows = []
    for make in SCREENS:
        s = make()
        full = s.img
        mimg = make_model_image(full, spec.max_image_side, spec.image_multiple)
        g = C.TurnGeometry(C.Size(mimg.width, mimg.height), C.Size(full.width, full.height), C.Size(W, H),
                           spec.resolved_coord_format)
        await eng.rollback(conv, base)
        await eng.extend(conv, Fragment(open_parts=[ImagePart.from_pil(mimg)]))
        m_img = await eng.mark(conv, keep=True)
        final = [TextPart("\n" + builder.screen_line(s.app, s.window, mimg.width, mimg.height)),
                 TextPart(builder.user_said(TOUR_QUESTIONS[0]))]
        parser, chunker = TagParser(), SentenceChunker()
        emitted: dict[int, tuple[float, int]] = {}  # idx -> (time generated, words)
        tasks, last, pointed = [], [None], set()
        t0 = time.monotonic()

        async def locate(label, idx, numbers):
            gp = await ground(eng, conv, m_img, label, "point")
            p = C.model_point_to_display(*(gp or numbers), g)
            if zoom_on:
                try:
                    p = await zoom(eng, full, g, p[0], p[1], label, 640, accept_f=288, out_side=384) or p
                except (asyncio.TimeoutError, TimeoutError):
                    pass
            return idx, label, time.monotonic() - t0

        def take(evs):
            for ev in evs:
                if isinstance(ev, Text):
                    for c in chunker.push(ev.text):
                        emitted[c.idx] = (time.monotonic() - t0, len(c.text.split()))
                        last[0] = (c.idx, c.text)
                elif isinstance(ev, Tag) and ev.name == "POINT":
                    pt = parse_tag(ev)
                    if pt and len(pt.numbers) == 2 and pt.label:
                        idx = sentence_for_tag(chunker.pending_idx, last[0], chunker.buf, "POINT", pt.label, pointed)
                        pointed.add(idx)
                        tasks.append(asyncio.create_task(locate(pt.label, idx, pt.numbers)))

        async for piece in eng.generate(conv, Fragment(open_parts=final), params):
            take(parser.feed(piece))
        take(parser.finish())
        for c in chunker.flush():
            emitted[c.idx] = (time.monotonic() - t0, len(c.text.split()))
        t_gen = time.monotonic() - t0
        done = await asyncio.gather(*tasks)
        await eng.rollback(conv, m_img)
        # modelled speech timeline
        start, end, clock = {}, {}, None
        for k in sorted(emitted):
            gen_t, words = emitted[k]
            begin = gen_t + FIRST_AUDIO_S if clock is None else max(gen_t, clock)
            start[k], end[k] = begin, begin + words / WORDS_PER_S
            clock = end[k]
        last_idx = max(emitted) if emitted else 0
        for idx, label, ready in done:
            k = min(idx, last_idx)
            row = {"screen": s.name, "label": label, "idx": k, "ready": ready, "starts": start.get(k), "ends": end.get(k),
                   "late": ready - start.get(k, 0), "t_gen": t_gen}
            rows.append(row)
            print(json.dumps({x: (round(v, 2) if isinstance(v, float) else v) for x, v in row.items()}), flush=True)
    return rows


async def run_race(ocr: bool = False) -> list[dict]:
    """Like run_timing, but speech is played on a real clock and zoom races each sentence's start, as in
    turn.py: the grounded point shows when the sentence starts if the zoom is not back yet, and the zoomed
    point follows if it lands while that sentence still plays. Points are matched to parts for accuracy.
    """
    from rapidfuzz import fuzz

    from clack_brain.parse.tags import TagParser, Text
    from clack_brain.tts.chunker import SentenceChunker
    from clack_brain.turn import sentence_for_tag

    cfg = load_models_config()
    spec = cfg.models[cfg.profiles["balanced"]["talk"]]
    eng = make_engine(spec)
    await eng.load()
    l1 = builder.build_l1(coord_format=spec.resolved_coord_format, image_size=None, profile_md="", volatile_md="", daily=[])
    conv = await eng.open_conversation([l1])
    base = await eng.mark(conv)
    params = GenParams.from_sampling(spec.sampling, max_tokens=800)
    rows = []
    for make in SCREENS:
        s = make()
        full = s.img
        mimg = make_model_image(full, spec.max_image_side, spec.image_multiple)
        g = C.TurnGeometry(C.Size(mimg.width, mimg.height), C.Size(full.width, full.height), C.Size(W, H),
                           spec.resolved_coord_format)
        await eng.rollback(conv, base)
        await eng.extend(conv, Fragment(open_parts=[ImagePart.from_pil(mimg)]))
        m_img = await eng.mark(conv, keep=True)
        final = [TextPart("\n" + builder.screen_line(s.app, s.window, mimg.width, mimg.height)),
                 TextPart(builder.user_said(TOUR_QUESTIONS[0]))]
        words = ocr_elements(full) if ocr else []
        t0 = time.monotonic()
        now = lambda: time.monotonic() - t0  # noqa: E731

        def snapped(p, label):
            from clack_brain.vision.snap import snap_point

            if not words:
                return p, False
            r = snap_point(tuple(p), label, words, (W, H))
            return (r.x, r.y), r.snapped
        events: dict[int, asyncio.Event] = {}
        start_t: dict[int, float] = {}
        spoken = [-1]
        q: asyncio.Queue = asyncio.Queue()

        def ev(k):
            e = events.setdefault(k, asyncio.Event())
            if k <= spoken[0]:
                e.set()
            return e

        async def speaker():
            first = True
            while (item := await q.get()) is not None:
                k, words = item
                if first:
                    await asyncio.sleep(FIRST_AUDIO_S)
                    first = False
                start_t[k], spoken[0] = now(), k
                for j, e in events.items():
                    if j <= k:
                        e.set()
                await asyncio.sleep(words / WORDS_PER_S)
            spoken[0] = 1 << 30
            for e in events.values():
                e.set()

        async def locate(label, idx, numbers):
            gp = await ground(eng, conv, m_img, label, "point")
            p, on_words = snapped(C.model_point_to_display(*(gp or numbers), g), label)
            if spoken[0] > idx or on_words:
                return idx, label, now(), p, None, None
            z = asyncio.create_task(zoom(eng, full, g, p[0], p[1], label, 640, accept_f=288, out_side=384))
            b = asyncio.create_task(ev(idx).wait())
            await asyncio.wait({z, b}, return_when=asyncio.FIRST_COMPLETED)
            b.cancel()
            if z.done():
                zr = z.result() if z.exception() is None else None
                return idx, label, now(), snapped(zr, label)[0] if zr else p, None, None
            shown = now()
            try:
                r = await z
            except Exception:  # noqa: BLE001
                r = None
            r = snapped(r, label)[0] if r is not None else None
            return idx, label, shown, p, (r if r is not None and spoken[0] == idx else None), now()

        parser, chunker = TagParser(), SentenceChunker()
        tasks, last, pointed = [], [None], set()
        sp = asyncio.create_task(speaker())

        def take(evs):
            for e in evs:
                if isinstance(e, Text):
                    for c in chunker.push(e.text):
                        q.put_nowait((c.idx, len(c.text.split())))
                        last[0] = (c.idx, c.text)
                elif isinstance(e, Tag) and e.name == "POINT":
                    pt = parse_tag(e)
                    if pt and len(pt.numbers) == 2 and pt.label:
                        idx = sentence_for_tag(chunker.pending_idx, last[0], chunker.buf, "POINT", pt.label, pointed)
                        pointed.add(idx)
                        tasks.append(asyncio.create_task(locate(pt.label, idx, pt.numbers)))

        async for piece in eng.generate(conv, Fragment(open_parts=final), params):
            take(parser.feed(piece))
        take(parser.finish())
        for c in chunker.flush():
            q.put_nowait((c.idx, len(c.text.split())))
        q.put_nowait(None)
        done = await asyncio.gather(*tasks)
        await sp
        await eng.rollback(conv, m_img)
        for idx, label, shown, p, refined, t_ref in done:
            score, tgt = max(((fuzz.WRatio(label.lower(), t["label"].lower().removeprefix("the ")), t) for t in s.targets),
                             key=lambda x: x[0])
            k = min(idx, max(start_t) if start_t else 0)
            row = {"screen": s.name, "label": label, "idx": k, "shown": shown, "starts": start_t.get(k),
                   "late": shown - start_t.get(k, shown), "refined": refined is not None,
                   "refine_after": (t_ref - start_t.get(k, t_ref)) if refined is not None else None,
                   "target": tgt["label"] if score >= 70 else None}
            if row["target"]:
                row["err_first"] = error(p, tgt)
                row["err_final"] = error(refined or p, tgt)
            rows.append(row)
            print(json.dumps({x: (round(v, 2) if isinstance(v, float) else v) for x, v in row.items()}), flush=True)
    return rows


def race_report(rows: list[dict]) -> str:
    on_time = sum(r["late"] <= 0.25 for r in rows)
    lates = [max(0.0, r["late"]) for r in rows]
    refined = [r for r in rows if r["refined"]]
    scored = [r for r in rows if r.get("target")]
    hit_first = sum(r["err_first"] == 0 for r in scored)
    hit_final = sum(r["err_final"] == 0 for r in scored)
    return (f"# Point timing with the zoom race ({datetime.now():%Y-%m-%d %H:%M})\n\n"
            f"{len(rows)} points from {len({r['screen'] for r in rows})} explanations; speech simulated at "
            f"{WORDS_PER_S} words/s. Shown on time = within 0.25 s of its sentence starting.\n\n"
            "| Shown on time | Median lateness | Worst | Corrected by a late zoom | Correction after sentence start (median) |"
            " On the part when shown | On the part after correction |\n|---|---|---|---|---|---|---|\n"
            f"| {on_time}/{len(rows)} | {statistics.median(lates):.1f} s | {max(lates):.1f} s | {len(refined)} | "
            f"{statistics.median([r['refine_after'] for r in refined]) if refined else 0:.1f} s | "
            f"{hit_first}/{len(scored)} | {hit_final}/{len(scored)} |\n")


def timing_report(rows: list[dict], zoom_on: bool) -> str:
    on_time = sum(r["late"] <= 0 for r in rows)
    during = sum(r["ready"] < r["ends"] for r in rows)
    lates = [max(0.0, r["late"]) for r in rows]
    return (f"# Point timing ({'ground + zoom' if zoom_on else 'ground only'}, {datetime.now():%Y-%m-%d %H:%M})\n\n"
            f"{len(rows)} points from {len({r['screen'] for r in rows})} explanations.\n\n"
            f"| Ready before its sentence starts | Ready while its sentence plays | Median lateness | Worst |\n|---|---|---|---|\n"
            f"| {on_time}/{len(rows)} | {during}/{len(rows)} | {statistics.median(lates):.1f} s | {max(lates):.1f} s |\n")


def ocr_elements(img: Image.Image) -> list:
    """On-screen text as snap Elements (display points), via the Vision helper bench/ocr_boxes.swift."""
    import subprocess
    import tempfile

    from clack_brain.vision.snap import Element

    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "s.png"
        img.save(path)
        out = subprocess.run(["swift", str(Path(__file__).parent / "ocr_boxes.swift"), str(path), "accurate"],
                             capture_output=True, text=True, check=True).stdout
    items = json.loads(out)["items"]
    return [Element(id=100000 + i, role="AXStaticText", frame=tuple(v / S for v in it["box"]), title=it["text"])
            for i, it in enumerate(items)]


def add_ocr_stages(rows: list[dict], stages: list[str]) -> list[str]:
    """For every stage, a '<stage>+ocr' stage: its point snapped to matching on-screen text."""
    from clack_brain.vision.snap import snap_point

    screens = {m().name: m() for m in SCREENS}
    els = {name: ocr_elements(s.img) for name, s in screens.items()}
    tg = {(s.name, t["label"]): t for s in screens.values() for t in s.targets}
    new = []
    for st in stages:
        new.append(st + "+ocr")
        for r in rows:
            p = r.get(st)
            if p is None:
                continue
            res = snap_point(tuple(p), r["label"], els[r["screen"]], (W, H))
            r[st + "+ocr"] = (res.x, res.y)
            r["err_" + st + "+ocr"] = error((res.x, res.y), tg[(r["screen"], r.get("target", r["label"]))])
            r["snap_" + st] = res.element.title if res.snapped else None
    return stages + new


def parse_zoom(st: str) -> tuple[int, int | None]:
    """'zoom512' -> (512, None); 'zoom640@384' -> (640, 384)."""
    side, _, out = st.removeprefix("zoom").partition("@")
    return int(side), int(out) if out else None


async def run_zoom_from_rows(rows: list[dict], stages: list[str]) -> None:
    """Score zoom stages starting from saved grounded points (grounding is greedy, so it repeats)."""
    cfg = load_models_config()
    spec = cfg.models[cfg.profiles["balanced"]["talk"]]
    eng = make_engine(spec)
    await eng.load()
    screens = {m().name: m() for m in SCREENS}
    tg = {(s.name, t["label"]): t for s in screens.values() for t in s.targets}
    for st in stages:
        side, out = parse_zoom(st)
        for r in rows:
            s = screens[r["screen"]]
            mimg = make_model_image(s.img, spec.max_image_side, spec.image_multiple)
            g = C.TurnGeometry(C.Size(mimg.width, mimg.height), C.Size(s.img.width, s.img.height), C.Size(W, H),
                               spec.resolved_coord_format)
            p = r.get("ground")
            if p is None:
                continue
            t1 = time.monotonic()
            try:
                q = await zoom(eng, s.img, g, p[0], p[1], r["label"], side, accept_f=side * 0.45, out_side=out)
            except (asyncio.TimeoutError, TimeoutError):
                q = None
            r[st] = q or p
            r["t_" + st] = time.monotonic() - t1
            r["err_" + st] = error(r[st], tg[(r["screen"], r.get("target", r["label"]))])
            print(json.dumps({"stage": st, "label": r["label"], "err": round(r["err_" + st], 1), "t": round(r["t_" + st], 2)}), flush=True)


def report(rows: list[dict], stages: list[str]) -> str:
    out = [f"# Diagram pointing eval ({datetime.now():%Y-%m-%d %H:%M})", "",
           f"{len(rows)} targets on {len({r['screen'] for r in rows})} screens. Hit = on the part "
           f"(lines and dots: within {BAND:.0f} pt). Error in display points (0 when on the part).", "",
           "| Stage | Hit rate | Median error | Mean error | Worst | Median extra time |", "|---|---|---|---|---|---|"]
    for st in stages:
        errs = [r.get("err_" + st) for r in rows]
        errs = [e if e is not None else 999.0 for e in errs]
        ts = [r.get("t_" + st) for r in rows if r.get("t_" + st) is not None]
        out.append(f"| {st} | {sum(e == 0 for e in errs) / len(errs):.0%} | {statistics.median(errs):.0f} pt | "
                   f"{statistics.mean(errs):.0f} pt | {max(errs):.0f} pt | {statistics.median(ts) if ts else 0:.2f} s |")
    out += ["", "| Screen | " + " | ".join(stages) + " |", "|---|" + "---|" * len(stages)]
    for scr in dict.fromkeys(r["screen"] for r in rows):
        rs = [r for r in rows if r["screen"] == scr]
        cells = [f"{sum(r.get('err_' + st, 999) == 0 for r in rs)}/{len(rs)}" for st in stages]
        out.append(f"| {scr} | " + " | ".join(cells) + " |")
    out += ["", "| Target | " + " | ".join(stages) + " |", "|---|" + "---|" * len(stages)]
    for r in rows:
        out.append(f"| {r['screen']}: {r['label']} | " + " | ".join(
            "miss" if r.get("err_" + st) is None else ("hit" if r["err_" + st] == 0 else f"{r['err_' + st]:.0f} pt")
            for st in stages) + " |")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stages", default="ground,zoom512")
    ap.add_argument("--save-images", type=Path, default=None)
    ap.add_argument("--ocr", action="store_true", help="also score every stage snapped to on-screen text")
    ap.add_argument("--tour", action="store_true", help="score the points of real explanations, end to end")
    ap.add_argument("--zoom-stages", default="", help="with --from-json: run these zoom stages from the saved points")
    ap.add_argument("--from-json", type=Path, default=None, help="rescore saved rows instead of running the model")
    ap.add_argument("--race", action="store_true", help="speech on a real clock, zoom racing each sentence (as turn.py)")
    ap.add_argument("--timing", action="store_true", help="when points are ready against modelled speech, ground vs ground + zoom")
    ap.add_argument("--ground-q", default="", help="use an alternative grounding question: " + ", ".join(GROUND_QUESTIONS))
    a = ap.parse_args()
    if a.ground_q:
        import clack_brain.vision.ground as G

        tpl = GROUND_QUESTIONS[a.ground_q]
        orig = G.question
        G.question = lambda label, kind: tpl.format(label=label) if kind == "point" else orig(label, kind)
    stages = a.stages.split(",")
    if a.race:
        rows = asyncio.run(run_race(ocr=a.ocr))
        md = race_report(rows)
        stamp = f"{datetime.now():%Y%m%d-%H%M}"
        tag = "race_ocr" if a.ocr else "race"
        (RESULTS / f"diagram_pointing_{tag}_{stamp}.md").write_text(md)
        (RESULTS / f"diagram_pointing_{tag}_{stamp}.json").write_text(json.dumps(rows, indent=1))
        print(md)
        return
    if a.timing:
        for zoom_on in (False, True):
            rows = asyncio.run(run_timing(zoom_on))
            md = timing_report(rows, zoom_on)
            stamp = f"{datetime.now():%Y%m%d-%H%M}"
            (RESULTS / f"diagram_pointing_timing_{'zoom' if zoom_on else 'ground'}_{stamp}.md").write_text(md)
            (RESULTS / f"diagram_pointing_timing_{'zoom' if zoom_on else 'ground'}_{stamp}.json").write_text(json.dumps(rows, indent=1))
            print(md)
        return
    if a.tour:
        stages = ["raw", "gate400", "ground", "zoom640@384"]
        rows = json.loads(a.from_json.read_text()) if a.from_json else asyncio.run(run_tours(a.save_images))
    else:
        rows = json.loads(a.from_json.read_text()) if a.from_json else asyncio.run(run(stages, a.save_images))
    if a.zoom_stages:
        extra = a.zoom_stages.split(",")
        asyncio.run(run_zoom_from_rows(rows, extra))
        stages = ["ground"] + extra
    if a.ocr:
        stages = add_ocr_stages(rows, stages)
    md = report(rows, stages)
    stamp = f"{datetime.now():%Y%m%d-%H%M}"
    RESULTS.mkdir(exist_ok=True)
    name = ("diagram_pointing_tour" if a.tour else "diagram_pointing") + (f"_q-{a.ground_q}" if a.ground_q else "")
    (RESULTS / f"{name}_{stamp}.md").write_text(md)
    (RESULTS / f"{name}_{stamp}.json").write_text(json.dumps(rows, indent=1))
    print(md)


if __name__ == "__main__":
    main()
