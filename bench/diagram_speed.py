"""How fast and how good the 2D diagrams are, on the real talk model (compare: 3D median 122 s).

Asks explain-style questions on a neutral screen with the real system prompt and streams the
reply the way turn.py does. For every reply: when the first sentence is ready, when the [DIAGRAM]
tag is complete, how long the tag is, whether it parses, its boxes and arrows, the layout time,
and how many [FOCUS] tags name a real box. Two control questions should get no diagram.

Saves the laid-out diagrams as JSON (the diagram.show message) for bench/render_diagrams.swift.

Usage:
  uv run --project brain python bench/diagram_speed.py [--out bench/results/diagrams/<run>]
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

from clack_brain.diagram.manager import DiagramManager  # noqa: E402
from clack_brain.llm.engine import Fragment, GenParams, ImagePart, TextPart  # noqa: E402
from clack_brain.llm.factory import make_engine  # noqa: E402
from clack_brain.llm.profiles import load_models_config  # noqa: E402
from clack_brain.parse.tags import Tag, TagParser, Text  # noqa: E402
from clack_brain.prompt import builder  # noqa: E402
from clack_brain.tts.chunker import SentenceChunker  # noqa: E402
from clack_brain.vision.images import make_model_image  # noqa: E402
from diagram_pointing_eval import Screen  # noqa: E402

QUESTIONS = [
    "how does a heat pump actually heat a house?",
    "how does a web page load when I type in an address?",
    "can you explain photosynthesis?",
    "how does a bill become a law in the US?",
    "how does the TCP three way handshake work?",
    "what happens when I compile a program?",
    "explain the water cycle",
    "how does a vaccine train the immune system?",
]
CONTROLS = ["what's fifteen percent of eighty?", "what's the capital of Japan?"]
RESULTS = Path(__file__).parent / "results"


async def main(out: Path) -> None:
    cfg = load_models_config()
    spec = cfg.models[cfg.profiles["balanced"]["talk"]]
    eng = make_engine(spec)
    await eng.load()
    l1 = builder.build_l1(coord_format=spec.resolved_coord_format, image_size=None, profile_md="", volatile_md="", daily=[])
    conv = await eng.open_conversation([l1])
    s = Screen("notes", "Notes", "Notes")
    s.text((300, 120), "Shopping list", 22)
    for i, item in enumerate(["milk", "eggs", "coffee"]):
        s.text((300, 170 + i * 30), f"- {item}", 16)
    mimg = make_model_image(s.img, spec.max_image_side, spec.image_multiple)
    await eng.extend(conv, Fragment(open_parts=[ImagePart.from_pil(mimg)]))
    m_img = await eng.mark(conv, keep=True)
    params = GenParams.from_sampling(spec.sampling, max_tokens=800)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for q in QUESTIONS + CONTROLS:
        dm = DiagramManager()
        parser, chunker = TagParser(), SentenceChunker()
        final = [TextPart("\n" + builder.screen_line("Notes", "Notes", mimg.width, mimg.height)), TextPart(builder.user_said(q))]
        row = {"question": q, "control": q in CONTROLS, "t_first_sentence": None, "t_diagram": None, "focus": 0, "focus_ok": 0}
        pieces = 0
        tag_start = None
        t0 = time.monotonic()
        text = []
        async for piece in eng.generate(conv, Fragment(open_parts=[*final]), params):
            pieces += 1
            text.append(piece)
            if tag_start is None and "[DIAGRAM" in "".join(text).upper():
                tag_start = pieces  # the tag began in this piece (or the one before)
            for ev in parser.feed(piece):
                if isinstance(ev, Text):
                    if chunker.push(ev.text) and row["t_first_sentence"] is None:
                        row["t_first_sentence"] = time.monotonic() - t0
                elif isinstance(ev, Tag) and ev.name == "DIAGRAM" and row["t_diagram"] is None:
                    row["t_diagram"] = time.monotonic() - t0
                    row["tag_chars"] = len(ev.args)
                    row["tag_tokens"] = pieces - (tag_start or pieces) + 1
                    t1 = time.perf_counter()
                    d = dm.build(ev.args)
                    row["layout_ms"] = (time.perf_counter() - t1) * 1000
                    row["valid"] = d is not None
                    if d:
                        row.update(boxes=len(d.spec.nodes), arrows=len(d.spec.edges), shape=d.layout.shape, title=d.spec.title)
                        (out / f"{len(rows):02d}.json").write_text(dm.show_msg(d, "t", 0).model_dump_json())
                elif isinstance(ev, Tag) and ev.name == "FOCUS":
                    row["focus"] += 1
                    row["focus_ok"] += dm.find_box(ev.args) is not None
        row["t_total"] = time.monotonic() - t0
        if row["t_first_sentence"] is None:
            row["t_first_sentence"] = row["t_total"]
        row["reply"] = "".join(text)
        await eng.rollback(conv, m_img)
        rows.append(row)
        print(json.dumps({k: (round(v, 2) if isinstance(v, float) else v) for k, v in row.items() if k != "reply"}), flush=True)
    (out / "rows.json").write_text(json.dumps(rows, indent=1))
    asked = [r for r in rows if not r["control"]]
    drew = [r for r in asked if r.get("valid")]
    med = lambda xs: statistics.median(xs) if xs else 0  # noqa: E731
    md = [f"# Diagram speed ({datetime.now():%Y-%m-%d %H:%M}, {spec.key})", "",
          f"{len(drew)}/{len(asked)} explain questions drew a valid diagram; "
          f"{sum(1 for r in rows if r['control'] and r.get('t_diagram'))}/{len(CONTROLS)} controls drew one (should be 0).", "",
          "| | Median | Worst |", "|---|---|---|",
          f"| Diagram ready (from reply start) | {med([r['t_diagram'] for r in drew]):.1f} s | {max([r['t_diagram'] for r in drew], default=0):.1f} s |",
          f"| First sentence ready | {med([r['t_first_sentence'] for r in asked]):.1f} s | {max([r['t_first_sentence'] for r in asked]):.1f} s |",
          f"| Whole reply | {med([r['t_total'] for r in asked]):.1f} s | {max([r['t_total'] for r in asked]):.1f} s |",
          f"| Tag length | {med([r['tag_tokens'] for r in drew]):.0f} tokens | {max([r['tag_tokens'] for r in drew], default=0)} tokens |",
          f"| Layout | {med([r['layout_ms'] for r in drew]):.2f} ms | {max([r['layout_ms'] for r in drew], default=0):.2f} ms |",
          "", f"Boxes per diagram: median {med([r['boxes'] for r in drew]):.0f}; "
          f"[FOCUS] tags naming a real box: {sum(r['focus_ok'] for r in asked)}/{sum(r['focus'] for r in asked)}.",
          "", "3D models on the same model (bench/results/scenes/20261123-1949): median 122 s, 1 of 15 failed.", "",
          "| Question | Diagram at | Boxes | Shape | FOCUS ok |", "|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['question']} | {r['t_diagram']:.1f} s | {r.get('boxes', '-')} | {r.get('shape', '-')} | {r['focus_ok']}/{r['focus']} |"
                  if r.get("t_diagram") else f"| {r['question']} | none | - | - | {r['focus_ok']}/{r['focus']} |")
    (out / "summary.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=RESULTS / "diagrams" / f"{datetime.now():%Y%m%d-%H%M}")
    asyncio.run(main(ap.parse_args().out))
