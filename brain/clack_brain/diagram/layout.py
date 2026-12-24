"""Place a diagram's boxes and route its arrows (pure, about a millisecond). Pure.

The talk model only names boxes and arrows; everything visual is decided here, so a diagram is
never malformed and costs the model no coordinates. Three shapes:
  ring   a cycle that covers most boxes (water cycle, heat pump): boxes round an ellipse, clockwise
         from the top, arrows bowing outward along it
  snake  a long single chain (a process of 5+ steps): rows of three, alternating direction
  rows / columns  anything else: layered (longest path), crossing-reduced by barycenter sweeps,
         top-to-bottom or left-to-right, whichever fits the panel's shape better

Arrow labels sit mid-arrow, or slide along it (or beside it) until they cover no other label or box.

Calls: math, diagram.spec (Spec, Node, Edge).
Needs: a parsed Spec.
Used by: diagram/manager.py; brain/tests/test_diagram.py.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .spec import Spec

NAME_CHAR, NOTE_CHAR = 8.6, 6.4  # rough average glyph widths of diagram.html's 15 px names and 12 px notes
NAME_WRAP, NOTE_WRAP = 18, 26  # characters per line before wrapping
PAD_X, PAD_Y = 16, 12
MIN_W, MAX_W = 116, 232
GAP_X, GAP_Y = 56, 64  # space between boxes side by side / between layers
MARGIN = 28
TARGET_ASPECT = 1.45  # width / height of the panel's drawing area
SNAKE_ROW = 3


@dataclass
class Box:
    """A placed box: top-left x, y and size in diagram pixels, with its text already wrapped."""

    id: str
    label: str
    note: str
    x: float
    y: float
    w: float
    h: float
    name_lines: list[str] = field(default_factory=list)
    note_lines: list[str] = field(default_factory=list)
    kind: str = "process"  # process | decision | terminal | data (process maps; flowcharts are all process)

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2


@dataclass
class Route:
    """A drawn connection: an SVG path between box edges, and where its label sits."""

    src: str
    dst: str
    label: str
    kind: str
    path: str
    lx: float
    ly: float


@dataclass
class Lane:
    """A process map's lane: its name, and the band it fills (top y and height, full width)."""

    label: str
    y: float
    h: float


@dataclass
class Layout:
    """A placed diagram: its size, boxes, routes, which shape was used, and for a process map its
    lanes and the width of the lane names' column."""

    width: float
    height: float
    boxes: list[Box]
    routes: list[Route]
    shape: str
    lanes: list[Lane] = field(default_factory=list)
    header: float = 0.0


def wrap(text: str, width: int, max_lines: int) -> list[str]:
    """Greedy word wrap; the last line is cut with an ellipsis if it overflows. Calls: nothing."""
    lines: list[str] = []
    cur = ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][: width - 1].rstrip() + "…"
    return lines


def size_box(node) -> Box:
    """Box size from its wrapped text. Calls: wrap. Needs: a spec Node."""
    name = wrap(node.label, NAME_WRAP, 2)
    note = wrap(node.note, NOTE_WRAP, 2) if node.note else []
    text_w = max([len(s) * NAME_CHAR for s in name] + [len(s) * NOTE_CHAR for s in note])
    w = min(MAX_W, max(MIN_W, text_w + 2 * PAD_X))
    h = 2 * PAD_Y + 19 * len(name) + (4 + 15 * len(note) if note else 0)
    return Box(node.id, node.label, node.note, 0, 0, w, h, name, note)


# ------------------------------------------------------------------ graph helpers
def longest_cycle(ids: list[str], edges: list[tuple[str, str]]) -> list[str]:
    """The longest simple directed cycle (boxes in order), or []. Fine for 10 boxes. Calls: nothing."""
    out = {i: [b for a, b in edges if a == i] for i in ids}
    best: list[str] = []
    order = {v: k for k, v in enumerate(ids)}

    def dfs(start: str, v: str, path: list[str], seen: set[str]) -> None:
        nonlocal best
        for w in out[v]:
            if w == start and len(path) > len(best):
                best = list(path)
            elif w not in seen and order[w] > order[start]:  # each cycle once, from its first box
                seen.add(w)
                path.append(w)
                dfs(start, w, path, seen)
                path.pop()
                seen.discard(w)

    for s in ids:
        dfs(s, s, [s], {s})
    return best if len(best) >= 3 else []


