"""Re-ask the model on a close-up of the screen around a point (BUILD.md 11.3, 17.4).

The model reads the screen at about a third of Retina resolution, so on its own it lands a few
dozen points off small parts. Shown a full-resolution crop around its first guess, it points much
more precisely. The answer counts only if it stays near where it started.

Calls: llm.engine (ChatMessage, ImagePart, TextPart), engine.complete, parse.tags (parse_all,
    parse_tag), vision.coords (crop_model_point_to_display, display_to_full).
Needs: a crop and its CropTransform from vision/images.py, and the turn's (or capture's) geometry.
Used by: pointing.py (talk turns), agents/loop.py (coordinate clicks).
"""

from __future__ import annotations

from ..llm.engine import ChatMessage, GenParams, ImagePart, TextPart
from ..parse.tags import Tag, parse_all, parse_tag
from . import coords as C


async def zoomed_point(engine, crop, tf: C.CropTransform, question: str, g: C.TurnGeometry,
                       start_f: tuple[float, float], accept_f: float, params: GenParams) -> tuple[float, float] | None:
    """The display point the model gives on the crop, or None if the call fails, it gives no point,
    or the point is more than accept_f full-capture pixels from start_f.

    Calls: engine.complete, parse_all, parse_tag, C.crop_model_point_to_display, C.display_to_full.
    Needs: the crop, its transform, the question (asking for [POINT:x,y:label]) and the geometry.
    """
    try:
        out = await engine.complete([ChatMessage("user", [ImagePart.from_pil(crop), TextPart(question)])], params)
    except Exception:  # noqa: BLE001
        return None
    xf, yf = start_f
    for ev in parse_all(out):
        if isinstance(ev, Tag) and ev.name == "POINT":
            pt = parse_tag(ev)
            if pt and len(pt.numbers) == 2:
                nx, ny = C.crop_model_point_to_display(pt.numbers[0], pt.numbers[1], g.coord_format, tf, g.full, g.display)
                nxf, nyf = C.display_to_full(nx, ny, g.full, g.display)
                if ((nxf - xf) ** 2 + (nyf - yf) ** 2) ** 0.5 <= accept_f:
                    return nx, ny
    return None
