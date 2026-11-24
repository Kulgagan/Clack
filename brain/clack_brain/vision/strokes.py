"""Classify the user's mouse stroke while the talk chord is held (BUILD.md 12). Pure.

Mirrored in Swift only for live rendering.

Decides whether a mouse path was a point, a circle, a scribble or noise. The shell's
shell/Sidekick/Core/StrokeClassifier.swift uses the same rules and sends the result
as `turn.stroke`; this Python copy is the reference that the unit tests pin down.

Calls: math only.
Needs: nothing from other Sidekick files.
Used by: brain/tests/test_vision.py (keeps the Swift and Python rules in sync).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

POINT_MAX_LEN = 25.0
CLOSE_DIST = 40.0
CIRCLE_MIN_SIDE = 30.0
SCRIBBLE_MIN_LEN = 60.0
SCRIBBLE_PAD = 12.0
PAUSE_MS = 300.0


@dataclass
class Stroke:
    """A classified stroke: its kind, bounding box and (for points) the point.

    Calls: nothing. Needs: nothing.
    """

    kind: str  # "point" | "circle" | "scribble" | "ignore"
    bbox: tuple[float, float, float, float]
    point: tuple[float, float] | None = None


def path_length(points: list[tuple[float, float]]) -> float:
    """Total length of the polyline through the points.

    Calls: math.dist. Needs: nothing from other files.
    """
    return sum(math.dist(points[i], points[i + 1]) for i in range(len(points) - 1))


def bbox_of(points: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    """Axis-aligned bounding box (x1, y1, x2, y2) of the points.

    Calls: nothing. Needs: nothing from other files.
    """
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def classify(points: list[tuple[float, float]]) -> Stroke:
    """Classify a path: short = point, closed and big enough = circle, long = scribble.

    Calls: path_length, bbox_of. Needs: points in display points (as the shell records them).
    """
    if not points:
        return Stroke("ignore", (0, 0, 0, 0))
    pts = [(float(p[0]), float(p[1])) for p in points]
    length = path_length(pts)
    bb = bbox_of(pts)
    if length < POINT_MAX_LEN:
        x, y = pts[-1]
        return Stroke("point", (x, y, x, y), (x, y))
    w, h = bb[2] - bb[0], bb[3] - bb[1]
    if math.dist(pts[0], pts[-1]) <= CLOSE_DIST and w > CIRCLE_MIN_SIDE and h > CIRCLE_MIN_SIDE:
        return Stroke("circle", bb)
    if length > SCRIBBLE_MIN_LEN:
        p = SCRIBBLE_PAD
        return Stroke("scribble", (bb[0] - p, bb[1] - p, bb[2] + p, bb[3] + p))
    return Stroke("ignore", bb)


def split_on_pauses(points: list[tuple[float, float, float]], pause_ms: float = PAUSE_MS) -> list[list[tuple[float, float, float]]]:
    """Split [x, y, t_ms] samples into strokes wherever the mouse rested > pause_ms.

    Calls: nothing. Needs: timestamped samples in milliseconds.
    """
    out: list[list[tuple[float, float, float]]] = []
    cur: list[tuple[float, float, float]] = []
    for p in points:
        if cur and p[2] - cur[-1][2] > pause_ms:
            out.append(cur)
            cur = []
        cur.append(p)
    if cur:
        out.append(cur)
    return out
