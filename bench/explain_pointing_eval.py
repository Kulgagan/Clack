"""How much does the buddy point while it explains something on screen?

Asks the talk model the kinds of "explain this" questions people really ask (taken from the
conversation logs), on drawn screens whose parts are known, and counts what the cursor would do:

  points/reply     visual tags in the reply ([POINT], [ARROW], [CIRCLE], ...), after turn.py's cap
  no-point replies explanations of something on screen with no visual tag at all
  pointed share    share of spoken sentences that have a visual tag (turn.py's sentence matching)
  first point      sentence number of the first point (0 = the cursor moves with the first sentence)
  parts named      distinct known parts the points name
  drew diagram     replies that drew a new [DIAGRAM] instead of using the one on screen

Control questions check it does not point where it should not: a quick question about the screen
(at most one point), and how something works that is not on screen (a [DIAGRAM], no [POINT]).

With --ground every point that names a known part is grounded as production does and scored
(hit = on the part), so more points can be checked for not being worse points.

A/B against the committed prompt: run once with PYTHONPATH=<worktree of HEAD>/brain, once without.

Usage:
  uv run --project brain python bench/explain_pointing_eval.py [--samples 2] [--ground] [--tag name]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import statistics
from datetime import datetime
from pathlib import Path

from diagram_pointing_eval import BAND, H, RESULTS, S, SCREENS, W, Screen, error  # noqa: F401
from PIL import Image

from clack_brain.llm.engine import Fragment, GenParams, ImagePart, TextPart
from clack_brain.llm.factory import make_engine
from clack_brain.llm.profiles import load_models_config, sampling_for_role
from clack_brain.parse.tags import VISUAL_TAGS, Tag, Text, parse_all, parse_tag
from clack_brain.prompt import builder
try:
    from clack_brain.pointing import corner_answer
except ImportError:  # a checkout from before the guard (A/B against HEAD)
    def corner_answer(grounded, guess): return False
from clack_brain.tts.chunker import SentenceChunker
from clack_brain.turn import MAX_VISUAL_TAGS, sentence_for_tag
from clack_brain.vision import coords as C
from clack_brain.vision.ground import ground
from clack_brain.vision.images import crop_image, make_model_image


# ------------------------------------------------------------------ screens like the ones in the logs
def neural_net() -> Screen:
    """A 3Blue1Brown style network: a digit, an input column, two hidden layers, ten outputs, mostly unlabelled."""
    s = Screen("neural_net", "Google Chrome", "But what is a neural network? | Deep learning chapter 1 - YouTube")
    s.d.rectangle([0, 38 * S, W * S, H * S], fill=(12, 12, 14))
    # the handwritten 9 as a 28 x 28 grid of pixels
    gx, gy, cell = 70, 360, 6
    nine = {(r, c) for r in range(28) for c in range(28)
            if (6 <= r <= 13 and (8 <= c <= 10 or 18 <= c <= 20)) or (r in (5, 6, 13, 14) and 9 <= c <= 19)
            or (14 <= r <= 23 and 18 <= c <= 20)}
    for r in range(28):
        for c in range(28):
            v = 235 if (r, c) in nine else 28
            s.d.rectangle([(gx + c * cell) * S, (gy + r * cell) * S, (gx + c * cell + cell - 1) * S,
                           (gy + r * cell + cell - 1) * S], fill=(v, v, v))
    s.target("the image of the number nine", "box", (gx, gy, gx + 28 * cell, gy + 28 * cell))
    cols = {"input layer": (420, 16), "first hidden layer": (700, 16), "second hidden layer": (980, 16),
            "output layer": (1260, 10)}
    centers: dict[str, list[tuple[float, float]]] = {}
    for name, (x, n) in cols.items():
        gap = 680 / max(1, n)
        top = 160 if n == 16 else 230
        centers[name] = [(x, top + i * gap) for i in range(n)]
    names = list(cols)
    for a, b in zip(names, names[1:]):
        for p in centers[a]:
            for q in centers[b][::2]:
                s.line([p, q], (70, 110, 150), 0.6)
    for k, name in enumerate(names):
        for i, (x, y) in enumerate(centers[name]):
            v = 40 + (i * 53 + k * 31) % 200
            if name == "output layer":
                v = 245 if i == 9 else 50
            s.ellipse((x - 14, y - 14, x + 14, y + 14), outline=(230, 230, 230), fill=(v, v, v), width=2)
        xs, ys = [c[0] for c in centers[name]], [c[1] for c in centers[name]]
        s.target("the " + name, "box", (min(xs) - 16, min(ys) - 16, max(xs) + 16, max(ys) + 16))
    for i, (x, y) in enumerate(centers["output layer"]):
        s.text((x + 30, y - 12), str(i), 20, fill=(235, 235, 235))
    x9, y9 = centers["output layer"][9]
    s.target("the output neuron for 9", "dot", (x9, y9))
    s.target("784", "box", s.text((395, 870), "784", 22, fill=(250, 210, 60)))
    return s


def transformer() -> Screen:
    """The decoder block diagram from a Google image result: labelled boxes, bottom to top."""
    s = Screen("transformer", "Google Chrome", "LLM transformer model - Google Search")
    blocks = [("Output Probabilities", None, 90), ("Softmax", (220, 235, 250), 150), ("Linear", (225, 225, 250), 215),
              ("Add & Norm", (245, 245, 200), 320), ("Feed Forward", (200, 230, 250), 385),
              ("Add & Norm ", (245, 245, 200), 480), ("Masked Multi-Head Attention", (250, 220, 200), 545),
              ("Positional Encoding", None, 680), ("Input Embedding", (250, 210, 210), 760), ("Inputs", None, 860)]
    x1, x2 = 580, 930
    prev = None
    for name, fill, y in blocks:
        if fill is None:
            b = s.text((x1 + 70, y), name.strip(), 22)
        else:
            b = (x1, y, x2, y + 50)
            s.box(b, outline=(60, 60, 60), fill=fill, width=2, r=10)
            s.text((x1 + 24, y + 13), name.strip(), 20)
        s.target(name.strip(), "box", b)
        if prev is not None:
            s.arrow(((x1 + x2) / 2, b[1] - 2 if fill is None else y - 2), ((x1 + x2) / 2, prev + 4), (60, 60, 60), 2)
        prev = b[3]
    s.box((550, 300, 960, 625), outline=(120, 120, 120), fill=None, width=2, r=18)
    s.target("Nx", "box", s.text((985, 450), "Nx", 24))
    return s


ALL_SCREENS = [neural_net, transformer, *SCREENS]

# (key, words, stroke) asked on every screen. Phrasings are from real turns in the conversation logs.
EXPLAIN_QS = [
    ("how", "Can you explain how this works?", None),
    ("with_diagram", "I'm having kind of a hard time understanding this. Can you explain it to me with like maybe a diagram?", None),
    ("circled", "Hey Clack, can you explain to me what this is right here?", "circle"),
    ("walk", "Walk me through what's happening here.", None),
    ("describe", "Hey Clack, what's on my screen right now?", None),
]
# (key, words, screens, expectation)
CONTROL_QS = [
    ("quick", "What app am I in right now?", ["heat_pump", "flowchart"], "at most 1 point"),
    ("offscreen", "How does a refrigerator work?", ["code", "growth_chart"], "a diagram, no point"),
]


# ------------------------------------------------------------------ helpers
def region(s: Screen) -> tuple[float, float, float, float]:
    """The box around every known part, as a user circling "this" would draw it."""
    xs, ys = [], []
    for t in s.targets:
        g = t["geom"]
        if t["kind"] in ("box", "ellipse"):
            xs += [g[0], g[2]]
            ys += [g[1], g[3]]
        elif t["kind"] == "dot":
            xs.append(g[0])
            ys.append(g[1])
        else:
            xs += [p[0] for p in g]
            ys += [p[1] for p in g]
    return (max(0, min(xs) - 20), max(40, min(ys) - 20), min(W, max(xs) + 20), min(H, max(ys) + 20))


def stroke_parts(full: Image.Image, g: C.TurnGeometry, box_d) -> list:
    """turn._stroke_parts for a circle drawn around box_d (display points): text, and the close-up when it adds detail."""
    x1f, y1f = C.display_to_full(box_d[0], box_d[1], g.full, g.display)
    x2f, y2f = C.display_to_full(box_d[2], box_d[3], g.full, g.display)
    cx, cy, rx, ry = (x1f + x2f) / 2, (y1f + y2f) / 2, (x2f - x1f) / 2, (y2f - y1f) / 2
    outline = [(cx + rx * math.cos(a / 24 * math.tau), cy + ry * math.sin(a / 24 * math.tau)) for a in range(25)]
    try:
        from clack_brain.vision.images import circle_crop
        crop = circle_crop(full, (x1f, y1f, x2f, y2f), g.image.w, outline_f=outline)
    except ImportError:  # a checkout from before 2026-11-25's circle change (A/B against HEAD)
        crop, _ = crop_image(full, (x1f, y1f, x2f, y2f), outline_f=outline)
    a = C.display_point_to_model(box_d[0], box_d[1], g)
    b = C.display_point_to_model(box_d[2], box_d[3], g)
    if crop is None:
        return [TextPart(builder.stroke_text("circle", (a[0], a[1], b[0], b[1]), None, g.coord_format, with_crop=False))]
    return [TextPart(builder.stroke_text("circle", (a[0], a[1], b[0], b[1]), None, g.coord_format)),
            ImagePart.from_pil(crop)]


def replay(text: str) -> dict:
    """What turn._generate would do with the reply: sentences, which sentence each visual tag goes with,
    the cap and the same-part dedupe. Returns counts plus the shown visual tags (parsed)."""
    chunker = SentenceChunker()
    last = None
    pointed: set[int] = set()
    by_sentence: dict[int, int] = {}
    shown = []
    last_pointed = None
    n_visual = 0
    diagram = False
    n_sent = 0
    for ev in parse_all(text):
        if isinstance(ev, Text):
            for c in chunker.push(ev.text):
                if c.text.strip():
                    n_sent += 1
                last = (c.idx, c.text)
        elif isinstance(ev, Tag):
            p = parse_tag(ev)
            if p is None:
                continue
            if p.name in ("DIAGRAM", "MAP"):
                diagram = True
            if p.name not in VISUAL_TAGS:
                continue
            idx = sentence_for_tag(chunker.pending_idx, last, chunker.buf, p.name, p.label, pointed)
            if p.name == "POINT":
                key = p.label.strip().lower()
                if key and last_pointed is not None and last_pointed[1] == key and idx - last_pointed[0] <= 1:
                    continue
                last_pointed = (idx, key)
            n_visual += 1
            if n_visual > MAX_VISUAL_TAGS:
                continue
            if p.name == "POINT":
                pointed.add(idx)
            by_sentence[idx] = by_sentence.get(idx, 0) + 1
            shown.append(p)
    for c in chunker.flush():
        if c.text.strip():
            n_sent += 1
    last_idx = max(0, chunker.next_idx - 1)
    sentences_with = {min(i, last_idx) for i in by_sentence}
    return {"sentences": n_sent, "visual": len(shown), "written": n_visual, "diagram": diagram,
            "pointed_sentences": len(sentences_with), "first_point": min(sentences_with) if sentences_with else None,
            "shown": shown}


def match_target(label: str, s: Screen):
    from rapidfuzz import fuzz

    if not label:
        return None
    score, tgt = max(((fuzz.WRatio(label.lower(), t["label"].lower().removeprefix("the ")), t) for t in s.targets),
                     key=lambda x: x[0])
    return tgt if score >= 70 else None


# ------------------------------------------------------------------ run
async def run(samples: int, do_ground: bool, only: set[str] | None = None) -> list[dict]:
    import mlx.core as mx

    cfg = load_models_config()
    spec = cfg.models[cfg.profiles["balanced"]["talk"]]
    eng = make_engine(spec)
    await eng.load()
    l1 = builder.build_l1(coord_format=spec.resolved_coord_format, image_size=None, profile_md="", volatile_md="", daily=[])
    conv = await eng.open_conversation([l1])
    base = await eng.mark(conv)
    params = GenParams.from_sampling(sampling_for_role(spec, "talk"), max_tokens=800)
    rows = []
    for make in ALL_SCREENS:
        s = make()
        full = s.img
        mimg = make_model_image(full, spec.max_image_side, spec.image_multiple)
        g = C.TurnGeometry(C.Size(mimg.width, mimg.height), C.Size(full.width, full.height), C.Size(W, H),
                           spec.resolved_coord_format)
        await eng.rollback(conv, base)
        await eng.extend(conv, Fragment(open_parts=[ImagePart.from_pil(mimg)]))
        m_img = await eng.mark(conv, keep=True)
        qs = [(k, q, st, "explain") for k, q, st in EXPLAIN_QS]
        qs += [(k, q, None, exp) for k, q, names, exp in CONTROL_QS if s.name in names]
        qs = [x for x in qs if only is None or x[0] in only]
        for key, q, stroke, expect in qs:
            for k in range(samples):
                mx.random.seed(1000 + k)
                await eng.rollback(conv, m_img)
                if stroke:
                    await eng.extend(conv, Fragment(open_parts=stroke_parts(full, g, region(s))))
                final = [TextPart("\n" + builder.screen_line(s.app, s.window, mimg.width, mimg.height)),
                         TextPart(builder.user_said(q))]
                out = []
                async for piece in eng.generate(conv, Fragment(open_parts=final), params):
                    out.append(piece)
                text = "".join(out)
                r = replay(text)
                named = set()
                hits = []
                for p in r.pop("shown"):
                    tgt = match_target(p.label, s)
                    if tgt is None:
                        continue
                    named.add(tgt["label"])
                    if do_ground and p.name == "POINT" and p.ax_ref is None:
                        gp = await ground(eng, conv, m_img, p.label, "point")
                        guess = C.model_point_to_display(*p.numbers[:2], g)
                        pt = C.model_point_to_display(*gp, g) if gp else guess
                        if corner_answer(pt, guess):  # as pointing.py: a corner answer keeps the guess
                            pt = guess
                        hits.append(error(pt, tgt) == 0)
                row = {"screen": s.name, "q": key, "expect": expect, "sample": k, **r, "named": len(named),
                       "hits": hits, "text": text}
                rows.append(row)
                print(json.dumps({k2: v for k2, v in row.items() if k2 != "text"}), flush=True)
    return rows


# ------------------------------------------------------------------ replay through the real reply loop
def loop_points(text: str, words: list, stroke_box) -> dict:
    """Stream a saved reply through TurnOrchestrator._generate (fake model, no speech, the model's own tags
    placed at their numbers without grounding) with the screen's OCR lines, as production would get them.
    Returns what the buddy would do: points per sentence, including auto-points."""
    from clack_brain import protocol as P
    from clack_brain.turn import Turn, TurnOrchestrator

    class Engine:
        async def generate(self, conv, frag, params):
            for i in range(0, len(text), 4):
                yield text[i:i + 4]

    class MM:
        tts = player = None
        def spec(self, role): return type("Spec", (), {"key": "fake"})()
        def sampling(self, role): return {}

    class Settings:
        def get(self, k, d=None): return {"voice.tts_enabled": False}.get(k, d)

    class DiagramsStub:
        def build(self, text, detailed=False): return type("D", (), {"id": "dg", "spec": type("S", (), {"nodes": []})()})()
        def show_msg(self, d, turn_id, idx): return P.OverlayClear(turn_id=turn_id)
        def focus_msg(self, text, turn_id, idx): return None
        def open_line(self): return ""

    class B:
        models = MM()
        settings = Settings()
        diagrams = DiagramsStub()
        cards: dict = {}
        scenes = type("Scenes", (), {"start": lambda self, text, t: None, "focus_msg": lambda self, text: None})()
        sent: list = []
        async def send(self, m): self.sent.append(m)

    begin = P.TurnBegin.model_validate(json.loads((Path(__file__).parents[1] / "protocol/fixtures/turn.begin.json").read_text()))

    async def go():
        b = B()
        b.sent = []
        o = TurnOrchestrator(b)
        o.conv_engine, o.conv = Engine(), type("Conv", (), {"last_stats": None})()
        async def finish(*a): pass
        o._finish = finish
        async def overlays(t, p, idx, log_i=-1):
            return [P.OverlayPoint(turn_id=t.id, idx=idx, display_id=t.display_id, x=0, y=0, label=p.label or "", snapped=False)]
        o.pointing.overlays = overlays

        class Speech:  # speech that has not started any sentence yet (generation runs ahead of it)
            def __init__(self, done): self.done = done
            def say(self, idx, text): pass
            def end(self): self.done.set()

        o._speech = lambda t, done: Speech(done)
        t = Turn(id="t", mode="talk", begin=begin)
        t.geom = C.TurnGeometry(C.Size(1024, 672), C.Size(W * S, H * S), C.Size(W, H), "norm1000")
        o.turn = t
        await o.on_screen_text(P.TurnScreenText(turn_id=t.id, items=words))
        if stroke_box:
            t.strokes.append(P.TurnStroke.model_validate({"turn_id": t.id, "kind": "circle", "bbox": list(stroke_box),
                                                          "points": [list(stroke_box[:2]), list(stroke_box[2:])]}))
        await asyncio.wait_for(o._generate(t, []), 10)
        await asyncio.sleep(0)
        return b.sent, t

    sent, t = asyncio.run(go())
    n_sent = sum(1 for m in sent if type(m).__name__ == "AssistantSentence" and m.text.strip())
    idxs = sorted({m.idx for m in sent if type(m).__name__ in ("OverlayPoint", "OverlayDraw")})
    autos = [m for m in sent if type(m).__name__ == "OverlayPoint" and m.snapped]
    return {"sentences": n_sent, "visual": len([m for m in sent if type(m).__name__ in ("OverlayPoint", "OverlayDraw")]),
            "pointed_sentences": len(idxs), "first_point": idxs[0] if idxs else None, "auto": autos,
            "diagram": t.diagram_id is not None}


def rescore(path: Path) -> None:
    """Replay saved replies through the real reply loop with OCR'd screen text, with and without auto-points,
    and check every auto-point against the part it names."""
    from diagram_pointing_eval import ocr_elements
    from rapidfuzz import fuzz

    from clack_brain import protocol as P

    rows = json.loads(path.read_text())
    screens = {make().name: make() for make in ALL_SCREENS}
    words = {}
    for name, s in screens.items():
        words[name] = [P.ScreenTextItem(text=e.title, frame=list(e.frame)) for e in ocr_elements(s.img)]
    out = []
    good = bad = 0
    for r in rows:
        s = screens[r["screen"]]
        box = region(s) if r["q"] == "circled" else None
        with_auto = loop_points(r["text"], words[r["screen"]], box)
        without = loop_points(r["text"], [], box)
        for a in with_auto.pop("auto"):
            score, tgt = max(((fuzz.WRatio(a.label.lower(), t["label"].lower().removeprefix("the ")), t) for t in s.targets),
                             key=lambda x: x[0])
            ok = score >= 70 and error((a.x, a.y), tgt) <= 30
            good, bad = good + ok, bad + (not ok)
            print(f"  auto {'ok ' if ok else 'BAD'} {r['screen']}/{r['q']}: {a.label!r} -> {tgt['label']!r} ({score:.0f})")
        without.pop("auto")
        out.append({**{k: r[k] for k in ("screen", "q", "expect", "sample", "named", "hits")}, **with_auto,
                    "before": without})
    md = report([{**r, **r["before"]} for r in out], "replay, no auto-points")
    md += "\n" + report(out, "replay, with auto-points")
    md += f"\nAuto-points on the part they name: {good}/{good + bad}\n"
    dest = path.with_name(path.stem + "_replay.md")
    dest.write_text(md)
    print(md)


def pct(n: int, d: int) -> str:
    return f"{100 * n / d:.0f}%" if d else "-"


def report(rows: list[dict], tag: str) -> str:
    ex = [r for r in rows if r["expect"] == "explain"]
    lines = [f"# Explain pointing eval{(' (' + tag + ')') if tag else ''} ({datetime.now():%Y-%m-%d %H:%M})", "",
             f"{len(ex)} explanations of something on screen ({len({r['screen'] for r in ex})} screens x "
             f"{len({r['q'] for r in ex})} questions x {max(r['sample'] for r in rows) + 1} samples), cap {MAX_VISUAL_TAGS}.", ""]

    def block(rs: list[dict]) -> list[str]:
        n = len(rs)
        fp = [r["first_point"] for r in rs if r["first_point"] is not None]
        share = [r["pointed_sentences"] / r["sentences"] for r in rs if r["sentences"]]
        hits = [h for r in rs for h in r["hits"]]
        return [f"{statistics.mean(r['visual'] for r in rs):.1f}", pct(sum(r["visual"] == 0 for r in rs), n),
                f"{100 * statistics.mean(share):.0f}%" if share else "-",
                f"{statistics.median(fp):.0f}" if fp else "-",
                f"{statistics.mean(r['named'] for r in rs):.1f}", pct(sum(r["diagram"] for r in rs), n),
                f"{statistics.mean(r['sentences'] for r in rs):.1f}", pct(sum(hits), len(hits)) if hits else "-"]

    head = "| Group | Points/reply | No-point replies | Pointed sentences | First point (median) | Parts named | Drew diagram | Sentences | Grounded hits |"
    lines += [head, "|---" * 9 + "|"]
    lines.append("| all explanations | " + " | ".join(block(ex)) + " |")
    for key, _, _ in EXPLAIN_QS:
        rs = [r for r in ex if r["q"] == key]
        if rs:
            lines.append(f"| q: {key} | " + " | ".join(block(rs)) + " |")
    for name in dict.fromkeys(r["screen"] for r in ex):
        rs = [r for r in ex if r["screen"] == name]
        lines.append(f"| screen: {name} | " + " | ".join(block(rs)) + " |")
    lines += ["", "## Controls", "", "| Question | Screen | Expect | Visual tags | Drew diagram | Sentences |", "|---|---|---|---|---|---|"]
    for r in rows:
        if r["expect"] != "explain":
            lines.append(f"| {r['q']} | {r['screen']} | {r['expect']} | {r['visual']} | {r['diagram']} | {r['sentences']} |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", type=int, default=2)
    ap.add_argument("--ground", action="store_true", help="ground and score every point that names a known part")
    ap.add_argument("--tag", default="", help="name for this run in the result file names")
    ap.add_argument("--save-images", type=Path, default=None)
    ap.add_argument("--questions", default="", help="comma-separated question keys to run (default: all)")
    ap.add_argument("--rescore", type=Path, default=None,
                    help="replay a saved run's replies through the real reply loop with OCR (auto-points), no model")
    a = ap.parse_args()
    if a.save_images:
        a.save_images.mkdir(parents=True, exist_ok=True)
        for make in ALL_SCREENS:
            s = make()
            s.img.resize((W, H)).save(a.save_images / f"{s.name}.png")
        return
    if a.rescore:
        rescore(a.rescore)
        return
    only = set(a.questions.split(",")) if a.questions else None
    rows = asyncio.run(run(a.samples, a.ground, only))
    RESULTS.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    name = f"explain_pointing{'_' + a.tag if a.tag else ''}_{stamp}"
    (RESULTS / f"{name}.json").write_text(json.dumps(rows, indent=1, default=str))
    md = report(rows, a.tag)
    (RESULTS / f"{name}.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
