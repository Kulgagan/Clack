"""Snap model points to Accessibility elements (BUILD.md 11.2). Pure.

The model's point is moved to the center of the best nearby on-screen element
when the element's label matches and it is close enough (score >= 0.55), or, failing
that, to an element up to 240 pt away whose text is the label almost exactly.
Boxes for CIRCLE snap to an element covering more than 60% of the box.

Calls: rapidfuzz (label similarity), math.
Needs: the AX elements the shell sends in turn.ax_snapshot (AXSnapshot.swift),
    in display-local points.
Used by: turn.py (snap_point, snap_box, Element.from_dict).
"""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass
from typing import Iterable

from rapidfuzz import fuzz

log = logging.getLogger(__name__)

R = 80.0  # points
R_EXACT = 240.0  # points: how far a near-exact text match is still trusted (the label is the line itself)
EXACT = 0.9      # partial-ratio score that counts as near-exact
EXACT_MIN_CHARS = 6  # shorter labels ("re", "OK") match too much to be trusted that far
EXACT_COVER = 0.4    # the label must be at least this share of the text ("exponential" is not the title)
# Only labels that look like code or a line of text get the far match. A plain name ("Mitochondrion")
# is often written apart from the part it names, with a leader line; the point belongs on the part.
_CODEISH = re.compile(r"[()_=\[\]{}<>:;\"'/\\]|\d")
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
    """One Accessibility element: role, frame (display points) and its text attributes.

    Calls: nothing. Needs: element dicts from the shell's AX snapshot.
    """

    id: int
    role: str
    frame: tuple[float, float, float, float]  # x, y, w, h display points
    title: str = ""
    description: str = ""
    value: str = ""
    help: str = ""

    @property
    def text(self) -> str:
        """All text attributes joined, used for label matching. Calls: nothing. Needs: nothing."""
        return " ".join(s for s in (self.title, self.description, self.value, self.help) if s)

    @property
    def center(self) -> tuple[float, float]:
        """Center of the frame. Calls: nothing. Needs: nothing."""
        x, y, w, h = self.frame
        return x + w / 2, y + h / 2

    @property
    def area(self) -> float:
        """Frame area in square points. Calls: nothing. Needs: nothing."""
        return self.frame[2] * self.frame[3]

    def contains(self, x: float, y: float) -> bool:
        """True if the point is inside the frame. Calls: nothing. Needs: nothing."""
        fx, fy, fw, fh = self.frame
        return fx <= x <= fx + fw and fy <= y <= fy + fh

    def dist(self, x: float, y: float) -> float:
        """Distance from the point to the frame's edge (0 if inside). Calls: math.hypot. Needs: nothing."""
        fx, fy, fw, fh = self.frame
        dx = max(fx - x, 0, x - (fx + fw))
        dy = max(fy - y, 0, y - (fy + fh))
        return math.hypot(dx, dy)

    @classmethod
    def from_dict(cls, d: dict) -> "Element":
        """Build an Element from the shell's JSON element dict.

        Calls: nothing. Needs: the turn.ax_snapshot element shape (protocol.py).
        """
        return cls(
            id=int(d.get("id", 0)), role=d.get("role", ""), frame=tuple(d["frame"]),  # type: ignore[arg-type]
            title=d.get("title", "") or "", description=d.get("description", "") or "",
            value=str(d.get("value", "") or ""), help=d.get("help", "") or "",
        )


@dataclass
class SnapResult:
    """Outcome of snapping: final point, whether it moved, the element and its score.

    Calls: nothing. Needs: nothing.
    """

    x: float
    y: float
    snapped: bool
    element: Element | None = None
    score: float = 0.0


def label_score(label: str, text: str) -> float:
    """Fuzzy similarity 0..1 between the tag label and the element's text.

    Calls: rapidfuzz.fuzz.WRatio. Needs: nothing from other files.
    """
    if not label or not text:
        return 0.0
    return fuzz.WRatio(label, text) / 100.0


def candidates(p: tuple[float, float], elements: Iterable[Element], display_area: float) -> list[Element]:
    """Elements containing the point or centered within 80 pt, excluding big containers.

    Calls: Element.contains / center / area. Needs: nothing from other files.
    """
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
    """0.65 x label match + 0.35 x closeness + 0.1 if the point is inside.

    Calls: label_score, Element.dist / contains. Needs: nothing from other files.
    """
    x, y = p
    s_lab = label_score(label, e.text)
    s_dist = 1 - min(e.dist(x, y) / R, 1)
    inside = INSIDE_BONUS if e.contains(x, y) else 0.0
    return W_LABEL * s_lab + W_DIST * s_dist + inside


def snap_point(p: tuple[float, float], label: str, elements: list[Element], display_size: tuple[float, float],
               debug: bool = False) -> SnapResult:
    """Snap a POINT (display points) to the best-scoring element, or keep it if none scores >= 0.55.

    Calls: candidates, score_element. Needs: the point after coordinate conversion
        (vision/coords.py), the tag label and the AX elements from turn.py.
    """
    elements = list(elements)
    cands = candidates(p, elements, display_size[0] * display_size[1])
    best_score = 0.0
    if cands:
        scored = sorted(((score_element(e, p, label), e) for e in cands), key=lambda t: -t[0])
        best_score, best = scored[0]
        if debug:
            log.debug("snap p=%s label=%r top=%s", p, label, [(round(s, 3), e.role, e.title) for s, e in scored[:5]])
        if best_score >= THRESHOLD:
            cx, cy = best.center
            return SnapResult(cx, cy, True, best, best_score)
    exact = exact_match(p, label, elements, display_size[0] * display_size[1])
    if exact is not None:
        cx, cy = exact.center
        return SnapResult(cx, cy, True, exact, EXACT)
    return SnapResult(p[0], p[1], False, None, best_score)


def exact_match(p: tuple[float, float], label: str, elements: Iterable[Element], display_area: float) -> Element | None:
    """Second chance for snap_point: the nearest element within R_EXACT whose text contains the label
    almost exactly. In code the model names the line itself ("for ev in parse_all(text):") but its point
    can be a few lines off, further than R. Only for code-like labels (see _CODEISH).

    Calls: rapidfuzz.fuzz.partial_ratio, Element.dist / area. Needs: nothing from other files.
    """
    lab = label.strip().lower()
    if len(lab) < EXACT_MIN_CHARS or not _CODEISH.search(lab):
        return None
    best, best_d = None, R_EXACT
    for e in elements:
        if e.frame[2] <= 0 or e.frame[3] <= 0 or (display_area > 0 and e.area > CONTAINER_FRACTION * display_area):
            continue
        text = e.text.lower()
        if len(text) < len(lab) * 0.6 or len(lab) < len(text) * EXACT_COVER:
            continue  # a word inside a long label, or a label that is only a word of a long text
        d = e.dist(*p)
        if d <= best_d and fuzz.partial_ratio(lab, text) / 100.0 >= EXACT:
            best, best_d = e, d
    return best


def snap_box(box: tuple[float, float, float, float], elements: list[Element], display_size: tuple[float, float],
             pad: float = 6.0) -> tuple[tuple[float, float, float, float], bool]:
    """For CIRCLE: if one element covers > 60% of the box, snap the box to it.

    Calls: nothing beyond Element properties. Needs: the box in display points and
        the AX elements from turn.py.
    """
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
