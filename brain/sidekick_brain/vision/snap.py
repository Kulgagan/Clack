"""Snap model points to Accessibility elements (BUILD.md 11.2). Pure."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Iterable

from rapidfuzz import fuzz

log = logging.getLogger(__name__)

R = 80.0  # points
CONTAINER_FRACTION = 0.15
THRESHOLD = 0.55
W_LABEL, W_DIST, INSIDE_BONUS = 0.65, 0.35, 0.10

INTERACTIVE_ROLES = {
    "AXButton", "AXMenuItem", "AXMenuBarItem", "AXCheckBox", "AXRadioButton", "AXPopUpButton",
    "AXTextField", "AXTextArea", "AXTab", "AXTabGroup", "AXLink", "AXRow", "AXCell", "AXImage",
    "AXStaticText", "AXComboBox", "AXSlider", "AXSwitch", "AXToggle", "AXDisclosureTriangle",
    "AXSegmentedControl", "AXMenuButton", "AXSearchField", "AXIncrementor", "AXColorWell",
}


@dataclass
class Element:
    id: int
    role: str
    frame: tuple[float, float, float, float]  # x, y, w, h display points
    title: str = ""
    description: str = ""
    value: str = ""
    help: str = ""

    @property
    def text(self) -> str:
        return " ".join(s for s in (self.title, self.description, self.value, self.help) if s)

    @property
    def center(self) -> tuple[float, float]:
        x, y, w, h = self.frame
        return x + w / 2, y + h / 2

    @property
    def area(self) -> float:
        return self.frame[2] * self.frame[3]

    def contains(self, x: float, y: float) -> bool:
        fx, fy, fw, fh = self.frame
        return fx <= x <= fx + fw and fy <= y <= fy + fh

    def dist(self, x: float, y: float) -> float:
        fx, fy, fw, fh = self.frame
        dx = max(fx - x, 0, x - (fx + fw))
        dy = max(fy - y, 0, y - (fy + fh))
        return math.hypot(dx, dy)

    @classmethod
    def from_dict(cls, d: dict) -> "Element":
        return cls(
            id=int(d.get("id", 0)), role=d.get("role", ""), frame=tuple(d["frame"]),  # type: ignore[arg-type]
            title=d.get("title", "") or "", description=d.get("description", "") or "",
            value=str(d.get("value", "") or ""), help=d.get("help", "") or "",
        )


@dataclass
class SnapResult:
    x: float
    y: float
    snapped: bool
    element: Element | None = None
    score: float = 0.0


def label_score(label: str, text: str) -> float:
    if not label or not text:
        return 0.0
    return fuzz.WRatio(label, text) / 100.0


def candidates(p: tuple[float, float], elements: Iterable[Element], display_area: float) -> list[Element]:
    x, y = p
    out = []
    for e in elements:
        if e.frame[2] <= 0 or e.frame[3] <= 0:
            continue
        if display_area > 0 and e.area > CONTAINER_FRACTION * display_area:
            continue
        cx, cy = e.center
        if e.contains(x, y) or math.hypot(cx - x, cy - y) <= R:
            out.append(e)
    return out


def score_element(e: Element, p: tuple[float, float], label: str) -> float:
    x, y = p
    s_lab = label_score(label, e.text)
    s_dist = 1 - min(e.dist(x, y) / R, 1)
    inside = INSIDE_BONUS if e.contains(x, y) else 0.0
    return W_LABEL * s_lab + W_DIST * s_dist + inside


def snap_point(p: tuple[float, float], label: str, elements: list[Element], display_size: tuple[float, float],
               debug: bool = False) -> SnapResult:
    cands = candidates(p, elements, display_size[0] * display_size[1])
    if not cands:
        return SnapResult(p[0], p[1], False)
    scored = sorted(((score_element(e, p, label), e) for e in cands), key=lambda t: -t[0])
    best_score, best = scored[0]
    if debug:
        log.debug("snap p=%s label=%r top=%s", p, label, [(round(s, 3), e.role, e.title) for s, e in scored[:5]])
    if best_score >= THRESHOLD:
        cx, cy = best.center
        return SnapResult(cx, cy, True, best, best_score)
    return SnapResult(p[0], p[1], False, None, best_score)


def snap_box(box: tuple[float, float, float, float], elements: list[Element], display_size: tuple[float, float],
             pad: float = 6.0) -> tuple[tuple[float, float, float, float], bool]:
    """For CIRCLE: if one element covers > 60% of the box, snap the box to it."""
    x1, y1, x2, y2 = box
    barea = max(1e-6, (x2 - x1) * (y2 - y1))
    darea = display_size[0] * display_size[1]
    best, best_cov = None, 0.0
    for e in elements:
        if e.frame[2] <= 0 or e.frame[3] <= 0 or (darea and e.area > CONTAINER_FRACTION * darea):
            continue
        ex, ey, ew, eh = e.frame
        ix = max(0, min(x2, ex + ew) - max(x1, ex))
        iy = max(0, min(y2, ey + eh) - max(y1, ey))
        cov = ix * iy / barea
        if cov > best_cov:
            best, best_cov = e, cov
    if best is not None and best_cov > 0.6:
        ex, ey, ew, eh = best.frame
        return (ex - pad, ey - pad, ex + ew + pad, ey + eh + pad), True
    return box, False
