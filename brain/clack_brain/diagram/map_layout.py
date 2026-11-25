"""Lay out a process map: lanes as rows, the flow left to right, right-angle connectors. Pure.

The detailed sibling of layout.py (for [MAP] tags; diagram/spec.parse_map gives the steps, lanes and
shapes). Like layout.py it takes about a millisecond and the model never gives a coordinate.

Width is the enemy of a readable process map, so a column only advances where it has to: a step
moves right of the step before it in its own lane, while a hand-off to the lane next door drops
straight down (or up) in the same column. A hand-off to a lane further away moves one column right,
so its connector runs down the empty gap between columns instead of through the lane in between.

Connectors are right angles with rounded corners. Forward ones leave a step's right side for the next
step's left side, turning in the gap between columns; hand-offs in one column run straight down; loops
(an arrow back to an earlier step) run along the empty bottom of their lane and up the gap left of
the step they return to. A long forward connector that would cross a step takes the same detour.
Labels ("yes", "no") sit on a connector's first leg, clear of steps and other labels.

Calls: math, diagram.layout (Box, Route, Layout, Lane, wrap, at-style helpers), diagram.spec (Spec).
Needs: a Spec from spec.parse_map.
Used by: diagram/manager.py; brain/tests/test_diagram.py.
"""

from __future__ import annotations

from .layout import Box, Lane, Layout, Route, wrap
from .spec import Spec

CHAR = 8.0       # rough glyph width of the 14 px step names diagram.html uses for maps
NOTE_CHAR = 6.2
COL_GAP = 46     # between columns: room for a connector to turn
CELL_GAP = 18    # between steps stacked in one lane and column
LANE_PAD = 22    # empty band above and below the steps of a lane (loops run along the bottom one)
HEADER = 104     # the lane names' column on the left
MARGIN = 24
RADIUS = 8       # rounded corners on connectors
END_GAP = 3      # connectors stop just short of a step, for the arrowhead
TRACK = 8        # connectors sharing a gap or a lane's bottom run side by side, this far apart
TRACKS = (0, 1, -1, 2, -2)


def size(node) -> Box:
    """A step's box from its shape and wrapped text. Calls: wrap. Needs: a spec Node."""
    decision = node.kind == "decision"
    name = wrap(node.label, 12 if decision else 15, 3 if decision else 2)
    note = wrap(node.note, 22, 2) if node.note and not decision else []
    tw = max([len(s) * CHAR for s in name] + [len(s) * NOTE_CHAR for s in note])
    th = 18 * len(name) + (4 + 14 * len(note) if note else 0)
    if decision:
        w, h = min(220, max(116, tw * 1.55 + 30)), max(70, th * 1.7 + 22)
    elif node.kind == "terminal":
        w, h = min(196, max(96, tw + 40)), max(38, th + 16)
    elif node.kind == "data":
        w, h = min(196, max(104, tw + 32)), th + 36
    else:
        w, h = min(196, max(104, tw + 28)), th + 22
    return Box(node.id, node.label, node.note, 0, 0, round(w), round(h), name, note, node.kind)


def ranks(spec: Spec) -> tuple[dict[str, int], set[tuple[str, str]]]:
    """The column of every step, and the loop (back) edges, which do not count for columns.

    A forward edge moves the next step one column right if it is in the same lane or a lane further
    than next door, and keeps it in the column for a hand-off to the lane next door; a step always
    sits right of any earlier step of its own lane that leads to it.
    Calls: nothing. Needs: lanes on the steps (one implicit lane when the map has none).
    """
    ids = [n.id for n in spec.nodes]
    lane_of = {n.id: n.lane for n in spec.nodes}
    lane_ix = {ln: i for i, ln in enumerate(spec.lanes)}
    out = {i: [e.dst for e in spec.edges if e.src == i] for i in ids}
    # loops: edges that close a cycle, found depth first in the order the steps were written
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
    fwd = [(e.src, e.dst) for e in spec.edges if (e.src, e.dst) not in back]

    def weight(a: str, b: str) -> int:
        if lane_of[a] == lane_of[b]:
            return 1
        return 0 if abs(lane_ix.get(lane_of[a], 0) - lane_ix.get(lane_of[b], 0)) == 1 else 1

    reach = {v: {v} for v in ids}  # who leads (forward) to whom
    for v in reversed(topo):
        for a, b in fwd:
            if a == v:
                reach[v] |= reach[b]
    rank = {v: 0 for v in ids}
    for _ in range(len(ids) + 1):
        changed = False
        for v in topo:
            for a, b in fwd:
                if a == v and rank[b] < rank[a] + weight(a, b):
                    rank[b], changed = rank[a] + weight(a, b), True
            for u in ids:  # same lane: an earlier step that leads here sits further left
                if u != v and lane_of[u] == lane_of[v] and v in reach[u] and rank[v] <= rank[u]:
                    rank[v], changed = rank[u] + 1, True
        if not changed:
            break
    return rank, back


