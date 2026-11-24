"""Build the pointing eval set (BUILD.md 20.4).

Input: bench/fixtures/pointing/raw/<stamp>.jpg + <stamp>.json, saved by the
shell's debug menu item "Capture eval sample" (full Retina capture + AX
snapshot + metadata). Questions are generated from titled AX elements (buttons,
menu items, checkboxes, tabs, links), ground truth = the element frame.
Add hand-written targets for apps with poor AX in bench/fixtures/pointing/manual.jsonl:
  {"image": "raw/<stamp>.jpg", "question": "Where is the brush tool?", "label": "brush tool", "box": [x, y, w, h]}
(box in display points, top-left origin). Output: bench/fixtures/pointing/set.jsonl
"""

from __future__ import annotations

import json
import random
from pathlib import Path

ROOT = Path(__file__).parent / "fixtures" / "pointing"
ROLES = {"AXButton": "button", "AXMenuItem": "menu item", "AXMenuBarItem": "menu", "AXCheckBox": "checkbox",
         "AXTab": "tab", "AXLink": "link", "AXRadioButton": "option", "AXPopUpButton": "menu button"}


def main(max_per_image: int = 8, seed: int = 7) -> None:
    rng = random.Random(seed)
    out = []
    for meta_path in sorted((ROOT / "raw").glob("*.json")):
        meta = json.loads(meta_path.read_text())
        cands = []
        for e in meta.get("elements", []):
            role = ROLES.get(e.get("role"))
            label = (e.get("title") or e.get("description") or "").strip()
            x, y, w, h = e["frame"]
            if not role or not label or len(label) > 40 or w < 6 or h < 6:
                continue
            cands.append((label, role, e["frame"]))
        labels = [c[0].lower() for c in cands]
        cands = [c for c in cands if labels.count(c[0].lower()) == 1]  # unambiguous only
        for label, role, frame in rng.sample(cands, min(max_per_image, len(cands))):
            out.append({"image": f"raw/{meta_path.stem}.jpg", "meta": f"raw/{meta_path.name}", "app": meta.get("app", ""),
                        "question": f"Where is the '{label}' {role}?", "label": label, "box": frame, "subset": "ax"})
    manual = ROOT / "manual.jsonl"
    if manual.exists():
        for line in manual.read_text().splitlines():
            if line.strip():
                item = json.loads(line)
                item.setdefault("subset", "manual")
                item.setdefault("meta", item["image"].replace(".jpg", ".json"))
                out.append(item)
    (ROOT / "set.jsonl").write_text("\n".join(json.dumps(o) for o in out) + ("\n" if out else ""))
    print(f"wrote {len(out)} questions to {ROOT / 'set.jsonl'}")


if __name__ == "__main__":
    main()