def back_edges(ids: list[str], edges: list[tuple[str, str]]) -> tuple[set[tuple[str, str]], list[str]]:
    """Depth first in the order the boxes were written: the edges that close a cycle (loops back), and
    the boxes in topological order once those are ignored. Calls: nothing.
    Needs: ids in first-seen order (that order picks which edges count as back edges)."""
    out = {i: [b for a, b in edges if a == i] for i in ids}
    state: dict[str, int] = {}
    back: set[tuple[str, str]] = set()
    topo: list[str] = []

    def visit(v: str) -> None:
        state[v] = 1
        for w in out[v]:
            if state.get(w) == 1:
                back.add((v, w))
            elif w not in state:
                visit(w)
        state[v] = 2
        topo.append(v)

    for v in ids:
        if v not in state:
            visit(v)
    topo.reverse()
    return back, topo


def layers(ids: list[str], edges: list[tuple[str, str]]) -> tuple[dict[str, int], set[tuple[str, str]]]:
    """Longest-path layer of every box after reversing back edges; also the reversed edges.

    Calls: back_edges. Needs: ids in first-seen order.
    """
    back, topo = back_edges(ids, edges)
    dag = [(a, b) for a, b in edges if (a, b) not in back] + [(b, a) for a, b in back]
    rank = {v: 0 for v in ids}
    for v in topo:
        for a, b in dag:
            if a == v:
                rank[b] = max(rank[b], rank[v] + 1)
    return rank, back


def order_layers(rank: dict[str, int], ids: list[str], edges: list[tuple[str, str]]) -> list[list[str]]:
    """Boxes per layer, ordered by four barycenter sweeps to cut crossings. Calls: nothing."""
    n = max(rank.values()) + 1
    lay = [[v for v in ids if rank[v] == r] for r in range(n)]
    nbrs = {v: set() for v in ids}
    for a, b in edges:
        nbrs[a].add(b)
        nbrs[b].add(a)
    for sweep in range(4):
        rng = range(1, n) if sweep % 2 == 0 else range(n - 2, -1, -1)
        for r in rng:
            ref = lay[r - 1] if sweep % 2 == 0 else lay[r + 1]
            pos = {v: k for k, v in enumerate(ref)}
            cur = {v: k for k, v in enumerate(lay[r])}  # list.sort empties the list while it runs

            def bary(v: str, pos=pos, cur=cur) -> float:
                ps = [pos[u] for u in nbrs[v] if u in pos]
                return sum(ps) / len(ps) if ps else cur[v]

            lay[r].sort(key=bary)
    return lay


# ------------------------------------------------------------------ shapes
def place_layers(boxes: dict[str, Box], lay: list[list[str]], horizontal: bool) -> None:
    """Rows top to bottom (or columns left to right), each centred. Calls: nothing."""
    if horizontal:
        col_w = [max(boxes[v].w for v in col) for col in lay]
        heights = [sum(boxes[v].h for v in col) + GAP_Y * 0.6 * (len(col) - 1) for col in lay]
        tall = max(heights)
        x = 0.0
        for k, col in enumerate(lay):
            y = (tall - heights[k]) / 2
            for v in col:
                b = boxes[v]
                b.x, b.y = x + (col_w[k] - b.w) / 2, y
                y += b.h + GAP_Y * 0.6
            x += col_w[k] + GAP_X * 1.3
    else:
        row_h = [max(boxes[v].h for v in row) for row in lay]
        widths = [sum(boxes[v].w for v in row) + GAP_X * (len(row) - 1) for row in lay]
        wide = max(widths)
        y = 0.0
        for k, row in enumerate(lay):
            x = (wide - widths[k]) / 2
            for v in row:
                b = boxes[v]
                b.x, b.y = x, y + (row_h[k] - b.h) / 2
                x += b.w + GAP_X
            y += row_h[k] + GAP_Y


def place_snake(boxes: dict[str, Box], chain: list[str]) -> None:
    """Rows of SNAKE_ROW boxes, left to right then right to left. Calls: nothing."""
    cell_w = max(b.w for b in boxes.values())
    rows = [chain[i:i + SNAKE_ROW] for i in range(0, len(chain), SNAKE_ROW)]
    y = 0.0
    for r, row in enumerate(rows):
        h = max(boxes[v].h for v in row)
        for k, v in enumerate(row):
            col = k if r % 2 == 0 else SNAKE_ROW - 1 - k
            b = boxes[v]
            b.x, b.y = col * (cell_w + GAP_X) + (cell_w - b.w) / 2, y + (h - b.h) / 2
        y += h + GAP_Y


SPREAD = (0.0, 0.55, -0.55, 1.1, -1.1)  # radians: where the 1st, 2nd... extra box goes round its ring neighbour


