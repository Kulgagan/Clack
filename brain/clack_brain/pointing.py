"""Where the buddy points: a reply's visual tags become overlay messages (BUILD.md 11).

For [POINT] and [ARROW]: convert the model's numbers to display points, re-ask precisely on a fork
of the conversation (grounding), snap to an Accessibility element or a line of on-screen text, and
when nothing is there to snap to, look again on a close-up (zoom). The zoom races the sentence: if
the sentence starts first, the grounded point shows at once and the zoomed one follows as a small
correction. [CIRCLE], [HIGHLIGHT] and [UNDERLINE] become drawings; a labelled circle is grounded too.

Auto-points (named_element): in a reply about the screen, a sentence that names a piece of on-screen
text (a diagram's label, a button) but got no tag from the model points at that text anyway.

Calls: vision.coords (model <-> display), vision.ground.ground, vision.snap (snap_point, snap_box),
    vision.images.centered_crop, vision.zoom.zoomed_point, protocol (OverlayPoint, OverlayDraw, Shape),
    and through the TurnOrchestrator: settings, the talk engine and conversation, send.
Needs: the turn's geometry, full screenshot, AX elements and screen text (turn.py fills them in).
Used by: turn.TurnOrchestrator (one Pointing, called for each visual tag of a reply).
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import TYPE_CHECKING

from . import protocol as P
from .llm.engine import GenParams
from .vision import coords as C
from .vision.images import centered_crop
from .vision.snap import Element, snap_box, snap_point
from .vision.zoom import zoomed_point

if TYPE_CHECKING:
    from .turn import Turn, TurnOrchestrator

log = logging.getLogger(__name__)

# Zoom (bench/diagram_pointing_eval.py, 2026-11-25): a 640 px full-resolution crop around the point,
# shrunk to 384 px, is as accurate as the full-size crop at half the time (about 2.5 s).
ZOOM_CROP_F = 640    # full-capture pixels around the point (about 320 pt on a Retina display)
ZOOM_IMAGE = 384     # pixels the crop is shrunk to before the model reads it
ZOOM_ACCEPT_F = 288  # a zoomed answer further than this from the point it started from is ignored
REFINE_MIN_PT = 8.0  # a late zoom moves the buddy only if it lands at least this far from the first point

# A grounding answer in the very top-left corner while the reply's own guess was elsewhere is not a
# point: on a code screen the 9B sometimes answers with a line and column, [POINT:11,10] (seen after
# the 2026-11-25 prompt change, bench/results/explain_pointing_*). The reply's guess is kept instead.
CORNER_PT = 40.0       # display points from the top-left corner
CORNER_GUESS_PT = 120.0  # how far the reply's own guess must be from the corner for it to win


def corner_answer(grounded: tuple[float, float], guess: tuple[float, float]) -> bool:
    """True when grounding answered the top-left corner but the reply pointed somewhere else.
    Calls: nothing. Needs: both points in display points.
    """
    return grounded[0] <= CORNER_PT and grounded[1] <= CORNER_PT and (guess[0] ** 2 + guess[1] ** 2) ** 0.5 > CORNER_GUESS_PT


# Auto-points. In the conversation logs (2026-11-24/25) about half of the explanations of something on
# screen had no visual tag at all: the model described "the first column of circles" or "the positional
# encoding" without pointing. A reply counts as being about the screen when the user circled or pointed,
# when the model has already pointed in it, or when it talks about the screen in words like these.
SCREEN_TALK = re.compile(
    r"\b(?:on (?:your|the) screen|you(?:'re|’re| are) (?:looking at|watching|reading)|you (?:circled|pointed|drew|marked)"
    r"|(?:this|that|the) (?:diagram|chart|graph|figure|picture|image|page|window|code|video|map|screen|plot|table|schematic)"
    r"|right here|over here|on the (?:left|right)|at the (?:top|bottom))\b", re.IGNORECASE)
_KEY_WORDS = re.compile(r"[a-z0-9]+")
_PAREN = re.compile(r"\([^)]*\)")
# Single words too common in speech to be taken for an on-screen label on their own.
COMMON_WORDS = frozenset("""
about above after again along among another around being below between could every first going great
having might never other right since small still their there these thing things think those three through
today under using where which while would years video image images screen search share window layer
layers point points number numbers value values model models second
""".split())


def words_key(text: str) -> str:
    """Lowercase words only: "Multi-Head Attention" -> "multi head attention". Calls: nothing."""
    return " ".join(_KEY_WORDS.findall(text.lower()))


def label_key(text: str) -> str | None:
    """The lowercase words an on-screen label is named by in a sentence, or None when it is too long
    (a sentence, a window title), too short or too common to be matched safely.
    Calls: nothing. Needs: nothing.
    """
    key = words_key(text)
    words = key.split()
    if not words or len(words) > 5 or len(key) > 40:
        return None
    if len(words) == 1:
        w = words[0]
        if w.isdigit():
            return key if len(w) >= 3 else None
        return key if len(w) >= 5 and w not in COMMON_WORDS else None
    if all(len(w) < 4 or w in COMMON_WORDS for w in words):  # "of the", "on the left"
        return None
    return key


def named_element(sentence: str, elements: list[Element], skip: set[str] = frozenset(),
                  inside: tuple[float, float, float, float] | None = None) -> tuple[Element, str] | None:
    """The on-screen text a sentence names: the earliest (then longest) label found in it as whole words.
    A label that more than one element carries is ambiguous and skipped, unless exactly one of them is
    inside the user's stroke (inside: x1, y1, x2, y2 display points). Labels in skip are not used.

    Calls: label_key. Needs: the turn's OCR lines and AX elements.
    """
    said = f" {words_key(sentence)} "
    found: dict[str, list[Element]] = {}
    for e in elements:
        short = _PAREN.sub(" ", e.title)  # "Condenser (indoor coil)" is also named "the condenser"
        for key in dict.fromkeys(k for k in (label_key(e.title), label_key(short) if short != e.title else None) if k):
            if key not in skip and f" {key} " in said:
                found.setdefault(key, []).append(e)
                break
    for key in sorted(found, key=lambda k: (said.find(f" {k} "), -len(k))):
        els = found[key]
        if len(els) > 1 and inside is not None:
            els = [e for e in els if inside[0] <= e.center[0] <= inside[2] and inside[1] <= e.center[1] <= inside[3]]
        if len(els) == 1:
            return els[0], key
    return None


class Pointing:
    """Turns one visual tag into overlay messages for its sentence.

    Calls: see the module docstring. Needs: the TurnOrchestrator (settings, engine, send).
    """

    def __init__(self, orchestrator: "TurnOrchestrator") -> None:
        """Keep the orchestrator for settings, the conversation and send. Calls: nothing."""
        self.o = orchestrator

    async def ground(self, t: "Turn", label: str, kind: str):
        """Precise re-ask for a labelled tag on a fork after the screenshot (6 s limit).

        Calls: vision.ground.ground. Needs: t.l3_mark and pointing.ground (default on).
        """
        if not (label and t.l3_mark is not None and self.o.settings("pointing.ground", True)):
            return None
        from .vision.ground import ground

        try:
            return await asyncio.wait_for(ground(self.o.conv_engine, self.o.conv, t.l3_mark, label, kind), 6.0)
        except asyncio.TimeoutError:
            log.warning("grounding took over 6 s, the reply's own numbers are used")  # a busy Mac, not an error
            return None
        except Exception:  # noqa: BLE001
            log.exception("grounding failed")
            return None

    async def overlays(self, t: "Turn", p, idx: int, log_i: int = -1) -> list[P.Msg]:
        """Turn a visual tag into overlay messages: convert, ground, snap to controls or screen text, else zoom in.

        Calls: vision.coords model_point_to_display / model_box_to_display, ground,
            vision.snap.snap_point / snap_box, zoom_refine, _zoomed, _refine_later.
        Needs: the turn's geometry, AX elements and screen text; pointing.snap / pointing.zoom settings.
        """
        g = t.geom
        if g is None:
            return []
        disp = (g.display.w, g.display.h)
        snap_on = bool(self.o.settings("pointing.snap", True))
        out: list[P.Msg] = []
        if p.name in ("POINT", "ARROW"):
            snapped = False
            late_zoom: asyncio.Task | None = None
            if p.ax_ref is not None:
                el = next((e for e in t.ax if e.id == p.ax_ref), None)
                if el is None:
                    return []
                (x, y), label, snapped = el.center, p.label or el.title, True
            else:
                x, y = C.model_point_to_display(p.numbers[0], p.numbers[1], g)
                label = p.label
                gp = await self.ground(t, label, "point")
                gd = C.model_point_to_display(gp[0], gp[1], g) if gp is not None else None
                if gd is not None and corner_answer(gd, (x, y)):
                    t.metrics["points_ground_corner"] = t.metrics.get("points_ground_corner", 0) + 1
                elif gd is not None:
                    # Trusted even when it is far from the reply's own guess: on diagrams that guess is the
                    # worst signal (median 118 pt off), and a 400 pt gate threw away better groundings 4
                    # times out of 6 (bench/diagram_pointing_eval.py --tour, 2026-11-25).
                    x, y = gd
                    t.metrics["points_grounded"] = t.metrics.get("points_grounded", 0) + 1
                targets = t.ax + t.screen_words  # on-screen text covers what Accessibility does not (diagrams, PDFs)
                if snap_on and targets:
                    r = snap_point((x, y), label, targets, disp, debug=self.o.settings("debug.log_level") == "debug")
                    x, y, snapped = r.x, r.y, r.snapped
                if not snapped and self.o.settings("pointing.zoom", True) and t.spoken_idx <= idx:
                    # Nothing to snap to (a shape, a line, part of a picture): look again up close. The
                    # zoom races the sentence: if the sentence starts first, the grounded point shows now
                    # and the zoomed one follows as a small correction (_refine_later), so a point is
                    # never later than it would be without zoom.
                    zoom = asyncio.create_task(self.zoom_refine(t, x, y, label))
                    began = asyncio.create_task(t.started(idx).wait())
                    try:
                        await asyncio.wait({zoom, began}, return_when=asyncio.FIRST_COMPLETED)
                    except asyncio.CancelledError:  # interrupted: the zoom is a task of its own, stop it too
                        zoom.cancel()
                        raise
                    finally:
                        began.cancel()
                    if zoom.done():
                        ref = zoom.result() if zoom.exception() is None else None
                        if ref is not None:
                            x, y, snapped = self._zoomed(t, ref, label, targets if snap_on else [], disp)
                    elif p.name == "POINT":
                        late_zoom = zoom
                    else:
                        zoom.cancel()  # an arrow is drawn once; it keeps the grounded spot
            t.metrics["points_total"] = t.metrics.get("points_total", 0) + 1
            t.metrics["points_snapped"] = t.metrics.get("points_snapped", 0) + int(snapped)
            t.tags_log[log_i]["snapped"] = snapped
            if p.name == "POINT":
                t.last_point = (x, y)
                msg = P.OverlayPoint(turn_id=t.id, idx=idx, display_id=t.display_id, x=x, y=y, label=label, snapped=snapped)
                out.append(msg)
                if late_zoom is not None:
                    t.model_work.append(late_zoom)
                    t.model_work.append(asyncio.create_task(self._refine_later(t, late_zoom, msg, disp)))
            else:
                out.append(P.OverlayDraw(turn_id=t.id, idx=idx, display_id=t.display_id,
                                         shape=P.Shape(kind="arrow", x=x, y=y), label=label or None))
            return out
        box = C.model_box_to_display(tuple(p.numbers), g)  # type: ignore[arg-type]
        if p.name == "CIRCLE" and p.label:
            gb = await self.ground(t, p.label, "box")
            if gb is not None:
                nb = C.model_box_to_display(tuple(gb), g)  # type: ignore[arg-type]
                if abs((nb[0] + nb[2]) / 2 - (box[0] + box[2]) / 2) + abs((nb[1] + nb[3]) / 2 - (box[1] + box[3]) / 2) <= 500:
                    box = nb
        if p.name == "CIRCLE" and snap_on and t.ax:
            box, _ = snap_box(box, t.ax, disp)
        kind = {"CIRCLE": "circle", "HIGHLIGHT": "highlight", "UNDERLINE": "underline"}[p.name]
        out.append(P.OverlayDraw(turn_id=t.id, idx=idx, display_id=t.display_id,
                                 shape=P.Shape(kind=kind, x1=box[0], y1=box[1], x2=box[2], y2=box[3]),
                                 label=p.label or None))
        return out

    def _zoomed(self, t: "Turn", ref: tuple[float, float], label: str, targets: list[Element],
                disp: tuple[float, float]) -> tuple[float, float, bool]:
        """A zoomed point, snapped to a control or screen text if it now lands on one.
        Calls: snap_point. Needs: the turn's AX elements and screen text (empty when snapping is off).
        """
        t.metrics["points_zoomed"] = t.metrics.get("points_zoomed", 0) + 1
        if targets:
            r = snap_point(ref, label, targets, disp)
            return r.x, r.y, r.snapped
        return ref[0], ref[1], False

    async def _refine_later(self, t: "Turn", zoom: asyncio.Task, msg: P.OverlayPoint, disp: tuple[float, float]) -> None:
        """The sentence began before the zoom finished, so the grounded point went first. When the zoom
        lands, send the better point for the same sentence, if that sentence is still playing and the
        point moved enough to matter.
        If the next sentence starts first, the zoom is stopped: its point could no longer be shown, and it
        would keep the model busy (at talk priority) while the reply needs it for later points and speech.

        Calls: _zoomed, send(OverlayPoint). Needs: the point message already sent (its idx may be clamped).
        """
        moved_on = asyncio.ensure_future(t.started(msg.idx + 1).wait())
        try:
            await asyncio.wait({zoom, moved_on}, return_when=asyncio.FIRST_COMPLETED)
        except asyncio.CancelledError:
            zoom.cancel()
            raise
        finally:
            moved_on.cancel()
        if not zoom.done():
            zoom.cancel()
            return
        try:
            ref = zoom.result()
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            return
        if ref is None or t.interrupted or t.spoken_idx != msg.idx:
            return  # nothing better, or the speech has moved on to another part
        snap = self.o.settings("pointing.snap", True)
        x, y, snapped = self._zoomed(t, ref, msg.label, t.ax + t.screen_words if snap else [], disp)
        if ((x - msg.x) ** 2 + (y - msg.y) ** 2) ** 0.5 < REFINE_MIN_PT:
            return
        t.metrics["points_refined_late"] = t.metrics.get("points_refined_late", 0) + 1
        await self.o.send(P.OverlayPoint(turn_id=t.id, idx=msg.idx, display_id=msg.display_id, x=x, y=y,
                                         label=msg.label, snapped=snapped))

    async def zoom_refine(self, t: "Turn", xd: float, yd: float, label: str) -> tuple[float, float] | None:
        """Re-ask on a close-up around the point: a ZOOM_CROP_F crop at full resolution, shrunk to
        ZOOM_IMAGE. Accepts the refined point only within ZOOM_ACCEPT_F full-capture pixels of the start.

        Calls: vision.coords (display_to_full, coord_spec, CropTransform), vision.images.centered_crop,
            Pillow resize, vision.zoom.zoomed_point on the talk engine.
        Needs: the turn's full screenshot and geometry.
        """
        g, full = t.geom, t.full_image
        if g is None or full is None:
            return None
        from PIL import Image

        xf, yf = C.display_to_full(xd, yd, g.full, g.display)
        crop, tf = await asyncio.to_thread(centered_crop, full, xf, yf, ZOOM_CROP_F)
        if crop.width > ZOOM_IMAGE:
            size = (ZOOM_IMAGE, max(1, round(ZOOM_IMAGE * crop.height / crop.width)))
            crop = await asyncio.to_thread(crop.resize, size, Image.Resampling.LANCZOS)
            tf = C.CropTransform(tf.origin_f, tf.size_f, size)
        spec_txt = C.coord_spec(g.coord_format, crop.width, crop.height).replace("image 1", "this image")
        q = (f"This is a zoomed part of the screen. Point at '{label}'. Coordinates: {spec_txt} "
             "Reply only with [POINT:x,y:label].")
        # urgent: at background priority the reply's own generation starves it until the reply is done
        params = GenParams(temperature=0.0, top_p=1.0, top_k=0, max_tokens=30, timeout_s=8, urgent=True)
        return await zoomed_point(self.o.mm.engine("talk"), crop, tf, q, g, (xf, yf), ZOOM_ACCEPT_F, params)
