"""3D scene generation eval (BUILD.md 20.5).

Reports the valid-after-repair rate (target >= 90%), part counts and generation
time for 15 prompts. Scenes are saved to bench/results/scenes/<run>/ so they can
be opened in the 3D panel (or bench/scene_viewer.html) for a manual look.

Usage: uv run --project brain python bench/scene_eval.py [--model qwen3_5_9b] [--limit 15]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from datetime import datetime
from pathlib import Path

from sidekick_brain.llm.factory import make_engine
from sidekick_brain.llm.profiles import load_models_config, sampling_for_role
from sidekick_brain.scene3d.generate import generate_scene
from sidekick_brain.scene3d.validate import SceneInvalid

PROMPTS = [
    "a V8 engine with labeled pistons, crankshaft, camshafts, valves and cylinder heads",
    "a DNA double helix with the sugar-phosphate backbones and base pairs",
    "a caffeine molecule with its carbon, nitrogen, oxygen and hydrogen atoms and bonds",
    "a bicycle with frame, wheels, pedals, chain, saddle and handlebars",
    "a human eye with cornea, iris, pupil, lens, retina and optic nerve",
    "a CPU cooler with heat sink fins, heat pipes, fan and base plate",
    "a suspension bridge with towers, main cables, suspenders and deck",
    "the Eiffel Tower with its legs, platforms and spire",
    "a human heart with atria, ventricles, aorta and valves",
    "a jet engine with fan, compressor, combustion chamber, turbine and nozzle",
    "an acoustic guitar with body, neck, headstock, strings and sound hole",
    "a camera lens with lens elements, aperture blades, focus ring and mount",
    "a wind turbine with tower, nacelle, hub and three blades",
    "an animal cell with nucleus, mitochondria, ribosomes, membrane and Golgi apparatus",
    "a house frame with foundation, studs, joists, rafters and ridge beam",
]


async def main(model: str, limit: int) -> None:
    cfg = load_models_config()
    spec = cfg.models[model]
    eng = make_engine(spec)
    await eng.load()
    run = datetime.now().strftime("%Y%m%d-%H%M")
    out_dir = Path(__file__).parent / "results" / "scenes" / run
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for i, prompt in enumerate(PROMPTS[:limit]):
        t = time.monotonic()
        row = {"prompt": prompt}
        try:
            scene, info = await generate_scene(eng, prompt, sampling_for_role(spec, "scene3d"))
            row.update(valid=True, parts=len(scene["parts"]), repaired=info["repaired"], attempts=info["attempts"])
            (out_dir / f"{i:02d}.json").write_text(json.dumps(scene, indent=1))
        except SceneInvalid as exc:
            row.update(valid=False, errors=exc.errors[:5])
        except Exception as exc:  # noqa: BLE001
            row.update(valid=False, errors=[repr(exc)[:200]])
        row["seconds"] = round(time.monotonic() - t, 1)
        rows.append(row)
        print(json.dumps(row), flush=True)
    valid = [r for r in rows if r["valid"]]
    summary = {
        "model": model,
        "n": len(rows),
        "valid_after_repair": len(valid) / len(rows),
        "valid_first_try": sum(1 for r in valid if not r["repaired"]) / len(rows),
        "parts_median": statistics.median([r["parts"] for r in valid]) if valid else None,
        "seconds_median": statistics.median([r["seconds"] for r in rows]),
    }
    (out_dir / "summary.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen3_5_9b")
    ap.add_argument("--limit", type=int, default=15)
    a = ap.parse_args()
    asyncio.run(main(a.model, a.limit))