def place_ring(boxes: dict[str, Box], cycle: list[str], others: list[str], edges: list[tuple[str, str]]) -> None:
    """Cycle boxes round an ellipse (centred on 0, 0) clockwise from the top; other boxes just
    outside the ring box they connect to. Calls: _overlap."""
    k = len(cycle)
    span = sum(max(boxes[v].w, boxes[v].h * 1.6) for v in cycle) + k * 46
    r = max(130.0, span / (2 * math.pi))
    for _ in range(12):
        rx, ry = r * 1.3, r * 0.82
        for i, v in enumerate(cycle):
            a = -math.pi / 2 + 2 * math.pi * i / k
            b = boxes[v]
            b.x, b.y = rx * math.cos(a) - b.w / 2, ry * math.sin(a) - b.h / 2
        if not any(_overlap(boxes[cycle[i]], boxes[cycle[(i + 1) % k]], 18) for i in range(k)):
            break
        r *= 1.15
    on_ring = set(cycle)
    spread: dict[str, int] = {}
    for v in others:
        hub = next((a if b == v else b for a, b in edges if (a == v and b in on_ring) or (b == v and a in on_ring)), None)
        if hub is None:
            continue
        h = boxes[hub]
        n = spread[hub] = spread.get(hub, -1) + 1
        ang = math.atan2(h.cy, h.cx) + SPREAD[n % len(SPREAD)]
        dist = math.hypot(h.cx, h.cy) + max(h.w, h.h) / 2 + boxes[v].w / 2 + 70
        b = boxes[v]
        b.x, b.y = dist * math.cos(ang) - b.w / 2, dist * math.sin(ang) - b.h / 2
        on_ring.add(v)
    # anything not connected to the ring goes in a row underneath
    loose = [v for v in others if v not in on_ring]
    if loose:
        y = max(b.y + b.h for b in boxes.values()) + GAP_Y
        x = -sum(boxes[v].w + GAP_X for v in loose) / 2
        for v in loose:
            boxes[v].x, boxes[v].y = x, y
            x += boxes[v].w + GAP_X


def _overlap(a: Box, b: Box, pad: float) -> bool:
    """Do two boxes come within pad of each other? Calls: nothing."""
    return not (a.x + a.w + pad <= b.x or b.x + b.w + pad <= a.x or a.y + a.h + pad <= b.y or b.y + b.h + pad <= a.y)


# ------------------------------------------------------------------ routing
def _clip(b: Box, tx: float, ty: float, gap: float = 6.0) -> tuple[float, float]:
    """Where the line from the box centre towards (tx, ty) leaves the box, plus a small gap. Calls: math."""
    dx, dy = tx - b.cx, ty - b.cy
    if dx == 0 and dy == 0:
        return b.cx, b.cy
    sx = (b.w / 2) / abs(dx) if dx else math.inf
    sy = (b.h / 2) / abs(dy) if dy else math.inf
    s = min(sx, sy)
    d = math.hypot(dx, dy)
    return b.cx + dx * s + dx / d * gap, b.cy + dy * s + dy / d * gap


Curve = tuple[tuple[float, float], tuple[float, float], tuple[float, float]]  # start, control, end


def route(a: Box, b: Box, bend: float) -> tuple[str, Curve]:
    """SVG path from box a to box b, straight or bowed sideways by `bend` (share of the length), and
    the curve itself (a straight line has its control point in the middle). Calls: _clip."""
    mx, my = (a.cx + b.cx) / 2, (a.cy + b.cy) / 2
    if abs(bend) < 1e-6:
        x0, y0 = _clip(a, b.cx, b.cy)
        x1, y1 = _clip(b, a.cx, a.cy)
        return f"M{x0:.1f},{y0:.1f} L{x1:.1f},{y1:.1f}", ((x0, y0), ((x0 + x1) / 2, (y0 + y1) / 2), (x1, y1))
    dx, dy = b.cx - a.cx, b.cy - a.cy
    cx, cy = mx - dy * bend, my + dx * bend  # perpendicular offset
    x0, y0 = _clip(a, cx, cy)
    x1, y1 = _clip(b, cx, cy)
    return f"M{x0:.1f},{y0:.1f} Q{cx:.1f},{cy:.1f} {x1:.1f},{y1:.1f}", ((x0, y0), (cx, cy), (x1, y1))


def at(c: Curve, t: float) -> tuple[float, float]:
    """The point at t (0..1) along a curve. Calls: nothing."""
    (x0, y0), (cx, cy), (x1, y1) = c
    u = 1 - t
    return u * u * x0 + 2 * u * t * cx + t * t * x1, u * u * y0 + 2 * u * t * cy + t * t * y1


LABEL_TRIES = (0.5, 0.36, 0.64, 0.26, 0.74)  # where along its arrow a label may sit, best first


