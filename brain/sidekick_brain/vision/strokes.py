"""Classify the user's mouse stroke while the talk chord is held (BUILD.md 12). Pure.

Mirrored in Swift only for live rendering.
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
    kind: str  # "point" | "circle" | "scribble" | "ignore"
    bbox: tuple[float, float, float, float]
    point: tuple[float, float] | None = None


def path_length(points: list[tuple[float, float]]) -> float:
    return sum(math.dist(points[i], points[i + 1]) for i in range(len(points) - 1))


def bbox_of(points: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def classify(points: list[tuple[float, float]]) -> Stroke:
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
    """Split [x, y, t_ms] samples into strokes wherever the mouse rested > pause_ms."""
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