def layout_map(spec: Spec) -> Layout:
    """Place every step in its lane and column and route every connector.
    Calls: size, ranks, _route, _rounded, _label. Needs: a Spec from spec.parse_map."""
    lanes = spec.lanes or [""]
    for n in spec.nodes:
        n.lane = n.lane or lanes[0]
    boxes = {n.id: size(n) for n in spec.nodes}
    rank, back = ranks(spec)
    ncol = max(rank.values()) + 1
    header = HEADER if spec.lanes else 0
    col_w = [max([boxes[v].w for v in rank if rank[v] == c] or [0]) for c in range(ncol)]
    col_x = []
    x = header + MARGIN + COL_GAP / 2  # a gap before the first column too, for loops back into it
    for c in range(ncol):
        col_x.append(x)
        x += col_w[c] + COL_GAP
    width = x - COL_GAP + MARGIN
    cells: dict[tuple[str, int], list[str]] = {}
    for n in spec.nodes:
        cells.setdefault((n.lane, rank[n.id]), []).append(n.id)

    def cell_h(key):
        vs = cells.get(key, [])
        return sum(boxes[v].h for v in vs) + CELL_GAP * max(0, len(vs) - 1)

    bands: list[Lane] = []
    y = MARGIN
    for ln in lanes:
        h = max(84, max(cell_h((ln, c)) for c in range(ncol)) + 2 * LANE_PAD)
        bands.append(Lane(ln, y, h))
        for c in range(ncol):
            vs = cells.get((ln, c), [])
            yy = y + (h - cell_h((ln, c))) / 2
            for v in vs:
                b = boxes[v]
                b.x, b.y = col_x[c] + (col_w[c] - b.w) / 2, yy
                yy += b.h + CELL_GAP
        y += h
    height = y + MARGIN
    band_of = {b.label: b for b in bands}
    used: dict[tuple, int] = {}  # how many connectors already run along each gap / lane bottom

    def corridor(c: int) -> float:
        """The next free track in the gap left of column c (peek; claim() takes it)."""
        return col_x[c] - COL_GAP / 2 + TRACK * TRACKS[used.get(("gap", c), 0) % len(TRACKS)]

    def channel(lane: str) -> float:
        """The next free track along the bottom of a lane, below its steps."""
        band = band_of[lane]
        return band.y + band.h - LANE_PAD * 0.45 - TRACK * 0.8 * used.get(("lane", lane), 0)

    def claim(pts: list[tuple[float, float]]) -> None:
        """Take the tracks this connector runs along. Calls: nothing."""
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            if ax == bx and ay != by:
                c = next((c for c in range(ncol) if abs(col_x[c] - COL_GAP / 2 - ax) <= TRACK * 2.5), None)
                if c is not None:
                    used[("gap", c)] = used.get(("gap", c), 0) + 1
            elif ay == by:
                for lane, band in band_of.items():
                    if band.y + band.h - LANE_PAD <= ay <= band.y + band.h:
                        used[("lane", lane)] = used.get(("lane", lane), 0) + 1

    # which side each connector leaves and enters by (decisions only from their four corners)
    ends: list[tuple[str, str, str, str]] = []  # (src, dst, out side, in side)
    for e in spec.edges:
        a, b = boxes[e.src], boxes[e.dst]
        if (e.src, e.dst) in back:
            ends.append((e.src, e.dst, "B", "L"))
        elif rank[e.dst] > rank[e.src]:
            ends.append((e.src, e.dst, "R", "L"))
        else:
            ends.append((e.src, e.dst, "B", "T") if b.cy > a.cy else (e.src, e.dst, "T", "B"))
    # a decision has one corner per side: the right corner goes to its most level, nearest forward
    # target; other branches leave from the bottom or the top, by where their target is
    corner: dict[tuple[str, str], int] = {}
    for s_id in {s for s, *_ in ends if boxes[s].kind == "decision"}:
        mine = [k for k, (s, *_r) in enumerate(ends) if s == s_id]
        mine.sort(key=lambda k: (ends[k][2] != "R", abs(boxes[ends[k][1]].cy - boxes[s_id].cy), rank[ends[k][1]]))
        for k in mine:
            s, d, o, i = ends[k]
            if corner.get((s, o)):
                below = boxes[d].cy >= boxes[s].cy - 4
                o = "B" if below else "T"
                if corner.get((s, o)):
                    o = "T" if o == "B" else "B"
                ends[k] = (s, d, o, i)
            corner[(s, o)] = corner.get((s, o), 0) + 1

    # spread several connectors on one side of a box along it, ordered by where they go
    slots: dict[tuple[str, str], list[int]] = {}
    for k, (s, d, o, i) in enumerate(ends):
        slots.setdefault((s, o), []).append(k)
        slots.setdefault((d, i), []).append(k)

    def anchor(box_id: str, side: str, k: int) -> tuple[float, float]:
        b = boxes[box_id]
        if b.kind == "decision":
            return {"R": (b.x + b.w, b.cy), "L": (b.x, b.cy), "T": (b.cx, b.y), "B": (b.cx, b.y + b.h)}[side]
        group = slots[(box_id, side)]
        other = lambda j: boxes[ends[j][1] if ends[j][0] == box_id else ends[j][0]]  # noqa: E731
        group = sorted(group, key=lambda j: other(j).cy if side in "LR" else other(j).cx)
        f = (group.index(k) + 1) / (len(group) + 1)
        if side in "LR":
            span = b.h * 0.6
            yy = b.cy - span / 2 + span * f
            return (b.x + b.w if side == "R" else b.x), yy
        span = b.w * 0.6
        return b.cx - span / 2 + span * f, (b.y + b.h if side == "B" else b.y)

    routes, taken = [], [(b.x, b.y, b.x + b.w, b.y + b.h) for b in boxes.values()]
    for k, (e, (s, d, o, i)) in enumerate(zip(spec.edges, ends)):
        p0, p3 = anchor(s, o, k), anchor(d, i, k)
        pts = _route(p0, o, p3, i, boxes[s], boxes[d], rank, corridor, channel, band_of, (s, d) in back, boxes)
        claim(pts)
        pts = _shorten_end(pts, i)
        path = _rounded(pts)
        lx, ly = _label(e.label, pts, taken) if e.label else pts[len(pts) // 2]
        routes.append(Route(e.src, e.dst, e.label, e.kind, path, round(lx, 1), round(ly, 1)))
        height = max(height, max(p[1] for p in pts) + MARGIN / 2)
    for b in boxes.values():
        b.x, b.y = round(b.x, 1), round(b.y, 1)
    return Layout(round(width, 1), round(height, 1), [boxes[n.id] for n in spec.nodes], routes,
                  "lanes" if spec.lanes else "flow", lanes=bands if spec.lanes else [], header=header)


def _hits(a: tuple[float, float], b: tuple[float, float], boxes, skip: set[str]) -> bool:
    """Does the straight segment a-b pass through a box (other than its ends)? Calls: nothing."""
    x1, x2 = sorted((a[0], b[0]))
    y1, y2 = sorted((a[1], b[1]))
    for v, bx in boxes.items():
        if v in skip:
            continue
        if x1 < bx.x + bx.w - 1 and bx.x + 1 < x2 + 0.01 and y1 < bx.y + bx.h - 1 and bx.y + 1 < y2 + 0.01:
            return True
    return False


def _route(p0, o, p3, i, a: Box, b: Box, rank, corridor, channel, band_of, is_back: bool, boxes) -> list[tuple[float, float]]:
    """The connector's corner points from p0 (leaving side o of a) to p3 (entering side i of b).
    Calls: _hits. Needs: the next free track in each column gap (corridor) and along each lane's
    bottom (channel)."""
    skip = {a.id, b.id}
    clear = lambda pts: not any(_hits(pts[j], pts[j + 1], boxes, skip) for j in range(len(pts) - 1))  # noqa: E731
    # around: along the bottom of a's lane, up the gap left of b, in from the left
    lane = _lane_label(a, band_of)
    chan = channel(lane) if lane in band_of else a.y + a.h + 14
    gx = corridor(rank[b.id])
    around = [p0, (p0[0], chan), (gx, chan), (gx, p3[1]), p3] if o == "B" else \
             [p0, (p0[0] + 14, p0[1]), (p0[0] + 14, chan), (gx, chan), (gx, p3[1]), p3]
    if is_back:
        return around
    if o in "RL" and i in "RL":
        if abs(p0[1] - p3[1]) < 0.5:
            straight = [p0, p3]
            if clear(straight):
                return straight
        for mx in (corridor(rank[a.id] + 1), gx):  # turn in the gap after a, else the gap before b
            z = [p0, (mx, p0[1]), (mx, p3[1]), p3]
            if clear(z):
                return z
        return [p0, (corridor(rank[a.id] + 1), p0[1]), (corridor(rank[a.id] + 1), chan), (gx, chan), (gx, p3[1]), p3]
    if o in "TB" and i in "TB":
        if abs(p0[0] - p3[0]) < 0.5:
            return [p0, p3]
        my = (p0[1] + p3[1]) / 2
        return [p0, (p0[0], my), (p3[0], my), p3]
    if o in "TB":  # out of a decision's bottom (or top) corner, then across into b's side
        beyond = p3[1] > p0[1] + 6 if o == "B" else p3[1] < p0[1] - 6
        if beyond:  # the target is further that way: down (or up), then across
            l_shape = [p0, (p0[0], p3[1]), p3]
            if clear(l_shape):
                return l_shape
        # the target is level with the diamond: step out, cross in the gap after it, then in
        y1 = p0[1] + 16 if o == "B" else p0[1] - 16
        mx = corridor(rank[a.id] + 1) if rank[b.id] > rank[a.id] else gx
        dogleg = [p0, (p0[0], y1), (mx, y1), (mx, p3[1]), p3]
        return dogleg if clear(dogleg) else around
    return [p0, (p3[0], p0[1]), p3]


def _lane_label(box: Box, band_of) -> str:
    """The lane a box sits in (by its position). Calls: nothing."""
    for label, band in band_of.items():
        if band.y <= box.cy <= band.y + band.h:
            return label
    return ""


def _shorten_end(pts, side: str) -> list[tuple[float, float]]:
    """Stop the connector END_GAP short of the box it enters (room for the arrowhead). Calls: nothing."""
    x, y = pts[-1]
    dx, dy = {"L": (-END_GAP, 0), "R": (END_GAP, 0), "T": (0, -END_GAP), "B": (0, END_GAP)}[side]
    return pts[:-1] + [(x + dx, y + dy)]


def _rounded(pts: list[tuple[float, float]]) -> str:
    """An SVG path through the points with rounded corners. Calls: nothing."""
    pts = [p for k, p in enumerate(pts) if k == 0 or abs(p[0] - pts[k - 1][0]) + abs(p[1] - pts[k - 1][1]) > 0.5]
    out = [f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"]
    for k in range(1, len(pts) - 1):
        (ax, ay), (bx, by), (cx, cy) = pts[k - 1], pts[k], pts[k + 1]
        d1 = max(abs(bx - ax), abs(by - ay))
        d2 = max(abs(cx - bx), abs(cy - by))
        r = min(RADIUS, d1 / 2, d2 / 2)
        ux, uy = ((bx - ax) / d1, (by - ay) / d1) if d1 else (0, 0)
        vx, vy = ((cx - bx) / d2, (cy - by) / d2) if d2 else (0, 0)
        out.append(f"L{bx - ux * r:.1f},{by - uy * r:.1f} Q{bx:.1f},{by:.1f} {bx + vx * r:.1f},{by + vy * r:.1f}")
    out.append(f"L{pts[-1][0]:.1f},{pts[-1][1]:.1f}")
    return " ".join(out)


def _label(text: str, pts, taken) -> tuple[float, float]:
    """A connector label's spot: on its first leg near the start (where a decision's "yes" belongs),
    else the middle of another leg, clear of boxes and other labels. Calls: nothing."""
    w, h = len(text) * 6.4 + 12, 17.0
    tries = []
    for k in range(len(pts) - 1):
        (ax, ay), (bx, by) = pts[k], pts[k + 1]
        length = abs(bx - ax) + abs(by - ay)
        if length < w * 0.8 and length < 30:
            continue
        for t in ((0.5,) if k else (0.5, 0.3, 0.7)):
            x, y = ax + (bx - ax) * t, ay + (by - ay) * t
            if ax == bx:  # a vertical leg: the label sits beside it
                tries += [(x + w / 2 + 4, y), (x - w / 2 - 4, y)]
            else:
                tries += [(x, y - 10), (x, y + 10)]
    for x, y in tries:
        r = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        if not any(r[0] < q[2] and q[0] < r[2] and r[1] < q[3] and q[1] < r[3] for q in taken):
            taken.append(r)
            return x, y
    (ax, ay), (bx, by) = pts[0], pts[1]
    return (ax + bx) / 2, (ay + by) / 2 - 10