def place_label(text: str, c: Curve, taken: list[tuple[float, float, float, float]]) -> tuple[float, float]:
    """Where an arrow's label goes: the middle of the arrow, else the nearest spot along it, else beside
    it (the side it bows to first), that covers no other label or box; the middle if none is free.
    Calls: at. Needs: rects already taken."""
    w, h = len(text) * 6.6 + 12, 18.0
    (x0, y0), (cx, cy), (x1, y1) = c
    d = math.hypot(x1 - x0, y1 - y0) or 1.0
    nx, ny = -(y1 - y0) / d, (x1 - x0) / d  # unit normal of the chord
    side = 1.0 if (cx - (x0 + x1) / 2) * nx + (cy - (y0 + y1) / 2) * ny >= 0 else -1.0  # the side it bows to
    push = abs(nx) * (w / 2 + 6) + abs(ny) * (h / 2 + 4)  # clear of the line, whichever way it runs
    tries = [at(c, t) for t in LABEL_TRIES]
    tries += [(px + side * s * nx * push, py + side * s * ny * push) for s in (1, -1) for px, py in tries[:3]]
    for x, y in tries:
        r = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        if not any(r[0] < q[2] and q[0] < r[2] and r[1] < q[3] and q[1] < r[3] for q in taken):
            taken.append(r)
            return x, y
    x, y = at(c, 0.5)
    taken.append((x - w / 2, y - h / 2, x + w / 2, y + h / 2))
    return x, y


def layout(spec: Spec) -> Layout:
    """Place every box and route every connection. Calls: size_box, longest_cycle, layers,
    order_layers, place_*, route, place_label. Needs: a parsed Spec with at least two boxes."""
    ids = [n.id for n in spec.nodes]
    boxes = {n.id: size_box(n) for n in spec.nodes}
    pairs = [(e.src, e.dst) for e in spec.edges]
    cycle = longest_cycle(ids, pairs)
    bends: dict[tuple[str, str], float] = {}
    if cycle and len(cycle) >= 0.6 * len(ids):
        shape = "ring"
        place_ring(boxes, cycle, [v for v in ids if v not in cycle], pairs)
        ring_next = {cycle[i]: cycle[(i + 1) % len(cycle)] for i in range(len(cycle))}
        for a, b in pairs:
            if ring_next.get(a) == b:
                bends[(a, b)] = -0.18  # bow outward along the ring (clockwise travel)
    else:
        rank, back = layers(ids, pairs)
        lay = order_layers(rank, ids, pairs)
        chain = [col[0] for col in lay] if all(len(col) == 1 for col in lay) else []
        if len(chain) >= 5:
            shape = "snake"
            place_snake(boxes, chain)
        else:
            tall_w, tall_h, wide_w, wide_h = _extent(boxes, lay)
            horizontal = abs(math.log((wide_w / wide_h) / TARGET_ASPECT)) < abs(math.log((tall_w / tall_h) / TARGET_ASPECT))
            shape = "columns" if horizontal else "rows"
            place_layers(boxes, lay, horizontal)
        for a, b in pairs:
            if (a, b) in back:
                bends[(a, b)] = 0.3
            elif shape != "snake" and abs(rank[b] - rank[a]) > 1:
                bends[(a, b)] = 0.22
    for a, b in pairs:  # two-way pairs drawn as separate arrows bow apart
        if (b, a) in pairs and (a, b) not in bends:
            bends[(a, b)] = 0.15
    # move everything to a MARGIN from the origin
    minx = min(b.x for b in boxes.values())
    miny = min(b.y for b in boxes.values())
    for b in boxes.values():
        b.x, b.y = round(b.x - minx + MARGIN, 1), round(b.y - miny + MARGIN, 1)
    routes = []
    taken = [(b.x, b.y, b.x + b.w, b.y + b.h) for b in boxes.values()]
    for e in spec.edges:
        path, curve = route(boxes[e.src], boxes[e.dst], bends.get((e.src, e.dst), 0.0))
        lx, ly = place_label(e.label, curve, taken) if e.label else at(curve, 0.5)
        routes.append(Route(e.src, e.dst, e.label, e.kind, path, round(lx, 1), round(ly, 1)))
    width = max(b.x + b.w for b in boxes.values()) + MARGIN
    height = max(b.y + b.h for b in boxes.values()) + MARGIN
    for r in routes:  # bowed arrows can reach past the boxes
        width, height = max(width, r.lx + 40), max(height, r.ly + 24)
    return Layout(round(width, 1), round(height, 1), [boxes[i] for i in ids], routes, shape)


def _extent(boxes: dict[str, Box], lay: list[list[str]]) -> tuple[float, float, float, float]:
    """Width and height of the rows layout, then of the columns layout. Calls: nothing."""
    row_w = max(sum(boxes[v].w for v in row) + GAP_X * (len(row) - 1) for row in lay)
    row_h = sum(max(boxes[v].h for v in row) for row in lay) + GAP_Y * (len(lay) - 1)
    col_w = sum(max(boxes[v].w for v in col) for col in lay) + GAP_X * 1.3 * (len(lay) - 1)
    col_h = max(sum(boxes[v].h for v in col) + GAP_Y * 0.6 * (len(col) - 1) for col in lay)
    return row_w, row_h, col_w, col_h
