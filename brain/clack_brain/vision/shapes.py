"""Things in a picture that have no name: the squares of a board, tiles, cards, swatches, icons drawn on a canvas.

Accessibility and text reading give the act loop a list of what is on the screen, but an app drawn as one picture has
nothing in it. The model sees such things well enough, but it cannot say precisely where they are. So they are found
here, in about 10 ms, and get a number like everything else, drawn on the picture the model looks at.

Calls: OpenCV (edges and outlines), Pillow (the number tags). Needs: nothing from other Clack files.
Used by: act.ActLoop._picture.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFont

Box = tuple[int, int, int, int]  # x, y, w, h in pixels of the picture


def find(img: Image.Image, taken: list[tuple[float, float, float, float]] = (), limit: int = 40) -> list[Box]:  # type: ignore[assignment]
    """Compact shapes (boxes, discs, tiles) in reading order. taken: frames that already have a number, in the
    picture's pixels; shapes on them are left out. Calls: cv2.Canny / findContours."""
    import cv2

    a = np.asarray(img.convert("RGB"))
    H, W = a.shape[:2]
    edges = np.zeros((H, W), np.uint8)
    for c in range(3):  # per colour channel: a blue square on grey can have no edge in brightness
        edges |= cv2.Canny(a[:, :, c], 25, 70)
    edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    out: list[Box] = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if w < 16 or h < 16 or w * h > 0.2 * W * H or max(w, h) > 5 * min(w, h):
            continue
        if cv2.contourArea(cv2.convexHull(c)) < 0.6 * w * h:  # a line or a squiggle, not a thing
            continue
        out.append((x, y, w, h))
    out.sort(key=lambda b: -b[2] * b[3])
    kept: list[Box] = []
    for b in out:
        if any(_share(b, o) > 0.6 for o in kept):  # the outer and inner edge of one outline
            continue
        if any(_share(b, t) > 0.5 for t in taken):
            continue
        kept.append(b)
    # A board holds many alike pieces: its squares are the things, not the board.
    def pieces(b: Box) -> int:
        """How many alike, clearly smaller shapes are inside. Calls: _within."""
        areas = sorted(o[2] * o[3] for o in kept if o is not b and _within(o, b) and o[2] * o[3] < 0.45 * b[2] * b[3])
        return max((sum(1 for y in areas if 0.6 * x <= y <= 1.6 * x) for x in areas), default=0)

    kept = [b for b in kept if pieces(b) < 3]
    # A piece inside a square (an X, a dot) is what is in it, not another place to click.
    kept = [b for b in kept if not any(o is not b and _within(b, o) for o in kept)]
    kept = sorted(kept, key=lambda b: -b[2] * b[3])[:limit]
    return sorted(kept, key=lambda b: (round((b[1] + b[3] / 2) / 24), b[0]))


def _share(a, b) -> float:
    """Overlap as a share of the larger one. Calls: nothing."""
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h) / max(a[2] * a[3], b[2] * b[3], 1)


def _within(a, b) -> bool:
    """Is a inside b? Calls: nothing."""
    return a[0] >= b[0] - 2 and a[1] >= b[1] - 2 and a[0] + a[2] <= b[0] + b[2] + 2 and a[1] + a[3] <= b[1] + b[3] + 2


def mark(img: Image.Image, numbered: list[tuple[int, Box]], above: bool = False) -> None:
    """Draw each thing's number on the picture, small: in its top left corner, or just above it (controls with words
    on them, which the tag would hide). Calls: Pillow."""
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 13)
    except OSError:
        font = ImageFont.load_default()
    for n, (x, y, _w, _h) in numbered:
        t = f"#{n}"
        x, y = max(0, x), max(0, y - 15 if above else y)
        tw = d.textlength(t, font=font)
        d.rectangle((x, y, x + tw + 5, y + 15), fill=(20, 20, 20))
        d.text((x + 2, y + 1), t, fill=(255, 235, 60), font=font)
