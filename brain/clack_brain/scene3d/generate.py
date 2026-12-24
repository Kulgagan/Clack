"""Generate a 3D scene spec with the scene3d model role (BUILD.md 14.1).

Asks the model for a JSON scene, validates it, and if it is invalid sends the
errors back for exactly one repair round.

Calls: prompt.builder.load_prompt ("scene_prompt.md"), engine.complete,
    scene3d.validate.validate_scene, json_repair.repair_json.
Needs: the scene3d engine and sampling from runtime.ModelManager, and
    scene3d/schema.json (passed as a constraint to engines that support JSON schema).
Used by: scene3d/manager.py.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from json_repair import repair_json

from ..llm.engine import ChatMessage, GenParams
from ..prompt.builder import load_prompt
from .validate import SceneInvalid, validate_scene

log = logging.getLogger(__name__)

SCHEMA = json.loads((Path(__file__).parent / "schema.json").read_text())


def parse_json(text: str):
    """Pull a JSON object out of model output, stripping code fences and repairing if needed.

    Calls: json.loads, json_repair.repair_json. Needs: nothing from other files.
    """
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`")
        t = t[t.find("{") :]
    start = t.find("{")
    if start > 0:
        t = t[start:]
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        return repair_json(t, return_objects=True)


async def generate_scene(engine, description: str, sampling: dict, max_tokens: int = 3500) -> tuple[dict, dict]:
    """Return (scene, info). Raises SceneInvalid after one failed repair round.

    Calls: load_prompt("scene_prompt.md"), GenParams.from_sampling, engine.complete
        (twice at most), parse_json, validate.validate_scene.
    Needs: the scene3d engine (MLXEngine or OpenAICompatEngine) and its sampling;
        temperature is forced to 0.4 and presence penalty to 0 so the JSON stays clean.
    """
    system = load_prompt("scene_prompt.md")
    params = GenParams.from_sampling(sampling, max_tokens=max_tokens, presence_penalty=0.0, temperature=0.4)
    schema = SCHEMA if getattr(engine, "supports_json_schema", False) else None
    msgs = [ChatMessage("system", system), ChatMessage("user", f"Build: {description}")]
    raw = await engine.complete(msgs, params, json_schema=schema)
    info = {"attempts": 1, "repaired": False}
    try:
        scene, _ = validate_scene(parse_json(raw))
        return scene, info
    except SceneInvalid as exc:
        errors = exc.errors
        log.info("scene invalid (%d errors), repairing", len(errors))
    info["attempts"] = 2
    info["first_errors"] = errors
    fix = (
        "That JSON has these problems:\n- " + "\n- ".join(errors[:12])
        + "\nReply with the complete corrected JSON only."
    )
    msgs += [ChatMessage("assistant", raw[:6000]), ChatMessage("user", fix)]
    raw2 = await engine.complete(msgs, params, json_schema=schema)
    scene, _ = validate_scene(parse_json(raw2))
    info["repaired"] = True
    return scene, info
